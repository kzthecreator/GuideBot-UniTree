# 比赛时间戳模型整场复用验证（2026-12-09）

本轮仅改时间戳worker生命周期，未改导航启停、ASR/DPDFNet生命周期、音频队列容量或任务prompt。

`CompetitionSession`持有一个`ResidentTimestamps`。第一段语音实际需要时间戳时才加载；后续阶段借用同一个worker。阶段结束撤销该阶段任务、切断回调，保留模型；整场结束关闭worker。回复ID带独立阶段前缀，避免迟到结果跨阶段。配置中途改变、worker失效均明确报错，不静默换模型或重载。

没有回复输入时，现有worker等待队列，不执行对齐推理。预录讲稿仍使用已有离线时间戳。阶段边界可能已有一次推理正在执行，它完成后结果被过滤；取消不能强制中断正在执行的CUDA算子。

真实验证使用当前`GuideBot.actions.timing`策略和本机CUDA模型，未调用云API、未采音或播放、未发动作/导航：

| 指标 | 本次结果 |
| --- | --- |
| 首次启动 | 21.405秒 |
| backend创建（含Torch/FunASR导入与模型加载） | 19.139秒 |
| CUDA预热 | 2.081秒 |
| 第二阶段借用 | 约0.031毫秒，仅借用接口，不是整个语音阶段初始化 |
| 空闲采样 | 4秒 |
| 空闲CPU | 约单核0.5% |
| worker RSS | 3597.30 MiB |
| worker PSS | 3101.15 MiB，约3.03 GiB |
| worker Swap | 0 MiB |
| 整场关闭后 | 子进程已退出 |

短时间单次采样不代表整场资源峰值。PSS包含模型、Torch/CUDA运行时，不是纯权重大小，也不是Jetson统一内存的完整系统账单。CPU占用按一个核心为100%；这不是整机0.5%。常驻保留约3GiB内存，需现场观察内存压力/换页，不能仅凭低空闲CPU保证整体不会受影响。

证据在本机状态目录`~/.local/state/guidebot/diagnostics/timestamp-resident/result.json`和`alignment-worker.log`，不进入Git；检查脚本位于`/tmp/guidebot-test-resident-timestamps.py`。

现场验收：运行原`python main.py`。第一语音阶段显示加载与预热；point1问答以及任务二语音阶段显示“复用整场时间戳模型，未重新加载或预热”。`task-events.jsonl`新增`timestamps.stage_started`、`timestamps.stage_detached`，记录同一PID、PSS/RSS/Swap与累计CPU时间。共享worker日志位于会话`timestamp-runtime/alignment-worker.log`，各阶段仍有自己的`alignment.jsonl`。

其余语音资源仍按原阶段初始化，因此本轮只消除时间戳模型的重复启动，不能保证DSP积压已经消除。
