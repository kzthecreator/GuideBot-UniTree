# point_1不停播唤醒词录音

```bash
conda activate GuideBot
python test/diagnostics/audio/collect_wake_during_tour.py
```

第一次Enter授权采音和扬声器启动。之后每次空Enter只记一次“即将说唤醒词”，看到“请说唤醒词”后说当前词（默认读取GuideBot/conversation/config/frontend/wake_words.txt），不需要结束键。没有ASR、唤醒检测、AEC、降噪、AGC或云端连接；关键词不会打断讲稿。完整播放assets/audio/point_1.wav（193.78秒），等扬声器估计排空后自动结束，无额外结束键。stop或Ctrl+C可提前结束并保留录音。

默认结果目录：~/.local/state/guidebot/experiments/wake-point1-日期时间-随机号/（遵循XDG_STATE_HOME）。程序最后打印绝对路径。

- microphone-8ch-16k.wav：M260C全部8通道原始PCM。
- microphone-16k.wav：与正式链路一致的0—5通道混音，未经DSP。
- narration-source-24k.wav：本次播放源的完整快照与SHA256。
- speaker-reference-16k.wav：SDK实际提交的增益后、重采样后参考音频。
- speaker-reference-index.jsonl：每次提交的样本偏移、时间、RPC结束和返回码。它是提交参考，不是声学回录。
- capture-index.jsonl：采集seq、样本偏移、接收/消费时间。
- events.jsonl：标记、播放事件、采集间隙和停止原因。
- session.json：wake_markers、参数、最终状态、采集统计。

每个wake.mark保存按键相对时间、当时已保存的麦克风样本偏移及估计播放位置，不标结束，也不自动切片。按键意味着即将开口，不是精确语音起点；后续评估需从原声定位真实唤醒词开始。若有capture.gap，按seq和索引重建时间轴，不能忽略缺口后把拼接WAV时间当真实时钟。

播放复用正式StreamingSpeaker，默认SDK音量100%、固定增益1.5；可用--gain调整。串口可通过--control、--data指定。启动设备均在用户Enter授权之后，无ROS/导航/动作启动。

13项无硬件离线回归通过：连续标记不切换开始/结束、标记不取消播放、必须等播放排空才完成、取消授权不创建设备、自然结束自动保存，以及既有M260C录音回归。未实际启动采音或播放。

## 实时识别验收：只打印，不打断

```bash
python test/diagnostics/audio/collect_wake_during_tour.py --detect-wake
```

首次Enter授权后加载模型，再开始采音/播放。此模式实时使用冻结最佳方案LocalVQEEcho v1.4 200K、threads1、delay0（无CalibratedEcho自动校准），六麦混音→AEC→SeACo 2秒窗/1秒步；关键词固定“小波”，热词“小波 小波小波”。不额外降噪/AGC、不连接云端。识别到打印“检测到小波／小波小波；讲稿继续播放”，不取消或暂停音频。

AEC与ASR在实际收音期间运行，不读取预处理缓存。Enter仍只标记说话意图，播放排空后自动结束。保存原有轨道，并新增microphone-aec-16k.wav、aec-index.jsonl、wake.detected及asr.*事件、session.json.live_wake统计（命中次数、跳过窗口、队列峰值、AEC耗时）。检测次数可能包含重复或误触发，不能未经标记关联就当作成功次数。

采集与处理线程独立；队列超载会显式报错停止，不静默丢帧后继续宣称正常。小缺口补静音，大缺口重置处理时间轴并保留缺口前完整ASR任务。
