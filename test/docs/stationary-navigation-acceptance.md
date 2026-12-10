> 2026-12-10 交接更新：worker `done` 后桥锁定静默并写入run回执，即允许待机/保存与上肢接管并行；不再等待所有导航进程退出。上肢接管100步×10ms，约1秒。后台清理有失败上报，下一段开始前收完。理想约2秒到本站任务可开始，待实机测量；point1到达提示音另计。本机原生程序已重编译，其他账户需重新编译各自使用的motion_library_server。

> 2026-12-10 arrived更新：转向退出后，里程计0.3秒站稳短窗与AMCL0.5秒稳定窗同步累计，两者通过后交接；不再进行到达强制扫描匹配和恢复搜索。目标距离、朝向、健康与停桥保护保留；出发复核不变。详见[当前策略](amcl-confirmation-current.md)。现场验收时看 `arrival_confirmation_policy=parallel_stop_and_pose`、`arrival_stability`、`arrival_confirmation_s`；实际停稳→Qwen可收音仍需计入停桥、上肢接管和提示音。此新策略待实机验收。

# 当前：20ms分块与导航常驻待机

2026-12-10更新：M260C软件分块改为320采样点/20ms；本机旧串口日志原生帧8192字节，即8通道512采样点/32ms，软件分块不改变设备输出节奏。原始队列102包约2.04秒，DSP默认409包约8.18秒，没有扩大时间缓冲。持续更新AMCL只在导航启用时运行；站点待机明确停输入/暂停生命周期，不使用2秒降频。

正式main保留导航容器、扫描标定/原点与map/AMCL/Nav2节点；每站速度桥退出后由常驻节点读取新鲜TF/AMCL/raw odom快照，暂停Nav2与定位，停止guard/update/接收辅助进程并让宿主relay取消传感器订阅。到下一段时核对站定watcher，再恢复数据、注入保存位姿、等0.5秒新估计稳定和新costmap，之后才启动既有05导航段。原有几何/避障/上肢与硬件联锁不变。完整会话结束仍退出自己的导航栈。

## 更新后首次运行

旧进程不会自动加载新监督节点，先在机器人终端停止旧栈，再重新启动：

```bash
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh stop
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130
```

按原方式打开监控；另一个终端运行 `python main.py`。仍按用户选择0/1/2/3/y设置初值并在RViz确认。新的Enter提示是“关闭监控、导航转入低CPU待机”，不是关闭整个容器。最终开始授权仍需Enter。

## 现场检查

- 点位语音期间容器仍存在，`logs/navigation_runtime_status.json` mode应为standby；guard/updates/receiver不在children中，host relay不转发音频无关传感器。站定watcher必须保持fresh且未moved/fault。
- 离开本站时出现navigation.restoring和resume_retained_navigation耗时；新位姿0.5秒稳定、新scan/防护/两套costmap后才navigation.restored。不得以旧状态或固定sleep冒充就绪。
- arrived后仍先确认速度桥正常退出，再park_retained_navigation与save_pose_start_watcher，最后恢复语音；检查每阶段耗时，避免把导航转换与上肢归位混为一谈。
- 唤醒、普通问答、导览打断与续讲各测一次。20ms分块不会改变16k采样率；LocalVQE仍按内部256采样/16ms hop处理。真实播放参考和USB抖动仍需现场听测。
- 故意停止传感器/更换导航栈/地图或使站定watcher检测到异常移动，应明确失败，不能继续发目标。不要在真实运动中通过杀进程制造故障；先停整场再做诊断。

下面保留的是前轮完整停栈的历史说明；其中“每站停容器再冷启动”已被上面常驻待机方案替代。

---

> AMCL初始化与到达确认已增加随scan快速更新及0.5秒估计稳定检查，详见[当前策略](amcl-confirmation-current.md)。其余站定/导航生命周期不变。

# 站定语音、按需导航：现场验收

本轮改动尚未做真实行走验收。自动验证只运行了离线测试、模型加载与只读里程计监测，没有采音播放、调用云API、发目标或速度。

## 日常启动

仍先在机器人终端手动启动当前地图，再通过原配套程序打开RViz：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130
```

另一个机器人终端运行：

```bash
conda activate GuideBot
python main.py --check
python main.py --task 1
# 或 python main.py 跑完整任务1→2→3
```

初始化顺序：

1. 输入0/1/2/3，或y保留手动定位；直接Enter仍按task选择默认初始点。
2. 在RViz确认实际位置、朝向和激光与地图吻合。
3. 新提示“Enter确认并关闭全部监控、停导航进入任务”时按Enter。
4. 程序保存实际地图位姿、协方差、地图摘要与原始里程计参考，启动只读站定监测，再关闭全部GuideBot RViz和导航栈。
5. 原来的最后一次Enter仍负责授权任务音频与运动；确认定位本身不会发运动目标。

关闭网页不是退出RViz；程序会关闭服务端RViz及所属浏览器后台。观看者页面断开是预期行为。main持有全机任务锁；任务未结束时，监控准备程序和手动导航start会拒绝重新拉起。需要重新监控或人工定位时，先停止main，再按初始流程打开。

## 任务一验收

- point0等待“小波”时，`docker ps`不应有`guidebot-nav-guard`或GuideBot RViz。
- 说“小波”，欢迎录音应正常播放，预规划上肢动作保持原逻辑。
- 播放结束后，程序自动启动导航，注入最后地图位姿先验，检查新鲜AMCL/TF、原始里程计与Nav2就绪。
- 通过检查后才释放到导航运动；本轮未改速度、避障或到达判定参数。
- 到达point1且完成面向观众转身后，先让05 runner正常结束并确认速度桥退出，再保存实际位姿、启动站定监测、停导航、接管上肢。
- 问答应直接开始，聆听时“小波小波”结束任务一，回复期间不打断。
- 后续阶段应显示“复用整场时间戳模型”；`audio.resources`中`asr_loads`应保持1，降噪session数保持2（开启聆听降噪时）。
- 先观察正常问答与DSP队列是否稳定，再验证完整任务二、三。

## 任务二、三验收

任务二仍在point1/point2播放同一批正式素材，录音播放时“小波”或Enter打断，回答后按函数选择标点续讲。

point1→point2行走前会停止麦克风采集、等待ASR与时间戳推理退出活动状态，保留模型权重。到达并停止导航后重新开启采音流，清空旧帧、重置降噪/AGC/AEC音频状态；SDK客户端与模型不重新加载。重新开始讲稿时恢复播放期唤醒。

任务三播放电梯出发录音后，逐段导航到point3。`--task N`仍在该任务结束时退出；完整模式仍自动推进。`--no-motion`仍只关闭实时手势LLM，不关闭导航或预录动作。

## 失败时应当怎样

站定监测只订阅原始`/dog_odom`，最新帧深度1，10Hz采样；不转发cloud、不运行Nav2，也不关闭机器人原生雷达/SLAM。

以下情况不得沿用旧先验发起运动：

- 站定期间原始里程计位移超过8厘米，或偏航超过8度（检查模块`GuideBot/navigation/stationary.py`）。
- 原始里程计失联或时钟、坐标系异常；失联会锁存故障，不能靠新消息到达自动抹除。
- 地图内容与保存时不同。
- 新导航栈未就绪，AMCL/TF不新鲜、代价地图未就绪。
- 导航速度桥未正常退出。

程序会终止本次任务并记录原因。请停止main，重新打开导航和RViz确认定位；不要删除锁文件或绕过检查。原始里程计没有失联、但机器人被搬动且里程计本身完全未反映时，自动监测无法保证检出，仍须现场核对。

## 日志

正式会话：`~/.local/state/guidebot/ros2/foxy-*/session/`。

- `task-events.jsonl`：navigation.restoring/restored/stationary、audio.resources、时间戳阶段资源。
- `leg-1/navigation.log`等：每段独立05 runner与速度桥正常停止结果。
- `timestamp-runtime/alignment-worker.log`：整场共享对齐worker。
- 各语音阶段的`events.jsonl`：每2秒capture.dsp_health，包含队列深度、等待时间、处理耗时与mix/record_raw/frontend/enqueue阶段耗时。
- 检查点：`~/.local/state/guidebot/navigation/tools/competition-*/pose-checkpoint.json`。
- 同目录`stationary-status.json`、`stationary-watch.log`与`stack.log`：站定监测和导航恢复。

模型权重常驻，但语音阶段仍创建轻量队列和流状态。麦克风串口在阶段/行走切换时关闭、重新打开并清空缓冲，避免把旅行期间音频送到下一问答。扬声器SDK客户端整场复用，但每段播放队列独立，避免旧播放污染新任务。

## 资源实测与限制

离线实测使用当前模型，不采音、不播放、不连接云端。

| 资源 | 样本 | 空闲CPU（单核100%） | 进程PSS |
| --- | --- | --- | --- |
| ASR＋两套DPDFNet＋AGC＋AEC | 30秒 | 约0.0002%，接近计时分辨率下限 | 约3869MiB |
| 时间戳worker | 30秒 | 约0.47% | 约3071MiB |
| 只读站定监测 | 10秒 | 约5% | 未在此轮测量 |

ASR资源首次加载本次16.52秒，复用约1.94毫秒；时间戳首次12.97秒，复用约0.05毫秒。这些是接口与模型测试，不是完整阶段耗时保证。两个大模型组分别测量，PSS不能简单当作并行峰值相加。Jetson统一内存、其他用户任务和换页仍会影响现场结果。

本轮发现默认声学计算线程在首次短空闲采样中有很高CPU占用，因此明确将ASR ncpu设1，并为语音宿主设置OpenBLAS/OMP单线程、PASSIVE与GOMP_SPINCOUNT=0；ONNX继续单线程不自旋。宿主传感器桥和只读监测也有OpenBLAS限制。未修改模型权重、关键词、业务prompt、导航速度与避障参数。

不能凭这次离线验证宣称DSP积压已完全解决。请用同一组现场问题比较队列增长、上传延迟、实际回应和行走恢复耗时。

## 2026-12-10补充：提前准备、并行交接与真实收音就绪

以上“每站新启动watcher、退出guard/update/receiver、上肢串行接管”的描述已被新实现覆盖。辅助进程保留PID并冻结待机，watcher常驻且切换checkpoint epoch，两lifecycle manager并行暂停；速度桥退出后，导航待机与上肢接管并行。

task1/3固定录音开始即后台准备下一导航段；point1在“接下来，我们来看园区入驻企业的情况。”时间戳进入不可语音打断结尾，停止采音/ASR后准备。point2仍能唤醒。05启动与导航恢复并行，commit前只读发现/FSM查询，不能发零速或非零运动请求；播报/动作结束与上肢释放后才commit，最新几何和路径必须重新通过。

task1到point1的2.8秒提示语与Qwen连接/音频初始化并行；`voice.input_ready`以本轮首包PCM上传完成为准，不能用提示开始计时。现场须验证：提示没有被云端当成用户输入、第一句话能上传/识别/回答、最终point2仍可打断且续讲AEC重置正常。

实测、局限及详细串行依赖见[本轮报告](../experiments/reports/flow-overlap-20261210.md)。目前没有完整实机总时延；不要把约1.16秒导航待机交接冒充“站定到Qwen可收音”。取数命令：

```bash
python tools/navigation/report_transitions.py --logs /home/fk/.local/state/guidebot/ros2/foxy-本次日志
```
