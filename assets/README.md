# 静态资源

- motions/：审定动作、轨迹、位姿、元数据与序列。
- audio/consultant_point0_welcome/：任务一独立欢迎录音，当前待配置。
- audio/guide_point1_sandbox/：任务二point1，旧开场与旧point1合成一段，208.294秒、49个动作。
- audio/guide_point2_company_wall/：任务二point2，208.547秒、51个动作。
- audio/elevator_point3_departure/：任务三离开录音，对应电梯目的地点point3；先播报，再前往point3。
- audio/tour/：旧分段导览生成缓存，仅兼容诊断入口读取，不属于新任务素材源，也不进入Git。
- maps/：地图资源；current/是工具生成的当前地图，archive/归档历史地图；lab_20261130保留原实验地图。
- navigation/：当前地图绑定及四个点位，tools/navigation录制后正式任务自动读取。
- images/：业务图像；测试工具页面归test/tools。

每个正式录音目录保存文本、audio.wav、时间戳、动作和asset.json。已准备的业务录音进入Git；运行时麦克风录音、模型和密钥在Git外。原point0和合并前point1归档在archive/legacy/audio，保留原始PCM与原时间戳，便于复现旧实验。
