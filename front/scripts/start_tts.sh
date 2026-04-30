#!/usr/bin/env bash
set -euo pipefail

cd /home/kickpi/work/RK3576_LLMProj/tts/build
exec taskset -c 4,5 ./tts_server ../models/single_speaker_fast.bin
