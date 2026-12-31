#!/bin/sh
# As an app, the settings are the options, which the Supervisor only lets root read. Elsewhere, they are the engine's own
# variables. The engine then runs as the image's own user.
set -e
if [ -f /data/options.json ]; then
    postal_union=$(node -p 'JSON.parse(require("fs").readFileSync("/data/options.json", "utf8")).postal_union')
    # Never a commercial tracker: the Universal Postal Union, or nobody but the carriers.
    if [ "$postal_union" = "false" ]; then
        export SCRAPER_PROVIDERS=""
    else
        export SCRAPER_PROVIDERS="UPU"
    fi
    # The address of the Parcel Browser app, empty without it.
    FLARESOLVERR_URL=$(node -p 'JSON.parse(require("fs").readFileSync("/data/options.json", "utf8")).browser_url || ""')
    export FLARESOLVERR_URL
fi
exec setpriv --reuid=node --regid=node --init-groups env HOME=/home/node \
    node --import /app/shop-links.mjs dist/cli/index.js serve
