#!/usr/bin/env bash
# The image of the engine, that the app downloads and that can also be run with Docker alone.
#
# Usage: engine_image.sh publish   builds it for both processors and publishes it, unless it is already there
#        engine_image.sh check     anyone can download it, and it was built from the files of this commit
set -euo pipefail
cd "$(dirname "$0")/../.."
folder=parcel_engine
name="$(sed -n 's/^image: //p' $folder/config.yaml)"
version_of() { sed -n 's/^version: "\(.*\)"$/\1/p'; }
version="$(version_of < $folder/config.yaml)"
content="$(cat $folder/Dockerfile $folder/start.sh $folder/shop-links.mjs | sha256sum | cut -d' ' -f1)"
label=io.github.vifhlab.content

# published: the content label of the published image, once per processor. As anyone would see it, without an account.
published() {
    local account
    account="$(mktemp -d)"
    DOCKER_CONFIG="$account" docker buildx imagetools inspect "$name:$version" --format '{{json .Image}}' \
        | jq -r --arg label "$label" '.["linux/amd64", "linux/arm64"].config.Labels[$label] // "none"' | sort -u
}

case "${1:-}" in
    publish)
        there="$(published 2> /dev/null || true)"
        if [ "$there" = "$content" ]; then
            echo "$name:$version is already published."
            exit 0
        fi
        # Once a release uses a version, its image never changes.
        released="$(git show origin/main:$folder/config.yaml)"
        if [ "$(version_of <<< "$released")" = "$version" ] && grep -q '^image: ' <<< "$released"; then
            echo "::error::Version $version is already in a release: raise the last number of the version of the app."
            exit 1
        fi
        about="The engine universal-parcel-scraper, by Paul-Louis Hery, with the start and the reading of the links of shops of Parcel Butler. Not an official image of the engine. Noncommercial use only (PolyForm Noncommercial 1.0.0)."
        docker buildx create --use > /dev/null
        docker buildx build --platform linux/amd64,linux/arm64 --provenance=false --push --tag "$name:$version" \
            --label "$label=$content" --label "io.hass.version=$version" --label io.hass.type=app \
            --label "org.opencontainers.image.version=$version" \
            --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" \
            --label org.opencontainers.image.source=https://github.com/vifhlab/parcel-butler \
            --label "org.opencontainers.image.description=$about" \
            --annotation "index:org.opencontainers.image.source=https://github.com/vifhlab/parcel-butler" \
            --annotation "index:org.opencontainers.image.licenses=PolyForm-Noncommercial-1.0.0" \
            --annotation "index:org.opencontainers.image.description=$about" $folder
        ;;
    check)
        there="$(published)" || { echo "::error::$name:$version cannot be downloaded without an account. Is the package public?"; exit 1; }
        [ "$there" = "$content" ] || { echo "::error::$name:$version was not built from the files of this commit."; exit 1; }
        echo "$name:$version is public, and up to date."
        ;;
    *) echo "Usage: $0 publish|check"; exit 2 ;;
esac
