#include "TTSModel.h"
#include "MessageQueue.h"
#include "AudioPlayer.h"
#include "TextProcessor.h"
#include "Utils.h"
#include "ZmqServer.h"

#include <thread>
#include <iostream>
#include <memory>
#include <condition_variable>
#include <mutex>

zmq_component::ZmqServer server("tcp://*:7777");
zmq_component::ZmqServer status_server("tcp://*:6677");

std::mutex playback_done_mutex;
std::condition_variable playback_done_cv;
bool playback_done = false;

void notify_playback_done()
{
    {
        std::lock_guard<std::mutex> lock(playback_done_mutex);
        playback_done = true;
    }
    playback_done_cv.notify_one();
}

void wait_last_audio_played()
{
    std::unique_lock<std::mutex> lock(playback_done_mutex);
    playback_done_cv.wait(lock, []
                          { return playback_done; });
    playback_done = false;
}

void trim_in_place(std::string &text)
{
    const char *spaces = " \t\n\r";
    const size_t start = text.find_first_not_of(spaces);
    if (start == std::string::npos)
    {
        text.clear();
        return;
    }

    const size_t end = text.find_last_not_of(spaces);
    text = text.substr(start, end - start + 1);
}

TextMessage parse_text_message(std::string text)
{
    TextMessage msg;
    const size_t end_pos = text.find("END");
    if (end_pos != std::string::npos)
    {
        msg.is_last = true;
        text = text.substr(0, end_pos);
    }

    trim_in_place(text);
    msg.text = std::move(text);
    return msg;
}

void synthesis_worker(DoubleMessageQueue &queue, TTSModel &model) {
    // utils::set_realtime_priority(pthread_self(), 99);

    while (true) {
        TextMessage msg = queue.pop_text();
        if (msg.should_stop) break;

        int32_t audio_len = 0;
        if (!msg.text.empty()) {
            std::cout << "[TTS infer] Inferring text: " << msg.text << std::endl;
            int16_t* wavData = model.infer(msg.text, audio_len);
            
            if (wavData && audio_len > 0) {
                auto audio_data = std::make_unique<int16_t[]>(audio_len);
                memcpy(audio_data.get(), wavData, audio_len * sizeof(int16_t));
                queue.push_audio(std::move(audio_data), audio_len, msg.is_last);
                model.free_data(wavData);
            } else if (msg.is_last) {
                auto empty_audio = std::make_unique<int16_t[]>(0);
                queue.push_audio(std::move(empty_audio), 0, true);
            }
        } else if (msg.is_last) {
            auto empty_audio = std::make_unique<int16_t[]>(0);
            queue.push_audio(std::move(empty_audio), 0, true);
        }
    }
}

void playback_worker(DoubleMessageQueue &queue, AudioPlayer &player) {
    while (true) {
        auto msg = queue.pop_audio();
        if (msg.data == nullptr) break;
        
        if (msg.length > 0) {
            player.play(msg.data.get(), msg.length * sizeof(int16_t), 1.0f);
        }
        
        if (msg.is_last) {
            notify_playback_done();
        }
    }
}

int main(int argc, char **argv) {
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <model_path>" << std::endl;
        return 1;
    }

    try {
    
        TTSModel model(argv[1]);   //加载 TTS 模型并执行推理
        AudioPlayer player;        //播放 PCM 音频
        DoubleMessageQueue queue;  //在线程之间传递文本和音频

        std::thread synthesis_thread(synthesis_worker, std::ref(queue), std::ref(model));
        std::thread playback_thread(playback_worker, std::ref(queue), std::ref(player));

        while (true) {
            std::string req = status_server.receive();
            std::cout << "[voice -> tts] received: " << req << std::endl;

            bool round_done = false;
            while (!round_done) {
                std::string text = server.receive();
                server.send("Echo: received");
                std::cout << "[llm -> tts] received: " << text << std::endl;

                TextMessage msg = parse_text_message(std::move(text));
                round_done = msg.is_last;

                if (!msg.text.empty() && msg.text.find("<think>") == std::string::npos) {
                    queue.push_text(msg);
                } else if (msg.is_last) {
                    queue.push_text({"", true, false});
                }
            }

            wait_last_audio_played();
            status_server.send("[tts -> voice]play end success");
        }

        // 清理
        queue.stop();
        synthesis_thread.join();
        playback_thread.join();
    } catch (const std::exception &e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return 1;
    }

    return 0;
}
