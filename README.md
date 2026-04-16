# 端侧部署C++项目-基于DeepSeek与RK3576的模块化离线智能语音交互系统

## 项目视频文档解析
**添加微信**：auto_drive_yue

## 项目概述

本项目开发了一套**全离线、模块化**的智能语音交互系统，基于RK3576 NPU实现端到端智能语音交互流水线，集成**流式ASR、DeepSeek大模型推理、TTS语音合成-双缓冲队列**三大核心模块。系统采用松耦合架构，各模块通过**标准化接口(封装ZeroMQ通信协议)**交互，在嵌入式环境下实现4秒内的**语音输入→LLM思考→语音输出闭环**。

## 项目技术栈
**技术栈**：Linux、C++、ASR、RK芯片云端量化/端侧部署、TTS、ZeroMQ、CMake、多线程

## 项目架构
![System Architecture](docs/image.png) 

## 核心特性

- 🚀 **全离线部署**：不依赖云端服务，基于RK3576 NPU实现本地化推理
- 🔧 **模块化架构**：ASR/TTS/LLM模块通过ZeroMQ松耦合通信
- ⚡ **低延迟优化**：流式ASR + 双缓冲TTS队列实现快速响应


**启动TTS模块**
- cd ~/work/LLM_Voice_Flow/tts/build
- taskset -c 4,5 ./tts_server ../models/single_speaker_fast.bin

**启动DeepSeek大模型推理模块**
- cd ~/work/LLM_Voice_Flow/llm/rknn-llm/examples/DeepSeek-R1-Distill-Qwen-1.5B_Demo/deploy/build
- ./llm_demo ~/work/LLM_Voice_Flow/llm/models/DeepSeek-R1-Distill-Qwen-1.5B_w4a16_RK3576.rkllm 

**启动voice模块**
- cd ~/work/LLM_Voice_Flow/voicecd ~/work/LLM_Voice_Flow/voice/models/models
- taskset -c 0,1 ../sherpa-onnx/build/bin/sherpa-onnx-microphone-test1   --tokens=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/tokens.txt   --encoder=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/encoder-epoch-99-avg-1.int8.onnx   --decoder=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/decoder-epoch-99-avg-1.onnx   --joiner=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/joiner-epoch-99-avg-1.int8.onnx


#用户说话 - > voice语音识别:生成文本 -> DeepSeek大模型推理：生成文本 -> TTS语音生成：音频数据播报
文本大模型本质：文本输入，文本输出
可能会加一些多模态大模型：图像转成文本
后续全模态大模型：目前不适合端侧部署，因为端侧资源有限
