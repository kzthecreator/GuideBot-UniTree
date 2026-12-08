> 当前：实时与实时回中性固定0.7秒，离线按前后姿态差异计算0.5～1秒；速度基准与规则见GuideBot/robot/config/motion_timing.json。过渡参数贯穿缓存、ROS和原生执行，不改变到位关键词。

# 当前动作链路（2026-11-27）

整合分支：`codex/merge-streaming-gesture-narration`。下方2026-11-25及以前内容为历史记录，旧动作ID和固定期限协议不作为新链路规范。

- 正式在线Prompt：`GuideBot/actions/prompts/prompt.md`；离线全文Prompt：`GuideBot/actions/prompts/preplan_prompt.md`。完整输出协议与示例均可见，后台仅拼接动作库。
- 在线输入仅原文；输出 `action/keyframes(frame, quote{text, occurrence})/hold_s`，本地精确引用绑定单元，再绑定时间戳。
- DeepSeek SSE完整动作对象一到就校验入队。每批最多3条，整轮不再限制3条；等待队列最多24条。
- GPU标点窗从上一个已确认标点前末字end开始，在线每0.5秒检查，不用12秒滑窗；结束只补当前标点窗，不全段重算。
- 音频不等待模型、对齐或动作；缺少自然提前量时可能整轮无动作。
- 每条动作实时固定0.7秒入口，离线按前后姿态取0.5～1秒入口，核心不低于批准下限，可按关键帧间隔延长；同轮已提交动作不抢占，在线冲突候选先尝试完整顺延。倾听使用 `B_Neutral_Rest`。
- 用户确认打断、播放结束或会话结束会取消队列；云端生成完成不等于播放结束。
- ROS Action显式传递 timing_mode/core_s/hold_s，原生启动前再次检查期限与轨迹。关节偏差阈值仍为0.3rad。

当前导览离线准备使用`python tools/prepare_assets.py`（请先查看--help）。旧test/tools/tour/prepare.py已归档。历史说明：这一步显式调用TTS/DeepSeek并使用本地GPU，不播放音频。按现有可恢复片段生成 `gestures.json`，启动时验证音频、Prompt及动作资产签名；缺失或过期就提示并仅播放讲解语音。插话回复继续走在线链路。原分支整点连续演练保留为实验工具，不冒充生产导览的逐片段实现。

模拟验收：`python main.py --service conversation --gestures`；真机：`python main.py --service conversation --gesture-backend unitree`。导览将service改为tour，仍需用户Enter启动。

离线ROS验收：`python test/integration/ros2/keyframe_acceptance.py`，不用硬件/音频/API。
来源结构化输入对照：`test/experiments/gesture_from_audio/reference_planner.py`与 `GuideBot/actions/prompts/reference_*_prompt.md`，生产不使用。

---

> 当前正式语义规划读取 GuideBot/actions/prompts/prompt.md；本页锚点规划实验已归档到 test/archive/anchor_planner，模板为该目录的 prompt.md。当前结构以 test/docs/repository-layout.md 为准。

# 动作规划与执行

## 当前规则（2026-11-25）

唯一正式入口为仓库根目录 `main.py`，安装见 `test/docs/setup.md`。
`--gestures` 或 `--gesture-backend simulated` 使用模拟动作；`--gesture-backend unitree` 使用真机上肢。
两种动作模式均使用真实 StepFun 语音和 DeepSeek 规划；离线验收工具使用显式固定规划器。

- 10 个录制动作全部可供 LLM 选择，包括 neutral。
- 动作声明在 `assets/motions/actions.json`；旧 `test/archive/anchor_planner/conversation-few-shots.json` 保留给历史锚点测试，不注入固定期限规划请求。
- 上下文作为语义建议，不作为动作选择的前置门禁；来源、版本和 TTL 校验仍保留。
- Gesture 节点内部调用 `GestureService → Planner / Scheduler`，规划不再使用 ROS Action。
- 运动由独立 Motion 节点通过 `ExecuteGesture` 调用 Runtime 原生资源。

## 倾听与说话

模式由本地播放事件决定。初始倾听，音频资源就绪后请求 neutral。
`playback.started` 进入说话，才允许 LLM 队列执行；文本可提前规划。
正式 LLM 计划采用固定播放期限，不等待字级对齐；模拟与真机使用相同期限语义。
旧 immediate/aligned 调度仅保留兼容测试，不能覆盖新计划的结束期限。
确认打断、停止或 `playback.drained_estimated` 会取消当前回复并请求 neutral。
`response.done` 仅表示云端生成结束。播完为时长估计，没有设备结束回执。
旧回复的停止和迟到规划不能恢复旧动作或打断新回复。

## 固定期限与抢占

模型给出 `start_s/end_s`，相对于本条回复首次播放起点；`end_s` 是整条动作指令轨迹应已完成的期限。
`start_unit/arrival_unit` 在此模式仅绑定语义，`arrival` 不再冒充结束点。
请求携带 `playback_elapsed_s`；规划、传输及制动时间均消耗原窗口，不得向后顺延。
动态动作由执行端使用录制核心时长，模型不再输出 `duration_s`；先前约束仍留给旧接口。

迟到但尚未过期时，下层检查剩余窗口。预留实测／指令协调最多500ms与传输余量，切换不低于保存配置的最短值及500ms；窗口不够就丢弃。
原生在真正启动前，用解析后的完整轨迹总时长再次检查原截止时间，并预留50ms原生余量。
有多个已到期开始的候选时，只保留最新应执行者；旧动作不会在新动作之后补做。

B需要执行而A仍活跃时，取消A并等待结果及原生idle，再检查B的剩余窗口；A不恢复。
制动不是瞬时操作，等待idle超过3秒会放弃B。预计完成计时不能释放固定期限动作槽位，必须处理对应job_id的执行结果。
原生拒绝带job_id返回Motion，不再把固定期限请求的原生拒绝拖到通用完成超时。

截止针对指令轨迹，不保证实测关节严格准时到位，也不提供任意运动状态下的无缝轨迹接续。
pose到位后可静态保持至下一动作或倾听复位；end_s不要求自动回neutral。
离线完整验收：`python test/integration/ros2/deadline_acceptance.py`。实现与证据见 `test/experiments/reports/fixed-action-deadlines-20261125.md`。

## 执行边界与已知问题

资产批准、格式、参数、时长、会话 fence、控制权、执行互斥和关节限位仍保留。
原生序列开始前，14 个手臂关节最大实测／指令差大于 0.3 rad 时拒绝，包括 neutral。
此前现场左肩约 0.0357 rad 偏差现可通过此检查；实际动作效果仍待真机验收。
原生 idle 与 ROS accepted 不代表实测关节已经到位。

接管前静止等待、腿／臂／gyro速度、腰绝对角及渐入后姿态偏差门禁已取消。
普通持有控制期间不再因腿速或腰／臂跟踪偏差自动撤权。
lowstate 新鲜度、有限姿态、R1+R2、信号中断、循环延迟、服务健康仍检查。
正常释放回位还保留腿速与腰／臂跟踪偏差检查，不等同于 neutral 请求。
所有真机运行须由用户 Enter 开始和结束。

最新状态见 `test/docs/AGENT_HANDOFF.md`，四节点验收见 `test/experiments/reports/four-core-nodes-20261125.md`。

## 历史模拟方案（2026-11-15）

以下章节为历史实验记录。旧动作 ID、入口和调度描述不作为当前运行规范。


离线回放只输出模拟命令；正式unitree模式由ROS运动网关调用宿主执行器控制G1上肢。FunASR使用 `GuideBot/conversation/alignment/timestamps.py`，新动作逻辑均在本目录。语音不会等待 DeepSeek 或时间戳。

## 修改动作与示例

`actions.json` 是动作定义与参数校验的唯一来源。编辑后在新会话或新 CLI 进程中生效，不在运行中热加载。动作含 `id/name/kind/description/parameters/required/enabled`。`kind=motion` 必须有正数范围的 `duration_s`；它从到位时刻开始计算，不包括切换。`kind=pose` 不带时长，维持到后续动作或回复播放结束。注册的动作只是抽象命令，未来执行端需实现相同 ID，注册本身不会生成轨迹。

| ID | 意义 | kind | 特有参数 |
|---|---|---|---|
| wave | 肩肘带动前臂问候/告别 | motion | duration_s |
| point | 整臂指向已知场景目标 | pose | target_id |
| hold_object | 前方托抱物体，强调结构与特点 | pose | 无 |
| present_sweep | 单臂横向介绍一片展区或一排设施 | motion | duration_s |
| open_arms | 双臂展开表达宽阔、开放 | pose | 无 |
| compare_sides | 两侧前臂交替呈现两类事物 | motion | duration_s |
| frame_object | 双臂间距示意物体尺寸 | pose | size：small/medium/large |
| emphasis_beat | 前臂小幅上下强调关键结论 | motion | duration_s |

参数支持 `number`（必须有有限的 minimum/maximum）、`string`（可有 enum）、`target`（值必须是场景清单内 ID），默认拒绝额外字段。`enabled=false` 会同时从可选动作与相关 few-shot 中移除该动作。没有坐标、关节角度或手指参数。

`few_shots.json` 只示范 wave 和 point，再给一个空动作负例。hold_object 及新增五个动作都没有正例，用来观察模型能否依据注册描述选择它们。`prompt.md` 是系统 Prompt 模板，注册表在请求时动态填入；示例作为 user/assistant 消息注入。未示例不等于预训练未见，这不是模型训练层面的零样本研究结论。

真实场景目标另外传入 JSON 列表，例如 `targets.example.json`；默认目标列表为空，不将示例目标冒充现场位置。LLM 只能选择 target_id，下层保存其空间含义。

## 检查实际 Prompt

在仓库根目录、GuideBot Conda 环境中执行，无网络与外设：

```bash
python -m test.tools.gesture prompt --text '请注意这里的沙盘。'
python -m test.tools.gesture --registry /path/to/actions.json prompt
```

文字单元复用 FunASR 的中文字符/英文词/数字串规则。LLM 引用程序分配的 unit_id；offset 和 response_id 由本地保存，不让模型猜时间。

## 真实 DeepSeek 测评

进程必须实际继承 `DEEPSEEK_API_KEY`。在其他终端执行 export 不会修改已经运行的进程；需要在启动命令的同一 shell 加载配置。程序不会搜索其他用户文件，也不读取、打印或保存 Key。

```bash
# 已有配置文件时，在同一 shell 执行 source /你的配置文件绝对路径
python -m test.tools.gesture evaluate --repeats 2
# 可配置 DEEPSEEK_MODEL、DEEPSEEK_BASE_URL；默认 deepseek-chat 与官方地址
python -m test.tools.gesture evaluate --model deepseek-chat --case hold_model
```

该命令只发送 `evaluation.json` 中的人工合成文字和示例目标，不上传录音或知识库。默认 21 个用例：每个动作两个正例，加五个负例。注册动作改变后应同步调整评估用例。结果默认在 `~/.local/state/guidebot/gesture-evaluation/`，包括逐条计划、耗时、错误和汇总；汇总记录注册表/Prompt/示例摘要。网络/格式错误计入失败，不从分母删除。

分别查看 `seen`、`unseen`、`negative`：前两者分别表示是否有 few-shot 正例。动作集合精确匹配和 target_id/size 参数匹配分开计数。该小测试集不是人工自然会话评估，也不测真实下层效果。

## 无网络录音回放

回放使用显式缓存的人工或历史计划文件：

```json
{
  "response_id": "录音中对应的回复ID",
  "targets": [{"id": "sand_table", "description": "园区沙盘"}],
  "actions": [
    {"action": "point", "target_id": "sand_table", "start_unit": 50, "arrival_unit": 52}
  ]
}
```

其中 ID 只是格式示意，必须按对应录音文本检查。先验证 response_id、锚点范围和参数，再进行墙钟 PCM 回放：

```bash
python -m test.tools.gesture replay --data recordings/live-session \
  --response-id a9525bae-4a90-4a84-acbb-6a707578492c \
  --plans /path/to/cached-plans.json --output /tmp/gesture-replay
```

该入口实际运行独立 FunASR 子进程，按原音频事件到达时间发送 PCM，读取 `alignment.starts` 后解析两个锚点，按预计播放时钟输出模拟命令。沿用 4s 窗口、0.5s 更新、0.25s 尾部保留；仅接受完整回复，不对中断音频做全文修复。历史日志没有 delta 内容，因此该回放只使用实际完整文本到达时刻，不冒充真实文本增量回放。缓存计划回放不代表 LLM 识别成功。

实验性 `replay --no-resync` 同时关闭周期性/冲突触发的前缀重同步，以及回复结束的全段修复。结束时只做普通滑窗并记录 `scope=final_window`，仍为 provisional，可能缺少尾部单元。冲突窗口被丢弃，等待下一批输入，不强制修复。该开关不改变线上默认参数；底层选项为 `resync_every=0, final_repair=False`。

`test/experiments/timestamps/listen_start_boundaries.py` 可把 `alignment.starts` 的首次或末次快照起点转换为插入静音的 WAV。原音频完整保留，每个已有起点插入 150ms 静音；缺失起点不从全段参考补齐。`--reference` 仅用于偏差统计，不用于试听切点。

## 会话连接与调度规则

未来在有设备的环境中，保留手动 Enter 启停：

```bash
python main.py --gestures
```

本服务器不要运行该硬件入口。`--gestures` 默认关闭。2026-11-15 起，开启时使用 `timing.py` 中综合测量最好的尽力同步配置：单线程、动态 INT8、同窗口 predictor 复用、完整前缀、0.5s 更新、0.1s 尾部保留、关闭周期重同步、完成后修复。`window=120` 是已有回复长度上限内始终从零计算，不是等待 120 秒。327 单元墙钟对照为 314/327 同时满足一字容差和提前发布，仍非严格保证；过程和边界见 `test/experiments/reports/realtime-optimization.md`。原有单独 `--timestamps` 参数仍保持 6/2/1。正式ROS入口在缺少动作Key或初始化失败时终止本次启动，不静默降级。

回放入口的默认 4s/0.5s/0.25s 保留为历史对照；复现新的动作配置需显式给出：

```bash
python -m test.tools.gesture replay --data recordings/live-session \
  --response-id a9525bae-4a90-4a84-acbb-6a707578492c \
  --plans /path/to/cached-plans.json --output /tmp/gesture-best-replay \
  --window 120 --step .5 --tail .1 --resync-every 0 \
  --threads 1 --reuse-predictor --quantized
```

`--no-resync` 仍同时关闭结束修复；上述新方案需要保留结束修复，所以使用 `--resync-every 0`。`--no-final-repair` 可单独关闭结束修复。`--cursor-from-starts` 和 `--count-offset` 仅为失败候选的显式实验开关，非推荐设置。ONNX 编码器保留在离线实验工具，不是动作运行依赖。

`service.py` 负责非阻塞队列、文本合并和请求生命周期，`planner.py` 负责 SSE JSON 解析与校验，`scheduler.py` 负责时钟和状态。每个回复最多一个在途请求，全局最多两个请求，用第二个槽位容纳打断后的新回复；不存在持续积累的旧文本请求队列。短语边界等待至少 180ms，最长聚合窗口约 400ms，前提是没有同回复在途请求。该等待只作用于动作规划，不作用于音频。

新请求携带完整文字上下文、已有计划和前次文本末尾 16 个单元的可选锚点重叠范围。模型可以依据新增后文补充动作；本地按动作和到位锚点去重。非追加文本修订撤回待提交动作；已提交动作保持冻结。SSE 中每个完整动作对象通过本地校验就可进入调度，最终 JSON 仍严格校验。若尾部 JSON 或网络失败，撤回该请求尚未提交的动作；已经提交的模拟命令只保留审计记录，不回跳。

调度条件是计划、两个锚点与播放时钟均就绪。默认可提前 30ms 提交携带未来起止时刻的命令，以吸收轮询误差；这是命令提交提前量，不是语音缓冲。开始已过但到位未过则压缩切换，到位已过则跳过。动态动作及位姿过渡期间占用上肢资源，冲突动作跳过；到位后保持的位姿可由下一动作平滑替换。

云端生成 completed 不等于播放结束，只触发最后一轮规划。播放预计结束、确认打断或取消会取消该回复并记录模拟 reset。请求结束后晚到的计划不会恢复已取消回复。API 故障、动作队列溢出、观察者错误都不传到音频接收路径。

日志 `gesture.jsonl` 包括 planner_started/planner_result、planned、scheduled/revised、command、skipped、cancelled/reset。`gesture.command` 的 start_monotonic/arrival_monotonic 是预计播放时钟下的模拟期限，不是机器人实测到位或真实 DAC 时间。动作执行接口准备好后，应接入消费这些命令的适配器，并重新验证资源冲突和真实反馈。

## 验证边界

本轮完成注册/解析/调度/取消与会话事件接线测试，以及真实 PCM + FunASR + 缓存计划回放。真实模型检测结果与首次动作输出延迟只有 evaluate 实际成功调用 API 后才成立。最新服务器回放观测及 Key 状态见 `test/experiments/reports/gesture-integration.md`。

DeepSeek JSON 模式一手文档：https://api-docs.deepseek.com/guides/json_mode 。客户端显式设置 `response_format={"type":"json_object"}`，Prompt 包含 JSON 约定，仍在本地验证结构与语义参数。

## 在线整句宽限（2026-11-27更新）

在线单锚点和多锚点候选统一采用整句宽限，取消固定1.5秒上限。先尝试原关键帧时序；入口错过、负起点或原窗口与正在执行的动作冲突时，可以把整条轨迹统一后移。只要新启动时间早于首个引用锚点所在句子的结束时间，即可完整执行；动态核心和末帧保持均可跨句。实时入口固定0.7秒，离线入口按前后姿态取0.5～1秒，核心总时长不低于批准下限；各帧独立对齐关键词，不再固定旧帧间比例；不附加库级最低保持。多锚点整体使用同一平移量。离线预编排与旧fixed_deadline路径仍严格。

句域由句号、问号、叹号、分号、换行等硬边界近似，逗号是软边界。GPU输出已有的字词end现在经Anchor.has_end/end传入ROS，避免末字尚在播时提前结束句域。旧start-only录制数据仍可使用同句已知后文start作保守界限；边界证据不足时暂等，句域结束、播放结束或取消后不会补动作。现有300秒全局编译边界保留。

容错不会挤走后面已安排且原本可按时执行的候选。先收集所有可编译的原始窗口，再检查容错窗口是否与它们相交；冲突时先把迟到动作顺延到受保护窗口结束之后，依次寻找可用空档；同批候选排序后发现的新冲突也重新顺延。只有顺延后已无法在原句内启动才拒绝，句末锚点不足则等待补齐。完整入口/核心/hold/截止余量都计入资源占用。尚未生成或锚点未就绪的未来动作无法提前预知；已提交动作沿用不抢占规则。同轮前一个动作即将结束时，提前提交检查会等待其释放，不再仅因当前仍忙就立即拒绝本来可准时启动的后继动作。

正常command标记alignment_mode=word_aligned；容错为sentence_grace并记录anchor_shift_s。scheduled含original_start_s、scope_end_s及scope_rule=start_before_sentence_end。在线宽限的句域拒绝为anchor_grace_scope_exceeded，等待事件为gesture.grace_waiting；不再因首个资源冲突直接拒绝。严格离线路径仍可记录semantic_window_conflict。

正式在线/离线Prompt均用正向表达，每个有信息短句目标1～2动作，普通优先1个；持续保持姿态最合适时允许空列表。在线每请求最多3候选，离线最多100候选。每句数量是模型规划目标，实际执行仍需准入。后台动作表带真实入口/核心/保持下限，模型输入仍为原文。跨批句域预算与增量重选未实现。

### 句末未知时的在线准入（2026-11-27）

最后一个已对齐字的结束时间只是同句已知范围，不是句子截止时间。句末尚未对齐时，若同句证据相对播放头落后不超过1秒，允许在当前播放头后250毫秒内启动完整轨迹；100毫秒提交提前量保留。这个1秒是证据新鲜度上限，不是动作迟到或整句宽限上限。更远的排队启动点继续等待，证据过旧则anchor_grace_alignment_stale拒绝，避免无限放行。末字已知或下一句锚点已出现时，仍以已知边界关闭旧句，不挤占已提交动作。scheduled记录scope_complete，未知句末容错的scope_rule=recent_sentence_evidence。此时scope_end_s只是已知下界，不声称精确句末；严格离线prepared不使用此规则。
