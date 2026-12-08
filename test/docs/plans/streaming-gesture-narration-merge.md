# 实施状态（2026-11-27）

已在独立分支 `codex/merge-streaming-gesture-narration` 选择性接入，未合并或推送main。下方保留设计阶段记录，“尚未实施”均为历史状态。

已完成24动作资产、关键帧引用协议、DeepSeek流式入队、GPU标点窗、原生分相执行、录制工具和逐片段离线导览。没有3秒音频等待；沿用feature同轮串行不抢占，用户确认打断取消。历史固定期限抢占仅保留兼容测试。

正式在线Prompt为prompt.md；离线为preplan_prompt.md；reference_*仅供原分支结构化输入对照。所有Python运行使用GuideBot3.8，未变更requirements或安装依赖。

真实45.48秒录音工作进程回放197/197单元，62次更新，0乱序/告警，0全前缀重同步。最终窗口使用已知剩余字数补齐，不重算全文。时间戳仍可能漂移，不把完整覆盖当作声学精度保证。

验收与限制以docs/AGENT_HANDOFF.md开头为准；本轮没有真机、实际播音或云端API验收。

---

# streaming-gesture-narration 合并方案

日期：2026-11-27。状态：方案，尚未合并或改动运行代码。

## 结论

以 main 为目录、会话和通信骨架，迁入新分支的动作资产、关键帧时间编译、离线整段编排和制作工具。不要直接 merge 后按 ours/theirs 批量解决冲突，也不要整批 cherry-pick 两个大提交。

保留来源分支不动，在 main 上建立 codex/merge-streaming-gesture-narration 分阶段迁移。先复现分支协议作为参考，再接入正式业务；复现路径和产品协议优化分别验收。

推荐正式协议继续遵守主线“模型负责文本引用、本地负责时间”原则，同时增加真实动作帧号。分支原始 unit/时间戳协议只作为迁移对照，不在迁移时无声替代用户此前确认的文本协议。若用户希望原样采用分支协议，也可以调整这一项，其输入体积与耦合成本须明确。

## 已确认的合并约束（2026-11-27更新）

- 在线首包立即走现有扬声器链路，不引入3秒等待，不等待LLM或时间戳；这里“立即”不代表消除设备和原有发送缓冲。
- 动作尽力而为：能保持目标关键帧对齐且完整执行才下发，来不及则跳过。不得把动作顺延、补播或压缩到验收核心以下来追赶音频。
- GPU FP32时间戳采用标点窗，替代来源12秒窗；没有可用标点时从当前窗口起点继续，不能凭文字标点猜音频切点。
- 所有迁入Python代码、工具、模型和ROS节点统一适配本机命名GuideBot Python3.8环境，保留SDK/ROS库隔离和当前固定GPU依赖。
- 离线生成发生在播放前，允许耗时规划；运行时也不为临时动作重规划延迟已准备好的音频。

## 三种链路对比

| 对比项 | main现有链路 | feature原始链路 | 建议合并链路（尚未实现） |
|---|---|---|---|
| 在线音频主路 | 云端音频→现有扬声器 | 云端音频→首包后等待3秒→扬声器（启用手势时默认） | 云端音频→现有扬声器，动作/对齐均在旁路 |
| LLM何时能开始 | 原文满足10字和标点边界，不必先有时间戳 | aligned模式依赖已知未来锚点及其可规划范围 | 与main一样先分析原文，引用意图等本地时间戳 |
| LLM输入 | system规则+动作库；user为分段原文 | system规则+库；user含units/锚点/预算/历史/播放进度 | 可见规则+真实帧描述库；user为分段原文 |
| LLM输出 | action、begin、finish_by两个引用 | action、keyframes(frame/unit)、hold_s | action、keyframes(frame/quote)、hold_s |
| 本地绑定 | 两个引用→本地unit→时间戳 | 模型unit→已有时间戳 | 引用→本地unit→时间戳，真实帧编号校验 |
| 目标含义 | finish_by首字时整条动作完成 | 目标unit首字时指定帧到位 | 目标引用首字时指定帧到位 |
| 时间戳 | GPU全前缀 | 来源12秒滚动窗 | GPU标点窗，旁路持续更新 |
| 时序规划 | begin到finish_by形成截止窗口 | 按帧比例反推1秒入口、完整核心与保持 | 复用关键帧时间编译；过期/不足直接丢弃 |
| 提前量来源 | 音频比播放快时的自然提前量 | 自然提前量+主动3秒等待 | 仅自然提前量，不保证每轮都有动作 |
| 已提交同轮动作 | 支持新动作抢占 | 不抢占，冲突候选跳过 | 仍需明确；不阻塞音频并不自动决定抢占策略 |
| 离线路径 | 导览分句音频缓存；尚无来源完整编排 | 全文时间戳+规划+整段轨迹和演练 | 生成期预编排，接现有导览bundle与续讲 |
| 环境 | 当前GuideBot Python3.8/GPU | 历史环境3.10与系统Foxy3.8分离 | 全部迁入当前3.8；依赖不混库 |

main已经实现“LLM不懂时间，本地负责时序”；它的局限是只约束整条动作完成，不能选择语义最合适的中间帧。

feature能精确表达“说到某词时哪一帧到位”，而且有实机经验；但原始在线路径把时间信息与LLM输入绑定，3秒等待也改变交互时延。

建议链路组合二者：沿用main的并行文本分析与音频优先，迁入feature的真实帧语义与时间编译。取消等待后，开头动作通常更难赶上；GPU对齐加速不能消除LLM请求、1秒入口和完整核心预算。这是尽力而为的预期结果。

以“也就是我啦”为例：main的finish_by表示整条动作在该词开始前完成；新链路选择R_Draw_In_Hold的frame=1在该词开始时到位。若模型返回时反推入口已过，跳过该动作，不延后到说完后补做。

## 标点窗的准确规则

时间戳标点窗与“给LLM每段至少10字”是两套独立规则；对齐器不用等10字或下一个标点才工作。

1. 当前回复起始尚无有效边界时，从音频0点累计对齐。
2. 标点前末字必须已有完整start/end，且end早于当前音频尾部安全区，才成为可用边界。
3. 取最近一个可用边界，从该字end切音频，原文从标点后第一个单元开始；把局部时间加窗口起点还原为全回复时间。
4. 新文本或足够的新音频到达就更新当前窗，保留之前的时间戳。无标点长句允许窗口变长，不偷偷限制12秒。
5. 采用现有常见标点集合，排除数字小数点，测试英文缩写与文本修订；文本修订影响切点时撤销相关游标和未提交意图。
6. 局部收尾不宣称完成全段修复。每个回复维护独立游标，取消清理状态；旧回复结果不进入新generation。
7. 对齐冲突、缺失或动作开始已过时只拒绝动作。保留告警和全前缀对照能力，不自动暂停音频或静默切回12秒窗。

现有实现：GuideBot/conversation/alignment/timestamps.py 的 ResponseAlignment.punctuation_window。正式时序配置当前仍未开启，本轮只更新方案。

已有GPU证据：test/experiments/reports/punctuation-window-20261125.md。45.48秒样本相对完整音频模型参考的起点差p95为160ms、最大480ms，未过当时100/300ms标准；另一102单元回复p95为80ms、最大190ms，通过。该参考不是人工声学真值。两条均完整覆盖且无告警，所以“无告警”不能替代漂移验收。上线前沿用同一标准复测长回复、突发到达和多轮。

## 读取范围与版本

- main：57d288e8fba473936214dd80b9a1a239e5385a7a。
- origin/feature/streaming-gesture-narration：27a3863（前一提交 009e5aa）。
- 共同基点：2c2ce582e8c97e42e31a69bbb8c7637dde89d039。
- 分支相对基点：172 文件，12005 行增加、1170 行删除。
- 已核对动作加载、Prompt、Planner、Service、Scheduler、Python执行器、ROS Action、C++序列、时间戳、录制工具和离线演练入口。
- git merge-tree 三方预览显示文本冲突及大量本地删除/远端新增旧路径；旧 Git 的预览没有现代完整重命名处理，不能将其计数当成最终冲突数。
- 此轮没有执行合并、调用模型、启动真实设备或安装依赖。

用户报告该分支已在另一环境跑通离线语音动作和实时语音动作；这是重要验收依据。本轮未复测该实机结果。分支历史 handoff 同时含“只读通过、待现场演练”的旧条目，不能把所有历史方案都视为实机通过。

## 两条链路的差异

| 事项 | 当前 main | 来源分支 | 合并处理 |
|---|---|---|---|
| 目录 | developer / runtime / GuideBot/robot / test | GuideBot/ros2、GuideBot/runtime、drivers、tools、tests | 全部映射到当前结构 |
| 模型输入 | 至少10字、标点边界的原文分段 | units、eligible、时间锚点、已选动作、执行预算、播放进度 | 原协议先做对照；产品保留引用输入原则 |
| 模型输出 | action、begin、finish_by | action、keyframes(frame/unit)、hold_s | 增加带原文引用的关键帧协议 |
| 对齐语义 | 说到 finish_by 时整条动作结束 | 说到目标词时指定真实帧到位，完整核心继续 | 明确升级语义，不能仅替换字段名 |
| 在线时长 | 本地截止规划 | 1秒切换、验收核心下限、可延长核心、末帧保持 | 迁入编译器和显式分相；逐项验证 |
| 在线冲突 | fixed-deadline 支持新动作抢占 | 同轮已提交动作不抢占，后选冲突丢弃 | 推荐先沿用来源串行规则；用户打断始终取消 |
| 音频等待 | 无来源分支的默认3秒等待 | 首包后默认等待3秒，可配置 | 已决定：取消等待，动作不阻塞音频 |
| 时间戳 | FP32全前缀，120秒上限 | 12秒滚动窗、起点游标、无终末修复、输入合并 | 已决定：GPU标点窗，输入合并独立迁移 |
| 导览 | 分句TTS缓存、插话状态机、句级续讲 | 整段音频+关键帧整段编排、独立演练入口 | 将编排能力接入现有bundle；不创建第二套会话 |
| 运行环境 | 本机GuideBot Python3.8+CUDA11.4 | handoff记录Conda3.10/Foxy3.8分离修复 | 保持本机既有3.8与GPU依赖，不照搬解释器设置 |

## 应优先保留的能力

1. 真实动作库及可审阅物理描述。来源物理目录49项，metadata 29项，其中24 approved、5 draft；24条Prompt描述。actions.json的22条不含全部韵律动作，不能用它直接计算可选动作数。最终可选数量必须由Catalog合并两套注册、验收状态、文件与SHA后实算。
2. 30个旧ID迁移表，以及L_/R_/B_规范。只做ID映射，不把旧neutral和新B_Neutral_Rest重复注册为两种动作。语义function名不按动作ID误替换。
3. compile_intent：按录制帧比例拟合统一核心时长，反推入口与结束，拒绝不一致、多帧间距不足、负开始和过期计划。
4. preserve_transition和显式transition/core/hold，避免Python编译和C++执行分别缩放造成时间不一致。
5. 全文预规划、有限冲突修订、显式排除候选、完整轨迹检查与ready标记。保留原始模型结果和剔除原因。
6. 录制任务、按ID注册、SHA/版本绑定的描述校对、试播确认、旧确认失效机制。
7. 请求快照、逐轮摘要、回复提交时延记录；日志继续写Git外。
8. 跨账户共享控制锁；不可删除锁文件“修复”占用，不改变单运动出口。

## 目录映射

| 来源 | 目标 |
|---|---|
| assets/motion/* | assets/motions/* |
| GuideBot/actions/prompt_stream.md | GuideBot/actions/prompts/prompt.md（正式在线模板） |
| GuideBot/actions/prompt_preplan.md | GuideBot/actions/prompts/preplan_prompt.md（离线模板） |
| GuideBot/actions/prompt_descriptions.json | assets/motions/prompt_descriptions.json（动作库数据） |
| config/motion/recording_tasks.json | GuideBot/robot/config/recording_tasks.json |
| drivers/unitree_motion/planning.py | GuideBot/robot/motion/planning.py |
| drivers/unitree_motion/*.hpp、*.cpp | GuideBot/robot/motion/native/ |
| drivers/timestamps/runtime.py | GuideBot/conversation/alignment/timestamps.py |
| GuideBot/runtime/workers/motion_executor.py | runtime/app/workers/motion_executor.py |
| GuideBot/ros2/interfaces/... | runtime/interfaces/guidebot_interfaces/... |
| GuideBot/ros2/nodes/* | runtime/ros2/nodes/* |
| tools/motion/* | test/tools/motion/* |
| tools/narration/* | test/tools/tour/*，抽取生产可复用能力到GuideBot/task/guide |
| examples/gesture_from_audio/* | test/experiments/gesture_from_audio/*，生产模块不得导入该目录 |
| tests/*、drivers/*/tests/* | test/unit/对应分类与test/integration/ |
| artifacts/*、data/* | Git外账户数据目录；只迁移小型脱敏测试夹具 |

所有给模型的规则、JSON契约、示例都放developer可见模板；后台只注入注册动作数据。两个模板分别服务在线和离线，不恢复旧锚点Prompt历史备份。

## 正式数据契约建议

建议名：keyframe_ref_v2。示意输出：

```json
{"actions":[{"action":"R_Draw_In_Hold","keyframes":[{"frame":1,"quote":{"text":"也就是我啦","occurrence":1}}],"hold_s":0}]}
```

模型读取原文和动作注册信息，选择真实帧与连续原文。程序将引用映射到原文单元和本地时间戳，再复用来源compile_intent。播放进度、当前准入、过期判断、轨迹时间拟合都由本地完成。帧号是动作库内真实编号，不是让模型逐字数unit。

在线保留至少10字的标点切段与请求串行规则。短尾段、跨段引用、重复原文必须有明确单测。由于模型看不到时间，它不能提前保证多关键帧间距可行；第一版默认一个重点帧，本地拒绝不可行候选。先比较关键帧覆盖率和拒绝率，再决定是否增加本地受限重试，不能声称协议改变后仍自动继承来源全部效果。

离线采用同一引用输出，可读取全文并多轮修订；本地把冲突区间和可替换引用作为诊断。若采用需时间预算的原始分支Planner，它必须显式标记为参考协议，不能混用同一schema。

内部编译计划包含：protocol_version、response_id、generation、job_id、asset_sha/version、alignment_version、start/arrival/end_monotonic、transition_s/core_s/hold_s。只向执行器下发编译后的计划，不下发模型文字让底层自行解释。

ROS ExecuteGesture须增加timing_mode、core_s、hold_s，并检查transition时长的单一来源；保留现有session/generation标识。同步更新发送节点、接收节点、IPC校验和原生序列；不能只改.action。重建生成接口并整组重启节点，拒绝新旧接口混跑。

## 离线导览接法

生成：现有点位讲解词 → 现有StepFun TTS缓存 → 本地全文对齐 → 全文动作选择 → 本地编译/冲突修订 → 音频和动作资产指纹 → 原子发布bundle。

运行：现有TourSession → 同一StreamingSpeaker/AEC参考 → playback.started建立单调时钟原点 → 执行已验证计划。在线插话回答继续走实时动作路径。不能让独立rehearse入口和TourSession同时持有扬声器或手臂。

现有导览是分句重播，而来源是整段连续轨迹。这是单独集成任务：第一版建议按现有可恢复segment编译子计划；若语义跨segment，应在注册时调整片段边界。不得直接把整点全局时间套到重播句子的0点。

云端确认插话后，同时取消音频、当前动作和未提交计划，generation递增；候选VAD不能中断。回答结束后复用主线当前句重播规则，重新建立播放原点并从当前实测/指令姿态完成入口，不续用旧轨迹时间。听说模式和中性姿态ID一起迁移。

此轮不接导航移动出口，不改变Nav2/RViz及其硬件标定限制。

## 分阶段实施与提交

### 1. 固定可复现参考

冻结上述两个SHA。记录来源实机使用的命令、环境、在线等待设置、动作版本与日志。来源artifacts和data被Git忽略，成功手工9动作方案、音频与在线日志未必存在于远端；从原机器提取脱敏证据与资产指纹到Git外，再制作可入库夹具。缺原始材料时先做代码级验收，并明确尚未对齐实机基线。

### 2. 动作资产和制作工具

迁移ID、轨迹、metadata、描述与确认工具，检查所有SHA和预览确认。更新主线neutral、序列、默认动作和测试夹具。覆盖录制必须使旧确认失效。尚未录制/草稿保持禁用。逐字节保留原轨迹，不同时重录或修改时长配置。

### 3. 原生执行和内部通信

先迁入显式分相、preserve_transition、时间编译与共享锁，再更新完整ROS/IPC链。用固定意图绕开LLM验证Python与C++时长一致、取消与截止规则。关节限位、命令偏差、接管、制动与急停不因分支修改而统一放宽。

来源还删除了腰部按角差估时并改固定1秒。它与关键帧能力并非必须绑定，单独评估，不作为普通冲突解决顺带覆盖。

### 4. 在线动作规划

先以来源原始输入/输出做离线对照，复用其已知候选。再实现引用绑定的新协议并对同一组文本比较选词、帧号与可执行率。保持DeepSeek SSE完整对象解析、取消与generation隔离。加入摘要和请求追踪。

同轮串行、不抢占推荐先作为新关键帧模式的明确策略；确认用户插话必须立即取消。此前用户要求“新动作到时替换旧动作”，若仍要求适用于关键帧模式，应单独实现平滑抢占并真机验收，不能把分支“不抢占”当作已获同意。

### 5. 标点窗和不阻塞播放

迁入队列合并、取消优先、保留全部PCM、避免旧推理快照排队；启用现有GPU标点窗，并核对partial/final行为与来源worker兼容性。12秒滚动窗不作为合并后策略。

不迁入来源默认3秒等待，不再安排等待时长扫描。使用同音频与实际delta对比标点窗和全前缀，覆盖长回复、突发音频、多轮和取消；度量对齐偏差、漂移、锚点ready提前量、模型首动作时延与动作丢弃率。任何实验不通过也不能靠延迟音频解决。

增加独立验证：模型慢/卡住、时间戳慢/失败、动作预算不足均不增加语音主路等待。报告用户结束事件到首次音频提交，区分自然设备缓冲与人为动作等待。

### 6. 导览和回归

将离线计划接入现有bundle与句级续讲。音频、原文、规划器/Prompt版本、轨迹SHA、timing profile改变都必须使计划失效；不得加载过期ready标记。

先完成离线/ROS验证，再由用户Enter触发实机：离线讲解动作、在线回答动作、插话停止、回答后重播、长回复多动作及结束中性。新模式合格后切默认，保留可退回当前main的配置/版本。最后再单独决定是否合并回main及推送。

## 验收门槛

- 现有335项Python测试作为主线基线，迁入来源相关测试后修正路径与协议断言；不能为了通过而删除长回复或取消测试。
- 原生新增/迁入ControllerLock、Catalog、Sequence测试；比较动作帧序、时长和SHA。
- 真实本机ROS→IPC→原生offline-server跑通关键帧计划；含负时间、过期、已取消generation、停发和端点关闭。
- 覆盖SSE碎片、首动作早入队、异常结束、断网、重复候选、时间戳修订和多轮旧结果隔离。
- 离线bundle覆盖缓存失效、失败不ready、原子发布、插话后片段重播、音频失败不继续执行动作。
- 来源全量测试曾记录4项旧120秒/final_repair断言不符，不能仅引用历史“全部通过”；在本机3.8/GPU环境重新验证。
- 两条实机路径分开验收。离线成功不代表实时提前量足够；实时成功不代表导览续讲和中断已经正确。

## 建议需要确认的行为

不是技术阻塞，实施前明确两项产品选择：

1. 模型协议：推荐引用+真实关键帧，延续主线职责；分支原协议先作参考对照。若要求第一轮尽量原样复现实机，可先以显式实验配置接原协议，但不直接切生产默认。
2. 同轮动作冲突：推荐关键帧模式先串行不抢占，插话始终取消；若维持旧的动作间抢占要求，增加独立实现与验收阶段。

已确定：无动作启动等待、GPU标点窗、当前Python3.8。它们不再是待选项。模型协议和同轮动作抢占策略仍按上面两项讨论。
