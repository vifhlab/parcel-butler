# The published browser service, unchanged. Only its settings are ours.
FROM ghcr.io/germondai/trawl:2.0.1
# The browser starts with the first request and stops after ten idle minutes. Pages are not logged: their address can
# hold a parcel number. The bundled ad blocker would download filter lists.
ENV BROWSER_COLD_BOOT=true \
    BROWSER_IDLE_TIMEOUT_MS=600000 \
    BROWSER_BLOCK_ADS=false \
    LOG_LEVEL=warn
