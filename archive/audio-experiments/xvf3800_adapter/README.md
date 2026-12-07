# XVF3800 实验适配器

在仓库根目录进入 GuideBot 环境。每条命令在终端按 Enter 后开始采集，默认 30 秒。实验目录保存在 recordings 下。

```bash
conda activate GuideBot
python -m xvf3800_adapter locate
python -m xvf3800_adapter beam --angle 90
python -m xvf3800_adapter dynamic
python -m xvf3800_adapter wake
python -m xvf3800_adapter wake --playback /path/to/reference.wav
```

locate 在终端及灯环显示主声源方向。beam 按指定角度做固定超指向波束。dynamic 随定位角度更新同一种波束及灯环。两种波束模式均生成 beam.wav。capture.wav 保存原始六通道 USB 输入，events.tsv 保存方位和热词命中。

采集使用当前实机的 16 kHz、16 位六通道路由。前两路分别是板载处理和 ASR 输出，后四路对应 Mic0–3。wake 取第二路「板载 ASR」输出，复用 M260C 的单路 LocalVQE v1.4 和 FunASR 加载的本地 SeACo-Paraformer 模型检测热词「小创」。LocalVQE 使用延迟 140 ms 的机器人播放音频作软件回声参考，关闭额外降噪和 AGC。识别到「小创」后停播 3 秒，再从文件开头重播。停播期间继续录音，暂停热词检测。

几何采用边长 66 mm 的正方形。默认以 Mic0 和 Mic1 的中点为正前方，按 0° 前、90° 右、180° 后、270° 左报告方位，Mic0–3 对应 45°、315°、225°、135°。此前右前、右后、左后、左前的描述把 Mic0 和 Mic1 的中点放在右侧。若以该描述为准，可用 `--clockwise --mic0-angle 45`。灯环索引可用 `--led-zero` 和 `--led-direction` 校准。

灯环模式使用本机 Git 外的原厂控制脚本和 PyUSB，路径见入口中的 TOOLS。实验退出时恢复之前的灯环颜色和模式。

运行 `python -m xvf3800_adapter web` 启动同款网页。打开终端打印的地址，选择实验，点击「开始实验」直接开始采集。结束后打开「同步回放」，可切换板载处理、ASR、四路原始麦克风及波束音轨。热词实验另保存 LocalVQE 处理前后音轨和播放参考，命中时间写入 events.tsv。网页默认播放项目中的 assets/audio/audio2.mp3，可填写其他 Jetson 本地路径，留空时继续录音和检测热词。播放文件会先解码为与机器人播放端点匹配的 16 kHz 单声道 PCM WAV。

「XVF3800 原厂 AEC」实验以 90% 音量从机器人扬声器循环播放默认素材，同时把同一批 PCM 以双声道送入 XVF3800 的 USB 播放端点供板载 AEC 取参考。若要只听机器人扬声器，将 XVF3800 自身的模拟输出保持空接。同步回放可选板载处理、板载 ASR、Mic0–2 和板内远端参考。实验期间第六路用于采集板内参考，退出时恢复 Mic3。机器人和 XVF3800 使用独立的音频缓冲，实际回声抑制效果需在实机确认。
