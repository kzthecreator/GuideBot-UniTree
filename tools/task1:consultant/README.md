# 任务一问答测试

```bash
conda activate GuideBot
python 'tools/task1:consultant/test_conversation.py'
# 临时更换服务商，不修改全局默认：
python 'tools/task1:consultant/test_conversation.py' --voice-provider stepfun
```

VS Code直接运行也可，解释器使用GuideBot环境。首Enter授权后才连接云端和启动录音播放；直接进入任务一沙盘问答阶段，不需要先说唤醒词。聆听时完整识别到“小波小波”即正常退出，单独“小波”不退出，不进入任务二。回复播放期间不打断，沿用正式任务对迟到唤醒识别结果的处理。

每题开口前按一次空 Enter 标记开始，不提交语音或触发退出。stop或Ctrl+C可手动结束。

读取GuideBot/conversation/config/conversation.json的供应商、降噪、AGC和判停设置，以及GuideBot/task/consultant/providers/<供应商>/的prompt.md和skills.json；复用正式TaskConversation._options和同一个会话实现。可用--force-submit/--no-force-submit临时覆盖判停策略。

测试不启动ROS、导航栈、RViz、预录欢迎语或上肢动作，不能替代完整任务的系统验收。真实云端请求会产生API用量。日志、阶段录音、prompt/技能快照位于~/.local/state/guidebot/experiments/consultant-conversation-*；experiment.json记录wake_detected正常结束原因及识别时刻，result.json为会话汇总。可用--output指定新的实验目录，不覆盖已有目录。

## 静息完整双唤醒词测试

```bash
python 'tools/task1:consultant/test_idle_wake.py'
```

首Enter授权模型加载与录音；看到录音就绪后，每次Enter仅标记即将说“小波小波”，不用标记结束。只有同一个ASR识别窗内完整出现“小波小波”才确认，单独“小波”或跨窗两次单词不算。允许ASR分字空格，不跨标点拼接。持续多轮测试，stop或Ctrl+C结束保存；确认不会停止采音或触发对话。无云端、播放、导航、动作、AEC或VAD门控，使用正式静息DPDFNet→SeACo两秒窗/一秒步进；不改全局唤醒词配置。

实验目录~/.local/state/guidebot/experiments/idle-wake-double-*：microphone-8ch-16k.wav原始8通道、microphone-16k.wav原始混音、microphone-denoise-16k.wav降噪输出、wake-input-16k.wav实际识别输入、capture-index.jsonl采集索引、events.jsonl（wake.mark、asr.transcript、wake.confirmed等）、session.json和result.json。退出时补齐尾窗的确认标记final_flush=true，便于区别实时检测。--control/--data可指定串口；--output指定新目录。

独立 Qwen 测试默认保存整场诊断音轨。复现时读取整场 `microphone-uploaded-16k.wav` 和 `audio-index.jsonl`，从会话起点按每帧的 `elapsed`、`sample_offset` 和 `samples` 重建实时输入。保留背景声、自然停顿、发帧间隔及阶段切换。提问标记用于定位日志。
