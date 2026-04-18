// sherpa-onnx/csrc/sherpa-onnx-microphone.cc
//
// Copyright (c)  2022-2023  Xiaomi Corporation

/*
1. 语音采集​：通过 PortAudio 捕获麦克风音频流
2. 实时识别​：使用 Sherpa-Onnx 流式模型进行语音识别，生成文本
3. 结果处理​：识别结果通过 ZeroMQ 发送到 LLM/TTS 服务
4. 控制流​：支持中断信号处理和动态等待机制
*/

#include <signal.h>
#include <stdio.h>
#include <stdlib.h>

#include <algorithm>
#include <clocale>
#include <cwctype>

#include "ZmqClient.h"
#include "portaudio.h"  // NOLINT
#include "sherpa-onnx/csrc/display.h"
#include "sherpa-onnx/csrc/microphone.h"
#include "sherpa-onnx/csrc/online-recognizer.h"

bool stop = false;
float mic_sample_rate = 16000;
bool wait = false;

/*
RecordCallback()
PortAudio 的实时采集回调，
当 wait == false 时，把 input_buffer 送入 OnlineStream::AcceptWaveform()
返回 paContinue/paComplete 由全局 stop 控制
这是“音频进入 ASR”的唯一入口
*/
static int32_t RecordCallback(const void *input_buffer,
                              void * /*output_buffer*/,
                              unsigned long frames_per_buffer,  // NOLINT
                              const PaStreamCallbackTimeInfo * /*time_info*/,
                              PaStreamCallbackFlags /*status_flags*/,
                              void *user_data) {
  // wait 标志位实现音频采集与TTS播放的互斥，
  // 当 wait=false 时（TTS已经播报完毕），将音频数据送入识别流水线
  if (!wait) {
    //PortAudio 回调要求 void* 通用指针，因此需要强制转换为语音识别流水线专用的 OnlineStream 对象指针
    auto stream = reinterpret_cast<sherpa_onnx::OnlineStream *>(user_data);
    // 音频数据注入：
    stream->AcceptWaveform(mic_sample_rate,
                           reinterpret_cast<const float *>(input_buffer),
                           frames_per_buffer);
  }

  return stop ? paComplete : paContinue;
}
/*
创建阶段:
OnlineRecognizer → CreateStream() → s (智能指针) → s.get() (原始指针)
                                                        ↓
                                               传递给 Pa_OpenStream

运行阶段:
麦克风 → PortAudio → RecordCallback(user_data) → reinterpret_cast → OnlineStream
         ↑                        ↑                                    ↓
    保存s.get()              恢复为stream指针                  AcceptWaveform()
*/



/*
Handler()
SIGINT 处理函数
Ctrl+C 时将 stop = true，主循环与回调都会收敛退出
*/
static void Handler(int32_t /*sig*/) {
  stop = true;
  fprintf(stderr, "\nCaught Ctrl + C. Exiting...\n");
}

/*
tolowerUnicode()
把识别文本做 Unicode 小写化（基于系统 locale）
仅用于显示输出，不影响识别结果本身
（解决中英混合文本会乱码问题）
*/
static std::string tolowerUnicode(const std::string &input_str) {
  // Use system locale
  std::setlocale(LC_ALL, "");

  // From char string to wchar string
  std::wstring input_wstr(input_str.size() + 1, '\0');
  std::mbstowcs(&input_wstr[0], input_str.c_str(), input_str.size());
  std::wstring lowercase_wstr;

  for (wchar_t wc : input_wstr) {
    if (std::iswupper(wc)) {
      lowercase_wstr += std::towlower(wc);
    } else {
      lowercase_wstr += wc;
    }
  }

  // Back to char string
  std::string lowercase_str(input_str.size() + 1, '\0');
  std::wcstombs(&lowercase_str[0], lowercase_wstr.c_str(),
                lowercase_wstr.size());

  return lowercase_str;
}


/*
main() 该架构由官方给出

*/
int32_t main(int32_t argc, char *argv[]) {
  signal(SIGINT, Handler);
  // 初始化：注册信号、创建 ZmqClient（LLM:6666，block:6677）
  zmq_component::ZmqClient client;
  zmq_component::ZmqClient block_client("tcp://localhost:6677");

  const char *kUsageMessage = R"usage(
This program uses streaming models with microphone for speech recognition.
Usage:

  ./bin/sherpa-onnx-microphone \
    --tokens=/path/to/tokens.txt \
    --encoder=/path/to/encoder.onnx \
    --decoder=/path/to/decoder.onnx \
    --joiner=/path/to/joiner.onnx \
    --provider=cpu \
    --num-threads=1 \
    --decoding-method=greedy_search

Please refer to
https://k2-fsa.github.io/sherpa/onnx/pretrained_models/index.html
for a list of pre-trained models to download.
)usage";
  // ParseOptions + OnlineRecognizerConfig 校验
  sherpa_onnx::ParseOptions po(kUsageMessage);
  sherpa_onnx::OnlineRecognizerConfig config;

  config.Register(&po);
  po.Read(argc, argv);
  if (po.NumArgs() != 0) {
    po.PrintUsage();
    exit(EXIT_FAILURE);
  }

  fprintf(stderr, "%s\n", config.ToString().c_str());

  if (!config.Validate()) {
    fprintf(stderr, "Errors in config!\n");
    return -1;
  }

  sherpa_onnx::OnlineRecognizer recognizer(config);
  auto s = recognizer.CreateStream();

  sherpa_onnx::Microphone mic;

  PaDeviceIndex num_devices = Pa_GetDeviceCount();
  fprintf(stderr, "Num devices: %d\n", num_devices);

  int32_t device_index = Pa_GetDefaultInputDevice();

  if (device_index == paNoDevice) {
    fprintf(stderr, "No default input device found\n");
    fprintf(stderr, "If you are using Linux, please switch to \n");
    fprintf(stderr, " ./bin/sherpa-onnx-alsa \n");
    exit(EXIT_FAILURE);
  }

  const char *pDeviceIndex = std::getenv("SHERPA_ONNX_MIC_DEVICE");
  if (pDeviceIndex) {
    fprintf(stderr, "Use specified device: %s\n", pDeviceIndex);
    device_index = atoi(pDeviceIndex);
  }

  for (int32_t i = 0; i != num_devices; ++i) {
    const PaDeviceInfo *info = Pa_GetDeviceInfo(i);
    fprintf(stderr, " %s %d %s\n", (i == device_index) ? "*" : " ", i,
            info->name);
  }

  PaStreamParameters param;
  param.device = device_index;

  fprintf(stderr, "Use device: %d\n", param.device);

  const PaDeviceInfo *info = Pa_GetDeviceInfo(param.device);
  fprintf(stderr, "  Name: %s\n", info->name);
  fprintf(stderr, "  Max input channels: %d\n", info->maxInputChannels);

  param.channelCount = 1;
  param.sampleFormat = paFloat32;

  param.suggestedLatency = info->defaultLowInputLatency;
  param.hostApiSpecificStreamInfo = nullptr;
  const char *pSampleRateStr = std::getenv("SHERPA_ONNX_MIC_SAMPLE_RATE");
  if (pSampleRateStr) {
    fprintf(stderr, "Use sample rate %f for mic\n", mic_sample_rate);
    mic_sample_rate = atof(pSampleRateStr);
  }
  float sample_rate = 16000;

  // 开流：Pa_OpenStream() 绑定 RecordCallback()，然后 Pa_StartStream()
  PaStream *stream;
  PaError err =
      Pa_OpenStream(&stream, &param, nullptr, /* &outputParameters, */
                    sample_rate,
                    0,          // frames per buffer
                    paClipOff,  // we won't output out of range samples
                                // so don't bother clipping them
                    RecordCallback, s.get());
  if (err != paNoError) {
    fprintf(stderr, "portaudio error: %s\n", Pa_GetErrorText(err));
    exit(EXIT_FAILURE);
  }
  // 开始实时采集 
  err = Pa_StartStream(stream);
  fprintf(stderr, "Started 111111111\n");

  if (err != paNoError) {
    fprintf(stderr, "portaudio error: %s\n", Pa_GetErrorText(err));
    exit(EXIT_FAILURE);
  }

  std::string last_text;
  int32_t segment_index = 0;
  sherpa_onnx::Display display(30);
  while (!stop) {
    // 把已就绪音频块持续 DecodeStream
    while (recognizer.IsReady(s.get())) {
      recognizer.DecodeStream(s.get());
    }
    //取当前文本 GetResult().text
    auto text = recognizer.GetResult(s.get()).text;
    // 静音检测-VAD  流式识别，需要确认：哪里终止的地方
    bool is_endpoint = recognizer.IsEndpoint(s.get());

    if (is_endpoint && !config.model_config.paraformer.encoder.empty()) {
      // For streaming paraformer models, since it has a large right chunk size
      // we need to pad it on endpointing so that the last character
      // can be recognized
      std::vector<float> tail_paddings(static_cast<int>(1.0 * mic_sample_rate));
      s->AcceptWaveform(mic_sample_rate, tail_paddings.data(),
                        tail_paddings.size());
      while (recognizer.IsReady(s.get())) {
        recognizer.DecodeStream(s.get());
      }
      text = recognizer.GetResult(s.get()).text;
    }
    //文本有更新就 display.Print
    if (!text.empty() && last_text != text) {
      last_text = text;

      display.Print(segment_index, tolowerUnicode(text));
      fflush(stderr);
    }
    
    //endpoint 且文本非空时，先把识别文本发给 LLM
    if (is_endpoint) {
      if (!text.empty()) {

        auto response = client.request(text);
        std::cout << "[llm -> voice] received: " << response << std::endl;

        wait = true;
        auto block_response = block_client.request("block");
        std::cout << "[tts -> voice] received: " << block_response << std::endl;
        wait = false;

        ++segment_index;
      }

      recognizer.Reset(s.get());
    }

    Pa_Sleep(20);  // sleep for 20ms
  }

  err = Pa_CloseStream(stream);
  if (err != paNoError) {
    fprintf(stderr, "portaudio error: %s\n", Pa_GetErrorText(err));
    exit(EXIT_FAILURE);
  }

  return 0;
}
