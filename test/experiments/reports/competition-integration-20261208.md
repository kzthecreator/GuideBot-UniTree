# 2026-12-08 三任务整合：离线验证与限制

工作分支：codex/competition-integration-20261208。整合前文档快照268673f；共享密钥与实时规划开关独立提交da323e3。未推送、未调用三家云端API、未启动ROS/实机/音频设备。没有更换依赖或模型版本。

- GuideBot Python3.8：`python -m unittest discover -s test/unit -t . -q`，668项全部通过，日志 `/tmp/guidebot-competition-release-unit.log`。之后动作依赖签名抽成共用函数，任务相关16项定向回归再次通过，日志 `/tmp/guidebot-final-task-tests.log`。
- 三家FunctionResumeMixin真实适配器构造测试使用Mock唤醒模型，不加载设备；验证context/plan、过期ID、非法参数、回复时关闭AEC/唤醒、录音时Enter可打断。
- 新增任务测试覆盖1→2→3顺序、单任务不进入下一任务、不先去起点、失败停止、任务二预检不创建ROS运行时或WebSocket、跨阶段保持动作host端点。
- 任务一并行唤醒使用降噪后AGC前音频，上传仍为配置的DSP结果；测试验证两路样本不同且顺序对应。聆听旧窗口检测晚到时等待回复排空；重新收听保留此前完整ASR任务。
- `--no-motion`测试验证不清空unitree后端、不调用实时动作planner、预录动作仍可装载。
- `/opt/api_keys`实际文件由root持有，目录755、密钥644；源路径为符号链接；默认解析到共享文件且Qwen/StepFun凭据存在。只输出路径/权限/是否存在，不输出值。安装脚本测试含冲突拒绝和重复运行。
- 用户版web_research（现GuideBot/conversation/providers/stepfun/search.py）与整合前文件逐字节相同，没有改搜索内容或重跑联网实验。
- point1原WAV哈希仍为1370e70d81fa0f592fc3c349e086816d4bc0959a3b855828d520a220dec5c5eb；point1/point2原音频保留。缓存动作43/51个在原始时间轴验证通过；旧point0的6个动作保留在legacy_opening。
- `tools/prepare_assets.py --check --asset guide_point1_sandbox --asset guide_point2_company_wall`通过。已有两套素材执行正常增量准备，不触发TTS、对齐或动作API。
- 对旧point0短录音，实际调用本地FunASR GPU重新对齐，64个字/文本单位起点全部有限，未改已有时间戳。临时结果 `/tmp/guidebot-fresh-alignment.json`，日志 `/tmp/guidebot-fresh-alignment.log`。长音频的新对齐仍需单独验收；无效值会拒绝发布。
- 导航05源固定9d951371c75b9fdc3b7d187450c912ce5b8c9bfb，保留租约、run/seq、限速、定位和卡顿恢复实现；适配层移除讲稿数量绑定，按任务生成路线。SOURCE.json保存原哈希、未引入的历史入口哈希和本地help路径修订。12份不在05依赖闭包内的历史tourtest入口未引入，历史保留在源分支提交中；原02未修改。
- `git diff --check`与Python3.8编译检查通过。没有用Fake/Mock通过冒充真机验收。

尚不能称完成现场验收：任务一/三新讲稿仍为“请配置”；比赛地图/点位和新电梯坐标待填写；导航容器需使用当前checkout的挂载。三家真实工具/同音色TTS尚未调用验收；豆包此前403的资源权限不能由离线测试证明恢复。当前依赖/模型/ROS构建仍是运行前提，共享密钥不等于任意新账户无需安装环境。

验收说明：[三任务整合验收](../../../test/docs/competition-acceptance-20261208.md)。
