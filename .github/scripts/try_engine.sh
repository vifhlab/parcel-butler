#!/usr/bin/env bash
# Builds the engine app as the Supervisor would, then checks that it answers and asks the Universal Postal Union only
# when the setting is on. The number is not valid, and the containers have no network: no carrier is contacted.
set -euo pipefail
cd "$(dirname "$0")/../.."
source .github/scripts/supervisor_options.sh
docker build --quiet --tag parcel_engine_try parcel_engine
confine parcel_engine

ask() { docker exec engine_try node -e "$1"; }

for setting in true false; do
    folder="$(mktemp -d)"
    echo "{\"postal_union\": $setting, \"browser_url\": \"\"}" > "$folder/options.json"
    chmod 755 "$folder"  # root reads it as any user would: the profile gives it no privilege over files
    docker run --detach --network none "${options[@]}" --volume "$folder:/data" --name engine_try parcel_engine_try > /dev/null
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
    answer="$(ask "fetch('http://127.0.0.1:8080/v1/track', {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({number: 'RB123456785FR', carrier: 'la-poste'})}).then(r => r.text()).then(console.log)")"
    linked="$(ask "fetch('http://127.0.0.1:8081/shop-links', {method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({links: [{url: 'https://track.aftership.com/colissimo/6A12345678901', words: ''}]})})
        .then(r => r.text()).then(console.log)")"
    grep -q '"carrier":"la-poste"' <<< "$linked" || { echo "The links of shops are not read: $linked"; exit 1; }
    grep -q ' resolved"\]' <<< "$linked" || { echo "What the links gave is not told: $linked"; exit 1; }
    asked=false
    if grep -q '"UPU"' <<< "$answer"; then asked=true; fi
    echo "Setting $setting: Universal Postal Union asked: $asked"
    [ "$asked" = "$setting" ] || { echo "$answer"; exit 1; }
    docker stop engine_try > /dev/null
    docker rm engine_try > /dev/null
done

denials="$(refused parcel_engine)"
[ -z "$denials" ] || { echo "The security profile refuses what the engine needs:"; echo "$denials"; exit 1; }
