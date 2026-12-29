#!/usr/bin/env bash
# Builds both apps, then checks that the engine hands a carrier that requires a browser over to the browser app, and
# that the browser opens a page. The containers only reach each other: no carrier is contacted.
set -euo pipefail
cd "$(dirname "$0")/../.."
source .github/scripts/supervisor_options.sh
docker build --quiet --tag parcel_engine_try parcel_engine
docker build --quiet --tag parcel_browser_try parcel_browser

clean() {
    docker rm --force engine_try browser_try > /dev/null 2>&1 || true
    docker network rm apps_try > /dev/null 2>&1 || true
}
trap clean EXIT
clean
docker network create --internal apps_try > /dev/null
folder="$(mktemp -d)"
echo '{"postal_union": false, "browser_url": "http://browser_try:8191"}' > "$folder/options.json"
chmod 755 "$folder"  # root reads it as any user would: the profile gives it no privilege over files
# A public address is given because the browser would otherwise look up its own on the Internet.
confine parcel_browser
docker run --detach --network apps_try "${options[@]}" --env BROWSER_GEOIP_IP=8.8.8.8 --name browser_try parcel_browser_try > /dev/null
confine parcel_engine
docker run --detach --network apps_try "${options[@]}" --volume "$folder:/data" --name engine_try parcel_engine_try > /dev/null

ask() { docker exec engine_try node -e "$1"; }

for _ in $(seq 40); do
    if ask "Promise.all(['http://127.0.0.1:8080/health', 'http://browser_try:8191/health'].map(u => fetch(u)))
        .then(all => process.exit(all.every(r => r.ok) ? 0 : 1), () => process.exit(1))"; then
        ready=yes
        break
    fi
    sleep 1
done
[ "${ready:-no}" = yes ] || { echo "The apps do not start"; docker logs engine_try; docker logs browser_try; refused parcel_engine; refused parcel_browser; exit 1; }

# The browser tries https first the first time, which the engine does not speak: hence the second try.
for _ in 1 2; do
    page="$(ask "fetch('http://browser_try:8191/scrape', {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({url: 'http://engine_try:8080/health', skipHttp: true, maxTier: 3, maxTimeout: 30000})})
        .then(r => r.json()).then(r => console.log(r.statusCode, r.html))")"
    if grep -q '^200 .*"ok":true' <<< "$page"; then break; fi
done
grep -q '^200 .*"ok":true' <<< "$page" || { echo "The browser does not open a page: $page"; docker logs browser_try; refused parcel_browser; exit 1; }
echo "The browser opens a page"

# What dhl.py does: open a page in a tab, see that it received its answer, then ask again from that page.
heard="$(ask "const ask = (method, path, body) => fetch('http://browser_try:8191' + path, {method,
        headers: {'content-type': 'application/json'}, body: body && JSON.stringify(body)}).then(r => r.json());
    const url = 'http://engine_try:8080/health';
    (async () => {
        await ask('POST', '/sessions', {id: 'try', keepPage: true});
        const opened = await ask('POST', '/scrape', {sessionId: 'try', url, skipHttp: true, maxTier: 3, maxTimeout: 45000,
            solveEmbeddedCaptchas: false, captureResponses: ['/health'], settleTimeout: 20000});
        const expression = '(async () => { const r = await fetch(\"' + url + '\"); return {status: r.status, body: await r.text()} })()';
        const again = await ask('POST', '/sessions/try/eval', {expression, maxTimeout: 20000});
        const closed = await ask('DELETE', '/sessions/try');
        console.log(opened.capturedResponses?.[0]?.status, again.value?.status, JSON.parse(again.value?.body ?? '{}').ok, closed.status,
            JSON.stringify([opened.error, again]));
    })()")"
grep -q '^200 200 true ok ' <<< "$heard" || { echo "A page cannot ask again: $heard"; docker logs browser_try; exit 1; }
echo "A page asks again from its tab"

failures() { docker logs browser_try 2>&1 | grep -c "event=request.failure" || true; }
before="$(failures)"
ask "fetch('http://127.0.0.1:8080/v1/track', {method: 'POST', headers: {'content-type': 'application/json'},
    body: JSON.stringify({number: '12123999999999999999999987', carrier: 'mondial-relay'})}).then(r => r.text()).then(console.log)"
[ "$(failures)" -gt "$before" ] || { echo "The engine did not ask the browser"; docker logs browser_try; exit 1; }
echo "The engine asks the browser for Mondial Relay"

denials="$(refused parcel_browser; refused parcel_engine)"
[ -z "$denials" ] || { echo "The security profiles refuse what the apps need:"; echo "$denials"; exit 1; }

# What only some pages need: sound challenges and the detection of site protections.
docker exec browser_try bun -e 'for (const command of [["ffmpeg", "-version"], ["/opt/trawl-waf/trawl-waf"]])
    if (Bun.spawnSync(command, {stdin: null, timeout: 5000}).exitCode !== 0) { console.log("Cannot run", command[0]); process.exit(1) }'

# And the profiles do hold: root cannot read or write elsewhere.
if [ "$(docker inspect --format '{{.AppArmorProfile}}' browser_try)" = parcel_browser ]; then
    code='const fs = require("fs"); let held = 0;
        try { fs.readFileSync("/etc/shadow") } catch { held++ }
        try { fs.writeFileSync("/app/test", "") } catch { held++ }
        process.exit(held === 2 ? 0 : 1)'
    docker exec --user root engine_try node -e "$code" || { echo "The engine is not confined"; exit 1; }
    docker exec browser_try bun -e "$code" || { echo "The browser is not confined"; exit 1; }
    echo "Both apps are confined by their security profile"
fi
