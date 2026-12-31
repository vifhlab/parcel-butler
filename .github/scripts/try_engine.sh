#!/usr/bin/env bash
# Builds the image of the engine, then checks that it answers and asks the Universal Postal Union only when the setting is
# on: first as an app, with the options of the Supervisor, then with Docker alone, with variables. The number is not valid,
# and the containers have no network: no carrier is contacted.
set -euo pipefail
cd "$(dirname "$0")/../.."
source .github/scripts/supervisor_options.sh
docker build --quiet --tag parcel_engine_try parcel_engine
confine parcel_engine

ask() { docker exec engine_try node -e "$1"; }

for try in "app true" "app false" "docker true" "docker false"; do
    read -r mode setting <<< "$try"
    folder="$(mktemp -d)"
    echo "{\"postal_union\": $setting, \"browser_url\": \"\"}" > "$folder/options.json"
    chmod 755 "$folder"  # root reads it as any user would: the profile gives it no privilege over files
    if [ "$mode" = app ]; then
        given=("${options[@]}" --volume "$folder:/data")
        token=""
    else
        given=(--env SCRAPER_TOKEN=secret)
        [ "$setting" = true ] || given+=(--env SCRAPER_PROVIDERS=)
        token=", authorization: 'Bearer secret'"
    fi
    docker run --detach --network none "${given[@]}" --name engine_try parcel_engine_try > /dev/null
    trap 'docker rm --force engine_try > /dev/null 2>&1 || true' EXIT
    ready=no
    for _ in $(seq 40); do
        if ask "fetch('http://127.0.0.1:8080/health').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"; then
            ready=yes
            break
        fi
        sleep 1
    done
    [ "$ready" = yes ] || { echo "The engine does not start"; docker logs engine_try; refused parcel_engine; exit 1; }
    answer="$(ask "fetch('http://127.0.0.1:8080/v1/track', {method: 'POST', headers: {'content-type': 'application/json'$token},
        body: JSON.stringify({number: 'RB123456785FR', carrier: 'la-poste'})}).then(r => r.text()).then(console.log)")"
    linked="$(ask "fetch('http://127.0.0.1:8081/shop-links', {method: 'POST', headers: {'content-type': 'application/json'$token},
        body: JSON.stringify({links: [{url: 'https://track.aftership.com/colissimo/6A12345678901', words: ''}]})})
        .then(r => r.text()).then(console.log)")"
    grep -q '"carrier":"la-poste"' <<< "$linked" || { echo "The links of shops are not read: $linked"; exit 1; }
    grep -q ' resolved"\]' <<< "$linked" || { echo "What the links gave is not told: $linked"; exit 1; }
    # A name that is public when it is checked, then leads to the home network when the connection is made.
    kept_out="$(ask "const dns = require('node:dns'), {syncBuiltinESMExports} = require('node:module');
        require('node:dns/promises').lookup = async () => [{address: '93.184.216.34', family: 4}];
        dns.lookup = (host, options, done) => options.all ? done(null, [{address: '127.0.0.1', family: 4}]) : done(null, '127.0.0.1', 4);
        syncBuiltinESMExports();
        let reached = false;
        require('node:http').createServer((_, answer) => { reached = true; answer.end(); }).listen(80, '127.0.0.1', async () => {
            const {publicFetch} = await import('/app/shop-links.mjs');
            const failed = await publicFetch('http://shop.example/').then(() => false, () => true);
            console.log(failed && !reached ? 'kept out' : 'reached');
            process.exit();
        });")"
    grep -q '^kept out$' <<< "$kept_out" || { echo "A link reaches the home network: $kept_out"; exit 1; }
    asked=false
    if grep -q '"UPU"' <<< "$answer"; then asked=true; fi
    if [ "$mode" = docker ]; then
        code="$(ask "fetch('http://127.0.0.1:8081/shop-links', {method: 'POST', body: '{\"links\": []}'}).then(r => console.log(r.status))")"
        [ "$code" = 401 ] || { echo "The links of shops are read without the token: $code"; exit 1; }
    fi
    echo "With $mode, setting $setting: Universal Postal Union asked: $asked"
    [ "$asked" = "$setting" ] || { echo "$answer"; exit 1; }
    docker stop engine_try > /dev/null
    docker rm engine_try > /dev/null
done

denials="$(refused parcel_engine)"
[ -z "$denials" ] || { echo "The security profile refuses what the engine needs:"; echo "$denials"; exit 1; }
