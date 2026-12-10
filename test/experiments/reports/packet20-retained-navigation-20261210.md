# 20ms软件分块与常驻导航：实现及最终时延（2026-12-10）

## 最终方案

已接入正式main：导航不再每站销毁。初始化确认后关闭监控，保留地图、AMCL、Nav2、扫描标定与里程计原点；站点任务期间暂停生命周期、取消宿主传感器订阅、停止guard/update/receiver辅助进程。恢复时启动辅助进程和输入、恢复定位、重新发布退出前保存的实际位姿、等待至少0.5秒新估计稳定、新scan/防护及新global/local costmap，再交给原05导航执行段。几何检查、路径规划、停车/转向、上肢和真实速度桥的既有联锁保留。

新增常驻Humble节点 `scripts/navigation_standby.py` 管理子进程、复用lifecycle客户端、缓存TF/AMCL/raw odom快照。宿主 `GuideBot/navigation/runtime_client.py` 使用带实例token、唯一请求seq、有效期、跨进程flock的原子文件RPC，不为每次转换启动ros2 CLI或读定位子进程。令牌/地图/挂载或站定位移异常时拒绝继续。会话最终结束仍停止自己拥有的导航容器。

## 退出与启动时延：实际测量边界

使用最终宿主StationaryStack及真实站定watcher，隔离ROS域93、固定录制传感器回放，无导航目标/底盘速度桥。三轮连续转换：

| 轮次 | 转入待机 suspend | 恢复 resume |
|---|---:|---:|
| 1 | 3.611s | 3.854s |
| 2 | 3.666s | 3.981s |
| 3 | 3.611s | 3.543s |
| 范围 | **3.61～3.67s** | **3.54～3.98s** |

- suspend从调用开始到快照保存、Nav2/定位暂停、辅助进程退出、原始里程计watcher就绪。内部park RPC约2.49～2.54s，保存快照+启动watcher约1.12s。
- resume从调用开始到地图摘要/实例检查、原始位移监测通过、恢复新数据、注入保存位姿、至少0.5秒新估计稳定、新两套costmap就绪、停止watcher。RPC阶段约3.13～3.57s，其余宿主验证与watcher交接约0.41s。
- 整场结束，真正销毁导航及停止watcher，本次 **5.410s**，不是每站都承担这项成本。

上述不是“欢迎录音结束→开始走”或“arrived→下一段播报”的现场总时间。真实上肢归位/接管、速度桥正常退出、05 runner初始化/几何/路径确认和语音恢复不包含在这张表里；未自动运行任何机器人动作来测量。之前14秒的arrived后延迟包含更多环节，不可直接拿14秒与3.6秒相减宣称全流程收益。历史20～22秒恢复仅作不同场景的口径参考，真实场地仍需复测。

## M260C分块

本次历史串口日志kind6音频payload=8192字节，8通道PCM16，即每通道512采样点/32ms；原16ms来自软件CAPTURE_FRAMES=256重分块。现在改为320采样点/20ms，不更改硬件采样率、底层串口输出或Qwen音频格式。LocalVQE仍按内部256采样/16ms hop处理；DPDFNet/AGC继续按20ms聆听帧处理。

采集队列改为102包≈2.04秒（旧128×16ms=2.048秒）；DSP默认409包≈8.18秒（旧512×16ms=8.192秒）。没有扩大时间缓冲。序号缺口换算使用当前CAPTURE_FRAMES，短缺口上限仍为64ms，按采样数补静音；ASR两秒窗/一秒重叠不变。统计新增capture_packet_samples/ms与队列预算，避免复盘时猜包长。

## 16/20ms实际节奏对照

使用同一段foxy-kzztee2h录音，正式Frontend+CaptureWorker，按观测的32ms原生帧模拟成批到达。普通组32秒、压力组40秒；真实ASR每秒处理两秒窗口。没有USB附加抖动、写录音盘、时间戳模型或动作SDK，不能替代完整现场验收。

表中使用同一首样本时间基准：原生32ms成帧模型中，20ms帧对应首样本产生到本地输出完成的推算值。不包含未知USB延迟、模型滤波群时延和云端响应，不是此前“16ms处理调用结束”的15ms P99。

| 场景 | 16ms软件分块，P99 | 20ms软件分块，P99 |
|---|---:|---:|
| 普通DPDFNet+AGC+ASR | 62.72ms | 62.50ms |
| 额外连续AEC的保守压力组 | 75.06ms | 110.60ms |

普通组输出PCM SHA256两种分块均为 `95b6f8f68852602ac2066ee11240df496a5a7ec123913b7ca7da073560d595eb`；压力组均为 `fc0010d4767133123511f24697238ac48c27920098fe506e7f2f87c20cd5916f`。样本数量、顺序与处理结果一致。

普通组均无持续积压，队列峰值2包。压力组20ms峰值4包、16ms峰值3包，20ms尾延迟更高，不能宣称20ms降低每秒模型计算量或所有场景都更快。两次短样本、未锁频，不作严格因果排序。20ms的明确收益是统一软件处理/上传分帧；真实AEC非零播放参考及唤醒效果仍需现场复验。

最终待机10秒CPU采样：导航进程树约3.70%单核（包含新增协调节点），站定watcher约2.50%单核，合计约6.19%单核。不含真实宿主relay的门控轮询、音频模型与其他机器人服务；不再沿用前轮排除协调器后的0.94%作为产品总数。

## 验证与启用

全量800项单元测试通过（/tmp/guidebot-packet20-retained-complete-unit.log）；随后只读plan观察兼容补回后17项关键回归、编译、main --check、shell语法与git diff --check通过。覆盖32ms原始数据无损重分块、队列时间不扩大、20ms缺口、token/过期/旧回复、数据流取消订阅与恢复、初始取消/失败清理、正确PoseWithCovariance层级，以及真实隔离节点三轮生命周期。

源码保留旧RViz /plan→selected_goal.json观察能力，合并到常驻节点，不再额外启动观察进程。

旧运行节点不会自动更新；如旧栈仍存在先stop，再用默认run_guard脚本start lab_20261130。之后按原流程打开监控、python main.py、选择初始位置、Enter确认与Enter开始。单点任务待机时容器仍在是正常行为。详细验收见test/docs/stationary-navigation-acceptance.md。

原始证据：`~/.local/state/guidebot/diagnostics/packet20-retained-20261210/`（host-lifecycle-cycles.json、host-cycles.log、full-close.json、packet-comparison.json、逐包输出、final-idle-cpu.json）。未推送云端。实验容器、fixture进程和站定watcher均已清理。
