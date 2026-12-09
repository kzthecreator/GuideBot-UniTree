# 日常操作工具

一次性安装、迁移、修复工具放在 `test/tools`；这里保留经常运行的入口。

## 反复唤醒打断与续讲

在 GuideBot 环境、仓库根目录运行：

```bash
# 默认point1，本地模拟回复，无Qwen API调用
python tools/task2:guide/test_tour_wake.py
# point2，仍使用本地模拟回复
python tools/task2:guide/test_tour_wake.py --point 2
# 真实Qwen问答与函数规划续讲
python tools/task2:guide/test_tour_wake.py --point 1 --mode real
```

- 第一处Enter授权启动模型、录音和播放。
- 播放中每次Enter只记录“我即将说唤醒词”的时间，不会打断、暂停或续播。
- 说“小波”或“小波小波”触发真实本地唤醒识别并停止讲稿。
- 默认simulate模式不连接云端，等待2秒后模拟回复完成，从打断前最近的标点恢复。可用`--pause 3`修改等待时间；没有合成回答音频。
- real模式连接Qwen，打断后可以提问，模型通过正式tour_resume函数规划续播点。回答播完后恢复；未收到合法计划时与正式版一样保持暂停。
- 可以继续重复打断，直到整段讲稿结束；输入stop或Ctrl+C提前结束。
- 两种模式共用正式的M260C、Frontend、LocalVQE v1.4、SeACo、播放器、导览控制器和续播逻辑。此工具不启动ROS动作图、上肢动作和导航，也不加载实时手势对齐模型，不能代表这些额外负载下的性能。
- `--control`与`--data`可显式指定M260C串口；`--gain`设置播放增益。

日志默认保存至 `~/.local/state/guidebot/experiments/tour-wake-point*-*/`，可用`--output`指定不存在的新目录：

| 文件 | 用途 |
| --- | --- |
| experiment.json | 模式、人工标记时间、当时播放位置、采集样本位置、退出原因 |
| events.jsonl | ASR转录、窗口、实际命中、AEC参考覆盖、播放停止与续讲事件 |
| microphone-16k.wav | 连续原始麦克风混音 |
| microphone-aec-16k.wav | 连续AEC旁路输出，包含暂停和问答时段 |
| aec-reference-16k.wav | AEC实际使用的参考音频 |
| wake-input-16k.wav | 唤醒前端输出；ASR实际输入映射另看wake.input事件 |
| speaker-16k.wav | 提交给扬声器的音频参考，非声学回采 |
| audio-index.jsonl | 各阶段样本与时间索引 |
| narration-source-24k.wav / narration-timestamps.json | 本次讲稿和离线字词时间戳快照 |

原诊断命令`python test/diagnostics/audio/collect_wake_during_tour.py --detect-wake`仍保留为不打断、只打印识别结果的基线。

## 导航

三项地图/点位/逐点试走命令见 [navigation/README.md](navigation/README.md)。

## 录音素材准备

`python tools/prepare_assets.py --help`。按当前供应商和音色补全业务录音、字词时间戳及预规划动作。

Qwen真实续讲：context仅返回本点已讲前缀（附point/打断编号）；plan用resume_text提交可唯一定位的原文，从标点分句开头续播且不得晚于打断位置。完整讲稿维护于GuideBot/task/guide/providers/qwen/prompt.md；修改素材后需同步这里的原文，不会运行时自动注入。模拟模式仍自动选择打断前最近标点。
