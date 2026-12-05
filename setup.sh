#!/bin/bash
# Restore deps for the generators in a fresh container. Run from the yt-shorts dir.
set -e
cd "$(dirname "$0")"
python3 -c "import piper" 2>/dev/null || pip install -q piper-tts
python3 -c "import numpy, PIL" 2>/dev/null || pip install -q numpy pillow
if [ ! -f voices/en-us-ryan-high.onnx ]; then
  mkdir -p voices && cd voices
  curl -sSLf -o v.tgz https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-ryan-high.tar.gz
  tar xzf v.tgz en-us-ryan-high.onnx en-us-ryan-high.onnx.json && rm v.tgz
fi
echo setup-ok
