# RK3576_LLMProj 前端一键控制与文字可视化设计方案

## 1. 目标

在当前项目基础上新增一个轻量级前端控制模块，实现以下能力：

1. 一键启动整个语音交互链路
2. 一键停止整个语音交互链路
3. 支持单模块启动/停止：`voice`、`llm`、`tts`
4. 实时可视化文本流转过程
5. 展示当前模块运行状态、日志和异常信息

本方案优先保证：

- 对现有 C++ 推理链路改动尽量小
- 可以先跑通，再逐步增强
- 适合 RK3576 端侧 Linux 环境部署

---

## 2. 当前项目现状

从现有代码看，系统已经是“三进程串联”的结构：

1. `voice` 负责麦克风采集和流式 ASR
2. `llm` 负责大模型推理
3. `tts` 负责文本转语音与播放

当前关键通信关系如下：

- `voice -> llm`：默认通过 `tcp://localhost:6666`
  - 参考：`zmq-comm-kit/include/ZmqClient.h`
  - 参考：`llm/rknn-llm/examples/DeepSeek-R1-Distill-Qwen-1.5B_Demo/deploy/src/llm_demo.cpp`
- `llm -> tts`：`tcp://localhost:7777`
  - 参考：`tts/tts_server/src/main.cpp`
- `voice <-> tts 播放状态同步`：`tcp://localhost:6677`
  - 参考：`voice/sherpa-onnx/sherpa-onnx/voice/sherpa-onnx-microphone.cc`
  - 参考：`tts/tts_server/src/main.cpp`

当前启动方式是手动在多个终端分别运行：

- `tts_server`
- `llm_demo`
- `sherpa-onnx-microphone-test1`

这意味着项目已经具备前端控制的基础，但还缺少：

- 统一进程编排
- 统一状态管理
- 统一日志采集
- 统一的 Web 可视化界面

---

## 3. 推荐方案总览

建议在项目主目录下新增一个独立的 `web_console/` 模块，作为“前端控制层”。

推荐技术选型：

- 后端：`Python + FastAPI`
- 前端：`HTML + CSS + JavaScript` 或 `Vue`
- 实时通信：`SSE` 优先，必要时再升级为 `WebSocket`

推荐原因：

1. 当前主业务已经由 C++ 实现，控制层不要再和推理层强耦合
2. Python 更适合做多进程启动、日志读取、状态聚合、接口暴露
3. FastAPI 体积轻，部署简单，适合嵌入式 Linux
4. 前端仅负责操作和展示，不参与核心推理，不会影响现有性能链路

---

## 4. 模块设计

### 4.1 新增目录建议

建议新增如下目录：

```text
RK3576_LLMProj/
├── web_console/
│   ├── backend/
│   │   ├── app.py
│   │   ├── config.py
│   │   ├── service_manager.py
│   │   ├── event_bus.py
│   │   ├── log_parser.py
│   │   └── requirements.txt
│   ├── frontend/
│   │   ├── index.html
│   │   ├── style.css
│   │   └── app.js
│   └── scripts/
│       ├── start_all.sh
│       ├── stop_all.sh
│       ├── start_tts.sh
│       ├── start_llm.sh
│       └── start_voice.sh
└── FRONTEND_CONTROL_DESIGN.md
```

---

### 4.2 整体职责划分

#### A. `scripts/`

职责：

- 固化现有 README 中的启动命令
- 避免前端后端直接拼接长命令
- 后续方便单独调试每个模块

例如：

- `start_tts.sh`
- `start_llm.sh`
- `start_voice.sh`

每个脚本只负责启动一个进程，并保证：

- 工作目录正确
- 模型路径正确
- `taskset` 参数固定
- 标准输出和错误输出可被上层读取

#### B. `backend/service_manager.py`

职责：

- 管理三个服务进程的启动、停止、重启
- 记录 PID、启动时间、退出码
- 检测是否运行中
- 捕获 stdout/stderr 并转成事件

建议维护一个统一状态表：

```python
services = {
    "tts": {"status": "stopped", "pid": None},
    "llm": {"status": "stopped", "pid": None},
    "voice": {"status": "stopped", "pid": None},
}
```

状态建议包含：

- `stopped`
- `starting`
- `running`
- `stopping`
- `error`

#### C. `backend/log_parser.py`

职责：

- 解析三个服务输出的日志文本
- 提炼成前端可消费的结构化事件

例如转成：

```json
{
  "type": "asr_text",
  "service": "voice",
  "text": "你好，请介绍一下你自己",
  "timestamp": 1710000000
}
```

#### D. `backend/event_bus.py`

职责：

- 维护事件队列
- 把服务状态变化和日志解析结果统一推送给前端

建议第一版使用 `SSE`：

- 实现简单
- 浏览器兼容好
- 非双向交互场景足够

#### E. `frontend/`

职责：

- 提供页面按钮
- 实时展示状态
- 可视化文本流转
- 展示运行日志

---

## 5. 前端页面设计

建议页面分成 4 个区域：

### 5.1 顶部控制区

按钮建议：

- `启动全部`
- `停止全部`
- `重启全部`
- `启动 TTS`
- `启动 LLM`
- `启动 Voice`
- `停止 TTS`
- `停止 LLM`
- `停止 Voice`

展示内容：

- 当前系统总状态
- 当前时间
- 最后一次错误提示

### 5.2 服务状态区

每个模块一个卡片：

- `TTS`
- `LLM`
- `Voice`

每张卡片显示：

- 运行状态
- PID
- 启动时长
- 最近心跳/最近日志时间
- 最近错误信息

颜色建议：

- 绿色：`running`
- 黄色：`starting/stopping`
- 灰色：`stopped`
- 红色：`error`

### 5.3 文本可视化区

这是本次功能的核心区域，建议按语音链路顺序展示：

1. `ASR 识别文本`
2. `LLM 输入文本`
3. `LLM 输出文本`
4. `TTS 播报文本`

建议以时间流形式展示：

```text
[12:10:01] ASR: 今天天气怎么样
[12:10:01] LLM_IN: 今天天气怎么样
[12:10:02] LLM_OUT: 今天天气晴朗，适合出行
[12:10:03] TTS: 今天天气晴朗，适合出行
```

如果要做得更直观，可以改成“会话卡片”模式：

- 一次用户说话对应一个会话
- 一个会话内展示从 ASR 到 TTS 的完整链路

这比单纯日志流更利于调试。

### 5.4 原始日志区

用于展示原始 stdout/stderr：

- 支持按服务过滤
- 支持自动滚动
- 支持清屏

这一区主要用于开发调试，不必做复杂样式。

---

## 6. 推荐接口设计

后端建议提供以下接口：

### 6.1 服务控制接口

```text
GET  /api/status
POST /api/start/all
POST /api/stop/all
POST /api/restart/all
POST /api/start/{service}
POST /api/stop/{service}
POST /api/restart/{service}
```

其中 `{service}` 取值：

- `tts`
- `llm`
- `voice`

### 6.2 实时事件接口

```text
GET /api/events
```

返回 `SSE` 流，事件类型建议包括：

- `service_status`
- `asr_text`
- `llm_input`
- `llm_chunk`
- `llm_output`
- `tts_text`
- `tts_done`
- `raw_log`
- `error`

### 6.3 日志查询接口

```text
GET /api/logs?service=voice
GET /api/logs?service=llm
GET /api/logs?service=tts
```

---

## 7. 如何从现有程序中提取可视化文本

这是落地时最关键的一步。

### 7.1 第一阶段：不改 C++ 主逻辑，直接解析 stdout

当前代码已经输出了不少关键日志：

- `voice`
  - `display.Print(...)` 会显示识别文本
  - `[llm -> voice] received: ...`
- `llm`
  - `[voice -> llm] received: ...`
  - `printf("%s", result->text);`
- `tts`
  - `[llm -> tts] received: ...`
  - `[TTS infer] Inferring text: ...`

因此第一版可以直接在后端中：

1. 用 `subprocess.Popen(..., stdout=PIPE, stderr=PIPE)` 启动进程
2. 持续读取每个进程输出
3. 用正则或关键字匹配提取事件
4. 推送给前端页面

优点：

- 开发快
- 不破坏现有主链路

缺点：

- 日志格式不统一
- 某些文本只能“猜测语义”
- `llm` 的分段输出不够标准化

### 7.2 第二阶段：对三个模块做“最小增强”

为了让前端展示更稳定，建议后续对现有 C++ 代码增加统一事件日志格式。

建议新增统一打印格式：

```text
[EVENT][ASR_TEXT] 你好
[EVENT][LLM_INPUT] 你好
[EVENT][LLM_CHUNK] 我是一个离线语音助手
[EVENT][LLM_FINAL] 我是一个离线语音助手
[EVENT][TTS_TEXT] 我是一个离线语音助手
[EVENT][TTS_DONE] ok
```

这样后端就不需要复杂解析，只要做前缀识别即可。

建议优先修改这些文件：

- `voice/sherpa-onnx/sherpa-onnx/voice/sherpa-onnx-microphone.cc`
- `llm/rknn-llm/examples/DeepSeek-R1-Distill-Qwen-1.5B_Demo/deploy/src/llm_demo.cpp`
- `tts/tts_server/src/main.cpp`

这类改动不影响原有 ZeroMQ 通信，只是新增标准化输出，风险很低。

---

## 8. 一键开启/关闭的实现方式

### 8.1 启动策略

建议启动顺序固定为：

1. `tts`
2. `llm`
3. `voice`

原因：

- `voice` 启动后会尽快进入采集状态
- 若 `llm` 和 `tts` 未就绪，容易出现请求失败或阻塞

### 8.2 停止策略

建议停止顺序固定为：

1. `voice`
2. `llm`
3. `tts`

原因：

- 先停止输入源
- 再停止中间推理
- 最后停止播报

### 8.3 停止方式

建议优先发送 `SIGINT`，因为当前 `voice` 和 `llm` 已有信号退出逻辑。

后端流程建议：

1. 发送 `SIGINT`
2. 等待 3 到 5 秒
3. 若未退出，再发送 `SIGTERM`
4. 仍未退出时才考虑 `SIGKILL`

这样更安全，不容易破坏资源释放。

---

## 9. 推荐实现细节

### 9.1 后端配置文件

建议在 `web_console/backend/config.py` 中统一定义：

- 项目根目录
- 各模块工作目录
- 各启动命令
- 模型路径
- HTTP 服务端口

例如：

```python
SERVICES = {
    "tts": {
        "cwd": "/home/kickpi/work/RK3576_LLMProj/tts/build",
        "cmd": ["taskset", "-c", "4,5", "./tts_server", "../models/single_speaker_fast.bin"],
    },
    "llm": {
        "cwd": "/home/kickpi/work/RK3576_LLMProj/llm/rknn-llm/examples/DeepSeek-R1-Distill-Qwen-1.5B_Demo/deploy/build",
        "cmd": ["./llm_demo", "/home/kickpi/work/RK3576_LLMProj/llm/models/DeepSeek-R1-Distill-Qwen-1.5B_w4a16_RK3576.rkllm"],
    },
    "voice": {
        "cwd": "/home/kickpi/work/RK3576_LLMProj/voice/models",
        "cmd": [
            "taskset", "-c", "0,1",
            "../sherpa-onnx/build/bin/sherpa-onnx-microphone-test1",
            "--tokens=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/tokens.txt",
            "--encoder=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/encoder-epoch-99-avg-1.int8.onnx",
            "--decoder=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/decoder-epoch-99-avg-1.onnx",
            "--joiner=./sherpa-onnx-streaming-zipformer-small-bilingual-zh-en-2023-02-16/joiner-epoch-99-avg-1.int8.onnx",
        ],
    },
}
```

### 9.2 前端展示方式

建议第一版采用单页仪表盘，避免过度设计。

建议页面交互：

- 点击 `启动全部` 后，按钮进入 loading 状态
- 服务卡片状态逐个从 `starting` 变为 `running`
- 文本区实时追加新内容
- 如果某模块退出，卡片立即变红，并显示最后 20 行日志摘要

### 9.3 文本会话组织

建议前端维护一个 `session_id` 概念。

判定方式可以先简单处理：

- 当 `voice` 识别出一次 endpoint 文本时，新建一条会话
- 同一会话内持续收集 `llm_input`、`llm_chunk`、`tts_text`

这样会比“纯日志滚动”更适合做答辩展示和现场演示。

---

## 10. 建议的实施顺序

### 第一阶段：先做可用版

目标：

- 页面能打开
- 能一键启动/停止
- 能看到三个模块状态
- 能看到原始日志和核心文本

实施内容：

1. 新建 `web_console/backend`
2. 编写 `config.py`
3. 编写 `service_manager.py`
4. 编写 `FastAPI` 控制接口
5. 编写简单前端页面
6. 用 stdout 日志做文本解析

### 第二阶段：增强可视化质量

目标：

- 文本展示更准确
- 页面更适合演示

实施内容：

1. 给 `voice/llm/tts` 增加统一 `[EVENT]` 日志前缀
2. 前端按会话维度组织展示
3. 增加错误弹窗和运行统计

### 第三阶段：增强稳定性

目标：

- 适合长期运行
- 出错后可自恢复

实施内容：

1. 增加自动重启策略
2. 增加健康检查
3. 增加日志落盘
4. 增加开机自启动支持

---

## 11. 需要修改的现有工程点

如果只做第一版，现有主工程几乎可以不改，只需要新增 `web_console/` 模块。

如果做第二版增强，建议修改点如下：

1. `voice` 模块
   - 在 endpoint 发送给 LLM 前，打印标准化 `ASR_TEXT`
   - 在收到 TTS 播放结束后，打印标准化 `TTS_DONE`

2. `llm` 模块
   - 在收到 ASR 文本时打印 `LLM_INPUT`
   - 在 callback 流式输出时打印 `LLM_CHUNK`
   - 在生成结束时打印 `LLM_FINAL`

3. `tts` 模块
   - 在收到待播报文本时打印 `TTS_TEXT`
   - 在播报结束时打印 `TTS_DONE`

这样前端展示会非常稳定。

---

## 12. 风险与注意事项

### 12.1 进程阻塞

如果直接读取子进程 stdout/stderr，必须使用异步线程或异步 IO，否则容易阻塞主服务。

### 12.2 日志格式不稳定

第一版靠“日志解析”实现文本可视化，开发快，但维护性一般，所以后续最好补统一事件前缀。

### 12.3 资源竞争

当前项目已经通过 `taskset` 绑定 CPU，前端控制层不要随意改变这些绑定参数。

### 12.4 浏览器部署方式

建议前端静态文件由 FastAPI 直接托管，避免再引入 Nginx，减少部署复杂度。

---

## 13. 最终建议

最适合当前项目的方案，不是直接把前端塞进 C++ 主工程，而是：

1. 保持 `voice`、`llm`、`tts` 作为现有核心服务不动
2. 在项目根目录新增 `web_console/` 作为控制层
3. 第一版先通过“进程管理 + 日志解析 + SSE 推送”完成一键启停和文字可视化
4. 第二版再给 C++ 模块补标准化事件日志，提升展示质量和稳定性

这样做的优点是：

- 开发快
- 对现有系统侵入小
- 便于演示
- 便于后续扩展为完整控制台

---

## 14. 结论

如果你要在这个项目里新增“前端一键式开启关闭和文字可视化”功能，推荐采用：

`Web 控制台 + Python 后端编排 + 现有 C++ 服务保持不变`

这是当前代码基础上成本最低、最稳妥、最容易快速落地的一条路径。

如果后续你愿意，我下一步可以继续直接帮你把这个方案落成代码骨架，先在项目里把 `web_console/` 的前后端目录和基础接口搭起来。
