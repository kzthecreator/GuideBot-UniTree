# 模块、导航来源与讲稿入口（2026-12-08 更新）

## 1. perception 目前是什么

GuideBot/perception目前只有preview.py和包入口。cloud_preview读取PointCloud2里的float32 XYZ，滤掉非有限值，抽样到最多4000点，保持原雷达坐标系，输出小端XYZ二进制。write_preview原子写入preview.bin。

runtime/ros2/adapters/sensors.py在收到cloud时生成它；test/tools/navigation/web_preview.py供网页读取预览。它承担点云可视化辅助。当前导航的避障、定位和人群朝向判断在navigation/Nav2及05配套模块中。

## 2. 两处tools和根目录的两个脚本

- tools/：正式维护命令。prepare_assets.py按当前语音供应商配置增量准备文本、录音、时间戳、预规划动作；--check只检查。test/tools/deployment/install_shared_credentials.py是一次性管理员鉴权迁移工具，将实际密钥放/opt/api_keys；迁移已经完成，日常运行不必再执行。
- test/tools/：研发、测试、采点、诊断与复盘入口，如安装环境、构建ROS、导航预览、手势回放、旧导览实验。不会因运行main.py自动执行其中所有工具。

因此两个tools目录是按用途区分；根tools当前恰好也有两个脚本。

## 3. 开场已合入正式point1

现在正式point1目录为assets/audio/guide_point1_sandbox，内容是原legacy_opening紧接旧point1：

| 内容 | 时长/数量 |
|---|---|
| 原开场 | 348382帧，14.515916667秒，6个动作 |
| 原point1 | 4650667帧，193.777791667秒，43个动作 |
| 新point1 | 4999049帧，208.293708333秒，49个动作，905个文本单位起点 |

两段均为单声道PCM16/24kHz。PCM直接连接，没有重采样、增益、降噪、裁剪或TTS。文本插入一个换行；第二段字级起点增加开场的精确时长，文本偏移增加开场文字长度加换行，动作引用增加开场文本单位数。第二段第一个动作的入口过渡根据开场末姿态重新计算为0.944秒；全部49动作通过时间约束验证。

asset.json、timestamps.json、actions.json同步更新；续讲函数看到的是包含开场的完整point1上下文。任务一欢迎词仍是独立的待配置素材。

原件完整保留：

- archive/legacy/audio/point0-before-merge-20261208/
- archive/legacy/audio/point1-before-merge-20261208/

修正了上轮迁移遗漏的Git忽略例外：正式场景audio.wav及这两份归档业务源音频进入Git；现场麦克风录音仍在Git外。

## 4. 起点约定

完整流程与--task模式一致：

- 任务一：机器人已摆在point0；等待唤醒→独立欢迎录音→导航point1→问答→聆听时唤醒切任务二。
- 任务二：开始时已在point1；直接播放合并后的point1→导航point2→播放point2。完整流程由任务一导航到point1，独立--task 2则由操作者摆放。
- 任务三：开始时已在point2；出发提示→导航独立电梯点。

全流程的导航目的地只剩point1→point2→elevator。point0不再导航、不要求目的地坐标。lab05.example.json中的reference_start_point0仅保留旧实验起点参考。

## 5. 当时的导航分支与实际接入

来源是origin/snapshot/lxy-integrated05-20261208，固定提交9d951371c75b9fdc3b7d187450c912ce5b8c9bfb。来源和哈希记录在runtime/navigation/SOURCE.json。

原分支的整合方式：三站p1/p2/p3与三段讲稿point0/1/2一一绑定；先去第一站，到站处理朝向/定位确认后发布arrived，讲解完成由语音端发送next再去下一站，最后一站也等next才能收尾。上肢行走前释放、到站后接管。原IntegratedNavigator要求点数、讲稿数、绑定顺序完全一致，首次必须走第一个路点，之后只能下一站。

05导航的主要行为：

- 主机系统Python/ROS运行传感器和速度桥，Nav2/AMCL工作在导航容器中；使用已建地图定位、路径规划、代价地图避障和到点处理。
- 到站时优先使用可靠的人群朝向估计，无法采用时回退到该点的audience_yaw，并处理转向后的站位/定位确认。
- 出发几何质量检查：连续3张不同扫描，score≤1.5、inliers≥0.85、unknown≤0.08、有效点≥120且footprint_clear；不满足时走其重定位/恢复路径。
- 水平行走速度0.4m/s上限，带会话SpeedLimit与速度向量裁剪。桥接参数max-forward=0.8保留原分支设置，但05上层实际仍限制0.4；零输入不会凭空增加前进速度。
- 无障碍告警但停滞超过2秒时，可尝试刷新代价地图；最多2次，刷新间隔超过10秒。另保留较长停滞的几何恢复、重定位、重发和超时处理。
- 使用run/seq、文件互斥锁和5秒租约，拒绝旧会话状态，失效进入停止路径。

本次实际接入：

| 层 | 当前位置与修改 |
|---|---|
| 原05导航执行及依赖 | runtime/navigation/g1_nav2，保留导航算法和配套桥接/配置；12份无依赖的旧tourtest入口不引入 |
| 原语音到导航桥接 | GuideBot/navigation/nav2_05.py，从原IntegratedNavigator改造，解除讲稿数量绑定 |
| 任务导航接口 | GuideBot/navigation/navigator.py，按本次完整/独立任务生成目的地路线，等待匹配任务ID的arrived才返回 |
| 上肢交接 | Navigator调用MotionRuntime.release/acquire，行走前释放、到点后接管 |
| 原图与采点 | assets/maps/lab_20261130，只作原实验现场参考 |
| 我们的语音 | 保留M260C、DPDFNet/AGC、LocalVQE/SeACo与三家云端；没有换回分支的旧语音链路 |

当前仍是按预生成路线顺序前进，navigate(point_id)不是可随时跳任意点的接口。导航容器仍由操作者显式启动；competition.json现场地图和目的地仍待配置。只做了离线软件验证，没有在本轮实机行走验收，也没有把实验地图冒充比赛地图。

## 6. assets/audio/tour 与当前到底读哪份音频

| 入口 | 实际素材 |
|---|---|
| python main.py / python main.py --task 2 | guide_point1_sandbox/audio.wav（已合入开场）及guide_point2_company_wall/audio.wav |
| python main.py --service tour | assets/audio/tour/bundles/<bundle_id>/audio中的旧11段音频，沿用旧三点配置 |
| --service tour --tour-resume-planner | 旧实验口径：归档原point0、原point1以及当前未改变的point2完整源音频 |

assets/audio/tour里的bundles是旧发布包，cache是旧准备缓存，prepare.lock是准备过程的文件锁。新任务二显式构造audio_paths，直接指向两个正式场景的audio.wav，不经过该目录。本次不删除旧缓存，以保留兼容诊断的复现能力。测试新逻辑应使用--task 2。

[当前完整验收说明](competition-acceptance-20261208.md)。
