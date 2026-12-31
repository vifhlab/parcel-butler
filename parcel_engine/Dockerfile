# The published engine, unchanged. Only its start is ours, to read the app's options, and the reading of the links of shops.
# This image is published as ghcr.io/vifhlab/parcel-engine: the license of the engine, in /app/LICENSE, has to stay in it.
FROM ghcr.io/plhery/universal-parcel-scraper:0.1941.0
# The Supervisor only lets root read the options: start.sh then switches to the image's own user.
USER root
COPY start.sh /start.sh
COPY shop-links.mjs /app/shop-links.mjs
ENV SCRAPER_RATE_LIMIT=300
EXPOSE 8081
CMD ["sh", "/start.sh"]
