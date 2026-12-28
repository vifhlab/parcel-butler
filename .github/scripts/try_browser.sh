#!/usr/bin/env bash
# Builds both apps, then checks that the engine hands a carrier that requires a browser over to the browser app, and
# that the browser opens a page. The containers only reach each other: no carrier is contacted.
set -euo pipefail
cd "$(dirname "$0")/../.."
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
# A public address is given because the browser would otherwise look up its own on the Internet.
docker run --detach --network apps_try --env BROWSER_GEOIP_IP=8.8.8.8 --name browser_try parcel_browser_try > /dev/null
docker run --detach --network apps_try --volume "$folder:/data" --name engine_try parcel_engine_try > /dev/null

ask() { docker exec engine_try node -e "$1"; }

for _ in $(seq 40); do
    if ask "Promise.all(['http://127.0.0.1:8080/health', 'http://browser_try:8191/health'].map(u => fetch(u)))
        .then(all => process.exit(all.every(r => r.ok) ? 0 : 1), () => process.exit(1))"; then
        ready=yes
        break
    fi
    sleep 1
done
[ "${ready:-no}" = yes ] || { echo "The apps do not start"; docker logs engine_try; docker logs browser_try; exit 1; }

# The browser tries https first the first time, which the engine does not speak: hence the second try.
for _ in 1 2; do
    page="$(ask "fetch('http://browser_try:8191/scrape', {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({url: 'http://engine_try:8080/health', skipHttp: true, maxTier: 3, maxTimeout: 30000})})
        .then(r => r.json()).then(r => console.log(r.statusCode, r.html))")"
    if grep -q '^200 .*"ok":true' <<< "$page"; then break; fi
done
grep -q '^200 .*"ok":true' <<< "$page" || { echo "The browser does not open a page: $page"; docker logs browser_try; exit 1; }
echo "The browser opens a page"

failures() { docker logs browser_try 2>&1 | grep -c "event=request.failure" || true; }
before="$(failures)"
ask "fetch('http://127.0.0.1:8080/v1/track', {method: 'POST', headers: {'content-type': 'application/json'},
    body: JSON.stringify({number: '12123999999999999999999987', carrier: 'mondial-relay'})}).then(r => r.text()).then(console.log)"
[ "$(failures)" -gt "$before" ] || { echo "The engine did not ask the browser"; docker logs browser_try; exit 1; }
echo "The engine asks the browser for Mondial Relay"
