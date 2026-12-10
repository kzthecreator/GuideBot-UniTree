# 导航常驻待机资源实验

这是一组离线音频、固定传感器回放的取证脚本，不是比赛入口。完整结论见 `test/experiments/reports/navigation-standby-resource-20261210.md`。

所有实时音频指标来自正式 `Frontend` 和 `CaptureWorker`：默认20ms软件输入块、按本次设备32ms原生帧成批到达，DPDFNet→AGC；可选连续LocalVQE和真实SeACo两秒窗/每秒一次ASR。输出仅保存在状态目录，不连接麦克风、扬声器或云API。`--tour` 开启连续AEC但仍运行listen模式，所以AEC+DPDFNet+每秒ASR组合是保守压力组，不能当作正式导览播放状态的直接复现。

导航只在一次性容器 `guidebot-resource-study`、ROS域93、loopback内运行。只发布录得的传感器、隔离域initialpose与Nav2内部话题，不创建Unitree SDK、硬件速度桥或导航目标。不得把 `nav_worker.py` 改成正式域42/机器人域0运行。

## 文件

- `capture_fixture.py`：系统Foxy Python只读订阅3秒cloud/odom，保存CDR字节到Git外。
- `nav_worker.py`：Humble实验容器内，启动真实扫描转换、map/AMCL、Nav2与更新维护器；文件协议控制生命周期。
- `input_worker.py`：复用真实Inputs类，空闲时阻塞等待0.5秒，消息到达可提前唤醒；保留地面标定/原点。
- `audio_probe.py`：GuideBot环境离线按可选16/20ms分块回放，记录处理耗时、队列、端到端DSP完成延迟。
- `run_audio_matrix.py`：采样仅实验容器的进程树CPU、线程、RSS与CPU频率；不修改生产进程。
- `matrix.py` / `asr_matrix.py`：比较全开、Nav2暂停、全暂停、cleanup、真实ASR及CPU分核。
- `optimized_standby.py`：Nav2暂停、输入门控、停止维护器和速度防护，保留定位active。
- `deep_standby.py`：进一步暂停定位生命周期，保留对象与地图内存，测更低CPU待机。
- `cold_cycle.py` / `measure_queries.py`：隔离容器冷启停、串行CLI检查成本。
- `final_checks.py`：干净重复ASR组、冷启动与CLI检查；它会启停实验容器。
- `pin_nav.py`：只修改实验容器线程的CPU亲和性；已证实不能替代停止计算。
- `nav_command.py`：写入实验控制文件并保存转换耗时。
- `summarize.py`：汇总CPU和音频指标；CPU100%=单核，排除录制回放器后给出导航进程树数值。

原始数据：`~/.local/state/guidebot/diagnostics/navigation-resource-20261210/`，含 `sensors.pkl`、每包时间线、进程CPU采样、转换记录与日志；不进入Git。`excluded.json`标注试运行与受并发回归测试干扰的样本，主结论不用这些样本。

## 单独重复音频测量

在已授权的录音上运行，不会使用音频硬件：

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /home/fk/.conda/envs/GuideBot/bin/python \
  test/diagnostics/navigation/resource_study/audio_probe.py \
  --audio /path/to/microphone-16k.wav --output /path/outside/git/result.json \
  --seconds 30 --asr
```

无`--tour`为DPDFNet+AGC；加`--tour`增加连续AEC压力。可用--packet-ms 16/20、--transport-ms 32选择软件块与原生节奏；--transport-ms 0才是早期均匀节奏。实测启动模型需要十几秒，不计入流式处理区间。没有加载时间戳模型或启动动作SDK，不能据此宣称完整main已经验收。

启动完整导航矩阵需要先按报告中的容器环境创建独立实验容器。容器脚本要求挂载 `/work/scripts/config/maps`、`/experiment` 与 `/study`，并设置ROS域93及loopback Cyclone配置。正式导航栈的默认启动脚本不用于这个实验。

2026-12-10后续已将常驻控制器接入正式main；当前方案与时延见 `test/experiments/reports/packet20-retained-navigation-20261210.md`。早期资源实验报告中的“未接入main”属于当时状态。
