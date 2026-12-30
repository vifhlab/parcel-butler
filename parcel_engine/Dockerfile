# The published engine, unchanged. Only its start is ours, to read the app's options, and the reading of the links of shops.
FROM ghcr.io/plhery/universal-parcel-scraper:0.1941.0
USER root
COPY start.sh /start.sh
COPY shop-links.mjs /app/shop-links.mjs
CMD ["sh", "/start.sh"]
