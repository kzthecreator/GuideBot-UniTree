# 两段本地音频与手势

在 GuideBot Conda 环境、仓库根目录运行：

```bash
python test/tools/gesture/audio_buttons.py
```

- 设备提示“已就绪”后，第一次 Enter：播放 `assets/audio/audio1.mp3`，读取 `audio1.md`。
- 播放结束后无需重新初始化，再次 Enter：播放 `audio2.mp3`，读取 `audio2.md`。
- Ctrl+C：停止并释放资源。工具不开麦克风，不调用 StepFun/TTS。

首次没有缓存时，Enter 后初始化 GPU 时间戳模型（本机约20秒），先利用已知完整 MP3 和 Markdown 算好全段字级时间戳，再播放音频并实时调用 DeepSeek 选动作。模型加载后的两段本机对齐实测约0.52秒/0.98秒。音频按200ms块播放，不等待动作 API 返回；当前完整轨迹顺延规则不变。这里是本地固定讲稿工具，预对齐仅用于此入口；真实 conversation 和录制 StepFun 到达流实验仍保持流式标点窗。

播放成功结束后，把候选、拒绝记录，以及成功执行的动作和相对播放起点的时序保存到：

```text
~/.local/state/guidebot/audio-buttons/audio1.json
~/.local/state/guidebot/audio-buttons/audio2.json
```

后续运行仅加载缓存，通过 ROS prepared 协议回放相同时序。无任何 API 请求，不需要密钥，不启动 GPU 时间戳模型。缓存内部的合成锚点仅承载已编译动作时序，不是真实文本时间戳；原文、源会话和动作列表另存。缓存保留完整入口、动态核心和保持时间。播放结束依然取消并进入倾听姿态。

被拒绝、失败和播放末尾未完成的动作不会进入缓存执行时间表。没有成功动作时不保存空缓存，工具报告原会话日志并继续等待 Enter 播放下一段；该段下次运行仍需实时规划。两段缓存分别保存，中断不会覆盖已完成的前一段。

音频、文本或动作资产变化会拒绝过期缓存，不会偷偷调用 API。需要重新生成时显式执行：

```bash
python test/tools/gesture/audio_buttons.py --refresh
# 只重做一段
python test/tools/gesture/audio_buttons.py --only audio1 --refresh
```

仅检查文件和缓存，不启动音频、机器人、GPU或API：

```bash
python test/tools/gesture/audio_buttons.py --dry-run
```

`--gesture-backend simulated` 仍实际播放扬声器，仅模拟动作；默认 `unitree` 为真实上肢动作。

## 只生成本地动作缓存，不播放

```bash
python test/tools/gesture/audio_buttons.py --prepare-only
```

此命令只调用GPU时间戳与DeepSeek，绝不初始化ROS、扬声器、麦克风或动作执行器。每段完整文本调用一次当前在线动作Prompt，按虚拟播放时钟编排完整轨迹并保存为同一prepared缓存。候选、锚点、排除理由和API原始解析结果也保存在缓存/prepare-*目录，结果明确标记physical_execution_verified=false。这属于离线生成与虚拟调度，不代表实机已经执行成功。需要重新推理时加--refresh。

已生成的两段缓存可直接使用默认播放命令；不用再次prepare。两段缓存均有效时，程序启动只初始化一次ROS、扬声器和动作服务，接管上肢保持当前姿态，并提前加载两段动作缓存。两段共用同一个会话，第一段播完回到静息姿态并等待下一次Enter，不关闭或重新初始化设备。显示“已就绪。按 Enter 立即播放 audio1/audio2”后，Enter只触发回放，不再初始化设备。初始准备和等待阶段不提交音频、不发送播放时钟、不执行讲稿手势；每段结束均取消旧段剩余动作并回到静息姿态（B_Neutral_Rest），同时保持设备和ROS会话，不重新初始化；Ctrl+C/终端关闭会释放已准备资源。缓存路径不调用模型API或加载GPU时间戳。设备冷启动仍需时间，这些等待已移到Enter之前。
