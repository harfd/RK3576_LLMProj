# RK3576 前端控制台

## 目标

该目录提供一个轻量级控制台，用于在开发板触控屏上完成：

- 一键启动/停止 `tts`、`llm`、`voice`
- 查看服务状态
- 在服务状态卡片内单独启动/停止/重启某个模块
- 查看 CPU / 内存实时占用
- 查看 ASR / LLM / TTS 文本流转
- 查看最近日志和异常信息

## 当前实现

采用：

- 后端：`FastAPI`
- 前端：原生 `HTML/CSS/JavaScript`

这样做的好处是：

- 不需要 `Node.js`、`npm`、`vite`
- 开发板上部署更轻
- 后续如果串口屏能打开浏览器页面，可直接使用

## 需要的额外工具

首版只需要：

1. `python3`
2. `pip`
3. `FastAPI`
4. `Uvicorn`
5. `chromium` 或其他浏览器

安装方式：

```bash
cd /home/kickpi/work/RK3576_LLMProj/front
python3 -m pip install -r backend/requirements.txt
```

如果你的开发板没有 `pip`，还需要先补齐 Python 包管理环境。

## 运行方式

```bash
cd /home/kickpi/work/RK3576_LLMProj/front
./run_front.sh
```

默认访问地址：

```text
http://<开发板IP>:8090
```

如果是在开发板本机 5 寸触控屏上直接使用，推荐：

```bash
cd /home/kickpi/work/RK3576_LLMProj/front
./launch_kiosk.sh
```

它会：

1. 启动 FastAPI 后端
2. 自动用 `chromium` 全屏打开控制台

如果板端浏览器或显示驱动不稳定，可以先只启动后端：

```bash
cd /home/kickpi/work/RK3576_LLMProj/front
./run_front.sh
```

然后在板端桌面里手动打开：

```text
http://127.0.0.1:8090
```

停止后端服务：

```bash
cd /home/kickpi/work/RK3576_LLMProj/front
./stop_front.sh
```

## 目录说明

```text
front/
├── backend/
├── frontend/
├── scripts/
├── run_front.sh
└── README.md
```

## 后续需要确认的事项

如果“串口屏”不是浏览器/WebView，而是纯串口 HMI 屏，那么当前这版前端不能直接显示到屏上。  
这种情况下需要再增加一层：

- Web 控制台 -> 串口协议适配层 -> 串口屏

届时需要确认：

1. 串口屏品牌/型号
2. 是否支持 HTML/WebView
3. 是否只能通过串口指令切页和写控件

## 当前结论

你现在这块屏是由 RK3576 自己跑 Linux 图形界面和浏览器显示，所以当前 `front` 这套实现可以直接沿用，不需要改成串口控件协议方案。

## 排障建议

如果 `launch_kiosk.sh` 后板端卡死或图形异常，优先检查：

1. `front/front_backend.log`
2. `front/runtime_logs/chromium.log`
3. `front/runtime_logs/tts.log`
4. `front/runtime_logs/llm.log`
5. `front/runtime_logs/voice.log`

如果是首次联调，建议先不要点“启动全部”，而是按顺序单独启动：

1. `TTS`
2. `LLM`
3. `Voice`

这样更容易判断是浏览器、模型加载还是音频模块导致板端异常。
