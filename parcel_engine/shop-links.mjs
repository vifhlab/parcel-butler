// Loaded beside the published engine, in the same process: which parcels do the links in the mail of a shop lead to?
// The engine's package knows it, but its HTTP API does not offer it. Only its public functions are called here.
import { createHash, timingSafeEqual } from 'node:crypto';
import dns from 'node:dns';
import { lookup } from 'node:dns/promises';
import { createServer } from 'node:http';
import { BlockList, isIP } from 'node:net';
import { resolveShopTrackingLink, shopTrackingLink } from './dist/index.js';

const PORT = 8081;
const MOST_BYTES = 256 * 1024;
const MOST_LINKS = 100; // read, without any request
const MOST_ASKED = 3; // followed: a redirect counts a click at the shop
const MOST_HOPS = 5;
const TIMEOUT = 10_000;
const LATER = new Set(['no_tracking_yet', 'unavailable', 'rate_limited']);

// Anyone can send a mail: its links must not reach what is on the home network.
const HOME = new BlockList();
for (const [net, bits] of [['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8], ['169.254.0.0', 16],
  ['172.16.0.0', 12], ['192.168.0.0', 16], ['224.0.0.0', 3]]) HOME.addSubnet(net, bits, 'ipv4');
for (const [net, bits] of [['::', 127], ['64:ff9b::', 96], ['fc00::', 7], ['fe80::', 10], ['ff00::', 8]]) HOME.addSubnet(net, bits, 'ipv6');

const isHome = ({ address, family }) => HOME.check(address, `ipv${family}`);

// A name may lead elsewhere when the connection looks it up again: those of the links are checked there too.
const followed = new Map(); // how many requests are being made to each
const systemLookup = dns.lookup;
dns.lookup = (host, options, callback) => {
  if (!followed.has(host) || typeof options !== 'object') return systemLookup(host, options, callback);
  return systemLookup(host, options, (error, found, family) => {
    const all = Array.isArray(found) ? found : [{ address: found, family }];
    if (!error && all.some(isHome)) callback(new TypeError('Not a public address'));
    else callback(error, found, family);
  });
};

async function guarded(address, init) {
  const { hostname } = new URL(address);
  followed.set(hostname, (followed.get(hostname) ?? 0) + 1);
  try {
    return await fetch(address, init);
  } finally {
    const others = followed.get(hostname) - 1;
    if (others) followed.set(hostname, others);
    else followed.delete(hostname);
  }
}

async function checkPublic(address) {
  const { protocol, hostname, port } = new URL(address);
  const host = hostname.replace(/^\[|\]$/g, '');
  if (!/^https?:$/.test(protocol) || isIP(host) || !host.includes('.') || port) throw new TypeError('Not a public address');
  if ((await lookup(host, { all: true })).some(isHome)) throw new TypeError('Not a public address');
}

/** `fetch`, for addresses on the Internet only, those of its redirects included. */
export async function publicFetch(address, init = {}) {
  for (let hop = 0; hop <= MOST_HOPS; hop++) {
    await checkPublic(address);
    const response = await guarded(address, { ...init, redirect: 'manual' });
    const next = response.status >= 300 && response.status < 400 && response.headers.get('location');
    if (!next || init.redirect === 'manual') return response;
    await response.body?.cancel();
    address = new URL(next, address).href;
  }
  throw new TypeError('Too many redirects');
}

/** The links that lead to a parcel, those of a tracking page first: a redirect tells less, and costs a request. */
function recognized(links) {
  const found = new Map();
  for (const { url, words } of links.slice(0, MOST_LINKS)) {
    const link = shopTrackingLink(String(url), String(words ?? ''));
    if (link && !found.has(link.url)) found.set(link.url, link);
  }
  return [...found.values()].sort((a, b) => (a.platform === 'redirect') - (b.platform === 'redirect')).slice(0, MOST_ASKED);
}

/** The parcels of the first link that names some, or else the link to ask again later. */
export async function parcelsOf({ links, session }) {
  let again;
  const opened = []; // for the diagnostics: the kind of page and what it gave, never its address
  for (const link of recognized(links)) {
    const answer = await resolveShopTrackingLink(link, { fetcher: publicFetch, timeoutMs: TIMEOUT, ...(session ? { session: String(session) } : {}) });
    opened.push(`${link.platform} ${answer.status === 'resolved' ? 'resolved' : answer.reason}`);
    if (answer.status === 'resolved') {
      return {
        parcels: answer.parcels.map((parcel) => ({
          number: parcel.trackingNumber, carrier: parcel.carrier, sure: parcel.confidence === 'high', url: parcel.trackingUrl,
        })),
        opened,
      };
    }
    // The page that a redirect led to is asked in its place: no other click is counted.
    if (LATER.has(answer.reason)) again ??= { url: answer.link?.url ?? link.url, session: answer.session };
  }
  return { parcels: [], again, opened };
}

async function read(request) {
  let text = '';
  request.setEncoding('utf8');
  for await (const part of request) {
    text += part;
    if (text.length > MOST_BYTES) throw new RangeError('Too long');
  }
  const body = JSON.parse(text);
  if (!Array.isArray(body?.links)) throw new TypeError('Supply links');
  return body;
}

const digest = (text) => createHash('sha256').update(text).digest();

/** The engine's own token, when the user set one. */
function allowed(request) {
  const token = process.env.SCRAPER_TOKEN;
  return !token || timingSafeEqual(digest(request.headers.authorization ?? ''), digest(`Bearer ${token}`));
}

const server = createServer(async (request, response) => {
  const answer = (status, value) => {
    response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
    response.end(JSON.stringify(value));
  };
  if (!allowed(request)) return answer(401, { error: 'Unauthorized' });
  if (request.method !== 'POST' || request.url !== '/shop-links') return answer(404, { error: 'Not found' });
  let body;
  try {
    body = await read(request);
  } catch {
    return answer(400, { error: 'Invalid request' });
  }
  try {
    answer(200, await parcelsOf(body));
  } catch {
    answer(502, { error: 'The links could not be read' }); // never the link itself: it opens an order
  }
});
server.on('error', (error) => console.error(`Shop links are not read: ${error.message}`));
// The engine alone decides when the app stops.
server.listen(PORT, '0.0.0.0').unref();
