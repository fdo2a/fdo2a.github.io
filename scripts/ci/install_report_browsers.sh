#!/usr/bin/env bash
# GitHub-hosted Ubuntu x64. Both the author and the retry worker use this setup.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT
archive=obscura-x86_64-linux.tar.gz
sha=ec768f4ebe0148c32985e62114397a86974691e9f0364d14b24057aab4df1bdd
if curl -fsSL --retry 2 --max-time 90 -o "$tmp/$archive" \
    "https://github.com/h4ckf0r0day/obscura/releases/download/v0.3.0/$archive" &&
    echo "$sha  $tmp/$archive" | sha256sum --check &&
    tar -xzf "$tmp/$archive" -C "$tmp" obscura obscura-worker &&
    "$tmp/obscura" --version; then
    sudo install -m 755 "$tmp/obscura" "$tmp/obscura-worker" /usr/local/bin/
else
    echo "::warning::Obscura download, verification or startup failed. Using Chromium."
fi
python3 -m playwright install --with-deps chromium
