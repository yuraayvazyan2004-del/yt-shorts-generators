#!/bin/bash
# Build whisper.cpp (whisper-cli) and download a ggml model for subtitles.
# Needs github.com and huggingface.co (+ its CDN hosts) in the cloud environment.
# Usage: ./setup_whisper.sh [model]   (default: small.en; others: base.en, medium.en)
set -e
cd "$(dirname "$0")"
MODEL="${1:-small.en}"
TAG="v1.9.6"
if [ ! -x whisper/bin/whisper-cli ]; then
  rm -rf whisper/src && mkdir -p whisper
  git -c advice.detachedHead=false clone -q --depth 1 --branch "$TAG" https://github.com/ggml-org/whisper.cpp whisper/src
  cmake -S whisper/src -B whisper/src/build -DCMAKE_BUILD_TYPE=Release \
    -DWHISPER_BUILD_TESTS=OFF -DBUILD_SHARED_LIBS=OFF >/dev/null
  cmake --build whisper/src/build -j"$(nproc)" --target whisper-cli >/dev/null
  mkdir -p whisper/bin && cp whisper/src/build/bin/whisper-cli whisper/bin/
  rm -rf whisper/src
fi
if [ ! -s "whisper/models/ggml-$MODEL.bin" ]; then
  mkdir -p whisper/models
  curl -sSLf -o "whisper/models/ggml-$MODEL.bin.part" \
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-$MODEL.bin"
  mv "whisper/models/ggml-$MODEL.bin.part" "whisper/models/ggml-$MODEL.bin"
fi
echo whisper-ok
