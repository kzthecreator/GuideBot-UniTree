# 日常操作工具

一次性安装、迁移、修复工具放在 `test/tools`；这里保留经常运行的入口。

## Task 2 单点语音测试

在 GuideBot 环境运行 `python 'tools/task2:guide/test_conversation.py'`。选择 1（沙盘）或 2（企业墙），再按 Enter 开始。也可以用 `--point 1` 或 `--point 2` 直接指定点位。

播报中说“小波小波”，提问并等 Qwen 回答、导览恢复后即可再次打断。测试只使用语音设备。输入 `stop` 或按 Ctrl+C 可提前结束。日志和录音路径在结束时打印。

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
- 连续说“小波小波”触发真实本地唤醒识别并停止讲稿。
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
| microphone-aec-16k.wav | 导览播放期间的 AEC 输出 |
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

## 正式导览动作编辑器

在浏览器打开 [导览动作编辑器](http://100.101.36.77:8785/)，选择沙盘或企业墙，再选句子和到位词。页面可替换、添加或删除动作，调节各姿态的到位词、过渡和保持时长，并检查相邻动作冲突。底部播放器支持按句试听和拖动时间线。保存写入本机草稿，正式 Task 2 使用仓库中的已审阅动作。点击「准备所选句演示」后，页面提供已做原生轨迹检查的试听音频和现场终端命令。运行命令后按 Enter 开始真机试播。

在 GuideBot 环境和仓库根目录重启编辑器：

```bash
GUIDEBOT_MOTION_BUILD_DIR="$HOME/.local/share/guidebot/deps/motion/build-tour-scene-editor" \
  python 'tools/task2:guide/editor/server.py' --host "$(tailscale ip -4)" --port 8785
```

草稿、历史和试播输出位于 `~/.local/state/guidebot/tour-scene-editor/`。本机编辑器原生二进制位于上述独立构建目录。迁移到其他机器时，从 `GuideBot/robot/motion/native` 构建 `motion_library_server` 并将环境变量指向对应构建目录。

旧分段导览包可从已纳入仓库的音频恢复。以下命令在 GuideBot 环境和仓库根目录运行，生成本地缓存：

```bash
python -c 'from GuideBot.task.guide.registration import prepare; print(prepare())'
```

## Enter 打断续讲真机对照

用同一点位分别运行两组。首次 Enter 启动，播放中每次 Enter 停止原播报和动作，等待停止并暂停 1 秒后自动续讲。输入 `stop` 或 Ctrl+C 结束。

```bash
python 'tools/task2:guide/test_resume_ab.py' --point 2 --mode current
python 'tools/task2:guide/test_resume_ab.py' --point 2 --mode approved
```

- `current` 取打断前最近标点后的估算字起点，复用当前正式链路无提问时的回退选择。
- `approved` 使用 `GuideBot-live-A` 的已验收句首切点，通过 PCM 哈希核对后映射到当前场景录音。
- 两组直接使用 G1 扬声器、上肢动作服务、当前场景录音与动作。实验只比较打断和续讲，范围为本地播放与上肢动作。
- `--point 1` 可试沙盘。加 `--check` 可离线检查所有切点和剩余动作。实验日志在终端列出的 `tour-resume-*` 目录，记录打断位置、切点、起播和动作事件。

已试听确认的混合续讲使用 `--mode hybrid`。它在 `approved` 的句首和分号切点基础上加入沙盘 1、6 号及企业墙 14 号冒号切点。播放越过对应静音区间后，该切点可用于下一次 Enter 打断续讲。
