#!/usr/bin/env bash
# Build RNNoise locally without installing anything system-wide.
set -euo pipefail
umask 077
dest="$(realpath "$1")"
mkdir -p "$dest"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
git clone --quiet --depth 1 --branch v0.2 https://github.com/xiph/rnnoise.git src
cd src
test "$(git rev-parse HEAD)" = 904a876dce1f9ab8860c0a5000ed151f9f6eef58
model=rnnoise_data-0b50c45.tar.gz
curl -fLsS --retry 2 --proto '=https' --proto-redir '=https' \
    "https://media.xiph.org/rnnoise/models/$model" -o "$model"
echo "4ac81c5c0884ec4bd5907026aaae16209b7b76cd9d7f71af582094a2f98f4b43  $model" | sha256sum -c -
./autogen.sh
./configure --disable-static CFLAGS="-O3 -march=native"
make -j4
install -m 600 .libs/librnnoise.so "$dest/librnnoise.so"
install -m 600 COPYING "$dest/RNNoise-COPYING"
