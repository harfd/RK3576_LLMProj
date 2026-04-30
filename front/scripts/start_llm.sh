#!/usr/bin/env bash
set -euo pipefail

cd /home/kickpi/work/RK3576_LLMProj/llm/rknn-llm/examples/DeepSeek-R1-Distill-Qwen-1.5B_Demo/deploy/build
exec ./llm_demo /home/kickpi/work/RK3576_LLMProj/llm/models/DeepSeek-R1-Distill-Qwen-1.5B_w4a16_RK3576.rkllm
