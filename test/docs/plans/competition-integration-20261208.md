> 本方案已实施；现场缺项与验收见[整合验收](../competition-acceptance-20261208.md)。以下保留规划时的决策依据。

# 比赛三任务整体整合方案

日期：2026-12-08。状态：规划，尚未实施目录迁移、合并导航或修改运行逻辑。

## 一、已确认的行为

- main.py为唯一正式运行入口；首次Enter授权后，默认顺序执行任务1→2→3。
- --task 1/2/3只运行指定任务。出现转入下一任务的条件时，打印下一任务编号，清理资源并退出，不执行下一任务。
- 单任务测试默认操作员已将机器人放在该任务起点；不额外自动导航到起点，仍校验定位和设备状态。
- 任务1在沙盘聆听时收到唤醒词才切任务2；机器人回答播放中不打断。
- 任务2只在预录讲稿播放期接受唤醒词打断，回答问题期间不打断；正式使用函数规划续讲，三家供应商统一支持。
- 任务3目标为新增独立电梯点位，不再复用企业墙point2；暂未实现按按钮，到达该点即结束。
- 默认云端自动判停，另一选项是本地VAD判停后显式提交。
- 任务audio的技能列表指函数工具白名单，不引入SKILL.md指令包机制。
- 自动生成录音要求与所选实时对话使用相同音色和语速；不支持或未核实支持时明确失败，不自动更换音色。
- 任务1欢迎录音、任务3电梯出发录音暂用“请配置”占位；占位不能被TTS合成为真实提示音。

## 二、目标目录

```text
GuideBot/
  conversation/                       通用对话与音频能力，不决定比赛任务
    session.py                        会话、收听/回复、取消、结束
    profile.py                        任务传入的prompt/工具/音频策略
    audio/                            采音编排、播放、DSP、唤醒、VAD、时间轴
    tools.py                          工具协议、分发、结果与错误规范
    config/
      conversation.json               provider、云端/本地判停、VAD、DN/AGC开关
    qwen/
      session.py                      Qwen协议适配
      search.py                       原生搜索能力配置/结果处理
      tts.py                          同音色录音准备能力，需明确能力核实
      config/                         对话模型、音色、语速、TTS及搜索配置
    stepfun/
      session.py
      search.py                       保留当前用户版web_research语义
      tts.py
      config/
    doubao/
      session.py
      search.py
      tts.py
      config/
  actions/                            由现gesture迁移
    service.py、planner.py、scheduler.py
    prompt.md、preplan_prompt.md       在线/预规划规则
    config/                           DeepSeek或本地规划器选择
  robot/                              保留实际设备封装与原生动作执行
    audio/、motion/native/、sensors/、config/
  navigation/
    navigator.py                      任务调用的导航接口
    route.py                          点位与本次行走顺序
    backends/nav2_05/                  经核实的05导航与必要依赖
    config/                           地图选择、平台环境、导航参数
  perception/                         现有点云预览和感知能力
  task/
    runner.py                         全流程/单任务调度
    context.py                        注入对话、动作、导航、素材接口
    config/flow.json                   任务顺序及逻辑点位绑定
    skills/                           可复用工具实现，如tour_resume
    consultant/
      task.py、config.json
      audio/qwen/{prompt.md,skills.json}
      audio/stepfun/{prompt.md,skills.json}
      audio/doubao/{prompt.md,skills.json}
    guide/
      task.py、config.json
      audio/qwen/{prompt.md,skills.json}
      audio/stepfun/{prompt.md,skills.json}
      audio/doubao/{prompt.md,skills.json}
    elevator/
      task.py、config.json            本版没有问答状态，不强行建立云端对话
runtime/
  app/、orchestrator/、ros2/、ipc/、interfaces/、telemetry/
  navigation/                         ROS/系统Python环境和进程启动，不写任务流程
  config/                             通用进程/ROS配置和凭据占位模板
assets/
  audio/<播放用途名称>/                文本、音频、时间戳、预规划动作一套
  motions/                            保留现有基础动作、姿态、序列和索引
  maps/<map_id>/                      地图、采点资料、点位坐标和版本信息
  knowledge/                          园区事实资料，任务prompt引用，避免复制三份
  images/                             业务图像素材
  catalog.json                        用途ID与实际素材目录映射
tools/
  prepare_assets.py                   离线素材准备工具
  ...                                 日常需要的素材/采点维护工具
  # 自动化评估、诊断和测试工具仍归test，不把所有脚本混进tools
test/
  test/docs/                               现有项目docs整体迁入，含agent交接和方案
  unit/、integration/、simulation/、diagnostics/、experiments/、fixtures/
archive/
  legacy/                             不再运行的旧代码、入口和历史布局
  local/                              旧workspace等含本机数据部分，Git忽略
main.py
README.md                             人使用的简短运行说明保留根目录
AGENTS.md                             保留根目录，入口改指test/docs/AGENT_HANDOFF.md
requirements.txt、environment.yml     保持当前固定环境，不另建依赖清单
```

说明：task/*/audio放对话规则和函数清单；实际WAV统一在assets/audio。conversation不再从旧developer或某个任务硬编码读取prompt，而是接收TaskAudioProfile。上面列的是拟定位置，现有文件尚未迁移。

## 三、各模块的职责和调用接口

### task：唯一拥有比赛流程的地方

每个任务公开run(context)，返回完成、失败或NextTaskRequested。TaskRunner决定是否执行下一任务；只有它解释--task的退出语义。

TaskContext注入conversation、navigation、actions、asset_store和事件/日志，不让任务自己构造供应商连接、SDK或ROS进程。

### conversation：统一对话，不知道任务1/2/3是什么意思

公开的能力包括：以任务profile打开会话、进入收听、播放录音、返回回复/唤醒事件、取消及关闭。内部统一维护音频设备、云端会话、收听/播放互斥、DSP和工具调用。它不能自行导航、切任务或决定下一段讲稿。

供应商通过组合适配同一接口，消除Qwen/StepFun继承DoubaoSession的现状。共享状态机不再放某个供应商文件中，也不再用self.provider_options保存通用数据。

核心事件带run_id、task_id、utterance_id/narration_id与epoch。任务切换、取消或切点后，旧回复、旧唤醒结果和旧续播计划不可影响新状态。

任务profile包括prompt、工具列表、知识引用和唤醒允许范围；供应商模型、音色、搜索开关属于provider配置。切任务时更换profile和工具白名单；保留明确允许的交接数据，不把旧任务工具残留到新任务。连接是否重建由各适配器保证正确，不由业务任务处理WebSocket细节。

### actions：说话动作的统一调度

预录讲稿使用assets中的已准备动作；动态回答可沿用当前在线手势规划。任务和conversation通过播放事件与utterance ID联系动作调度，不直接发关节命令。导航与上肢控制权交接沿用导航05已有协议。

动作是否启用、在线规划器选择与执行模式显式配置。默认整合验证先用模拟执行器，实机仍由操作员Enter授权和现场验收，不能拿Mock通过代替验收。

### navigation：只处理去哪、是否到达、失败和取消

任务只调用navigate(point_id)、接收到达/失败事件及cancel；导航模块管理内部路线和05进程状态。到达必须是导航实际确认结果，不由任务直接改坐标或伪造arrived。

runtime保留ROS2与主机进程的环境隔离。Nav2继续用系统Python/ROS环境，语音继续用GuideBot Python3.8，不能将二者的环境变量直接混用。

## 四、三任务状态流程

### 任务1 consultant

全流程：导航point0待位→等待本地唤醒→播放consultant欢迎素材→释放行走所需控制权→导航沙盘point1→确认到达、停稳→开放问答。

问答回复播放期间关闭唤醒检测；聆听期间检测到唤醒词，产生NextTaskRequested(2)。普通语音问题继续交conversation。控制词事件优先于新一轮问答；若识别结果返回时已有回复在播，则等待该回复排空再切，遵守不打断回答。

--task 1独立运行默认已在point0，从等待唤醒开始；不再次导航到point0。切任务2条件发生时打印退出。

### 任务2 guide

全流程从沙盘point1开始：播放guide沙盘素材→播完并完成相关动作回收→导航企业墙point2→确认到达停稳→播放guide企业墙素材→产生NextTaskRequested(3)。

预录音频播放时：本地最佳AEC+SeACo检测唤醒词/保留Enter调试打断→停止讲稿与相关动作，冻结音频游标→收听问题→模型调用tour_resume(action=context)取得从当前point开头到打断字的文本及候选边界→回答并自然衔接→同一函数action=plan确认标点边界→回复生成结束且本地音频排空→按计划续播原录音与剩余动作。

模型可在回答音频前提交计划，也可在本轮生成过程中提交，但必须在本地恢复前取得有效计划。时间戳与播放位置均保留估计属性，不把它描述为硬件精确游标。缺计划/错误边界不静默跳播，暂停并记录原因。重复文本用offset/ID区分，旧interrupt ID拒绝。

云端回复期间不检测唤醒打断。导航期间不开放比赛问答，停止命令和硬件故障处理始终有效。

--task 2默认机器人已在沙盘point1，直接从该讲稿开始；point2播完时打印即将进入任务3并退出。

### 任务3 elevator

从企业墙point2开始：播放elevator出发提示素材→释放行走所需控制权→导航新电梯点位elevator→确认到达→结束全流程。

新电梯点坐标先标待配置，不编造坐标。本版不包含按电梯实现、不会宣称按钮已按下。--task 3默认已在point2，直接执行提示和前往电梯，结束后退出。

### 全流程与单任务共有行为

启动前完成所需资产和定位条件校验，再由Enter授权。全流程预检整个流程所需内容；单任务只检本任务需要的内容。录音和点位为占位时，不允许先走到一半才发现后续内容缺失。

main.py不带--task按1→2→3自动衔接，无需每次再确认。带--task时，同一TaskOutcome只打印下一任务并清理退出。显式取消、导航失败和设备失败停止当前执行，不自行跳到下一任务。

## 五、导航分支核对结果与迁移方式

已拉取origin/snapshot/lxy-integrated05-20261208，固定提交9d951371c75b9fdc3b7d187450c912ce5b8c9bfb。

已核对：GuideBot/task/guide/integrated_navigation.py、runtime/navigation/g1_nav2/scripts/tour_integrated_05.py、full_tour_protocol.py、GuideBot/task/guide/config/integrated.robot.json、enter_test_05.json、test/docs/VERSION_05.md和AGENT_HANDOFF开头。

现有05特性：

- 导航在隔离的系统ROS环境运行，通过状态JSON/命令JSON、run/seq、互斥锁与5秒租约和语音进程协作。
- 地图lab_20261130；p1/p2/p3分别映射旧point0/point1/point2，有audience_yaw。
- 当前05修订出发unknown上限0.08，仍保留3帧、匹配/时效/协方差等条件；步行限速0.4m/s。
- 无真实障碍报警的卡顿约2秒尝试刷新，保留次数与间隔限制；到达、转向和定位确认后才允许讲解。
- 行走前释放上肢，到点停稳再接管。原02冻结，不修改其目录或共享依赖。

不能把IntegratedNavigator原样当通用导航：它强制导航点数等于讲稿点数、顺序完全相同；首次只能到第一站，随后只能下一站。配置还有/home/lxy绝对路径。新任务包含等待、问答和新增电梯点，必须解除讲稿与导航的一对一绑定。

拟保留05算法及必要的底盘/上肢交接实现，重做任务无关的导航接口和路径配置。本次行走序列由TaskRunner显式提供：全流程为point0→point1→point2→elevator；独立任务1只需point1，任务2只需point2，任务3只需elevator。任务已在起点的事实来自单任务启动约定和定位检查，不冒充导航到达回执。

原p1/p2/p3与新逻辑点0/1/2建立显式映射，新elevator坐标待采点。不要将旧实验地图坐标直接当比赛现场坐标。05的最新三项修订与原02区分保留，声学部分继续用当前已验收LocalVQE+SeACo。machine_snapshot整目录不作为活跃第二套代码导入；所需依赖选择性迁移，保留来源和哈希。

## 六、assets规划

每个目录名描述播放场景，避免只叫audio1/audio2：

```text
assets/audio/
  consultant_point0_welcome/
    text.txt                     请配置
    asset.json                   status=needs_configuration
    audio.wav                    待用户提供或由工具生成
    timestamps.json
    actions.json
  guide_point1_sandbox/
    text.txt                     当前point1完整讲稿
    audio.wav                    当前point_1.wav原样迁入
    timestamps.json              当前锚点和来源信息迁入并校验
    actions.json                 现有预规划动作转换并校验
    asset.json
  guide_point2_company_wall/
    text.txt、audio.wav、timestamps.json、actions.json、asset.json
  elevator_point2_departure/
    text.txt                     请配置
    asset.json                   status=needs_configuration
    audio.wav、timestamps.json、actions.json
```

以上“待生成”的文件只是结构说明，不写假空WAV或伪时间戳。原point0开场如未被选作任务1素材，保留为历史素材归档，不擅自替代“请配置”。

asset.json记录：用途ID、文本/音频SHA256、音频来源及采样率、提供者/音色/语速、时间戳模型与版本、动作库/规划器版本、依赖哈希和准备状态。具体音频路径显式声明。预录素材的来源与当前实时供应商不同，并不自动覆盖重生成；用户提供的现成录音优先保留。

timestamps.json包含完整文本偏移、原音频时间轴字起点、可用的标点恢复边界及准确性说明。actions.json引用同一音频和时间轴。切点后仅执行该位置之后的动作，并校验从实际当前姿态过渡；不复用已取消的执行ID。

基础动作库继续放assets/motions，地图与采点放assets/maps，园区事实放assets/knowledge。权重、SDK、密钥和原始实验录音仍留Git外，不混进业务素材。

## 七、素材准备工具

拟定入口：python tools/prepare_assets.py；另提供--check只检查、不调用付费接口。

处理assets/audio中的每个业务录音目录：

1. 验证text.txt存在、不是空内容或“请配置”。待配置素材只报告，不朗读占位文本。
2. 读取conversation全局provider及该provider音色/语速，核实对应TTS能力。缺音频时只使用相同音色/语速，不支持或尚未确认支持时失败，不悄悄改用另一模型音色。
3. 缺音频则调用对应适配器TTS，按供应商输入上限在标点处分块，完成后统一成正式音频时间轴。
4. 有音频但缺时间戳，运行本地离线对齐。音频或文本哈希变化时把旧派生时间戳标为失效，不能直接复用。
5. 缺动作列表则基于正式文本、音频、时间戳和动作库离线规划。空动作列表可作为有明确原因的有效结果，不循环生成。
6. 校验生成内容、数值有限性、文字覆盖、时间单调性、时长、关节/速度约束及所有依赖哈希。错误保持未就绪，不伪造均匀字时间戳。
7. 原子发布该素材，输出每目录的生成/复用/待配置/失败状态和总结果。再次运行对未变化素材应复用，不重新计费。

已有音频不因切provider自动覆盖；人工预规划动作也不静默覆盖。失效依赖需报告并经明确重建选项处理。动作规划默认适配既有音频，不靠静默加前导静音改变用户提供的录音。若未来需要加静音，必须显式生成新版本并同步时间戳。

“离线生成动作”指运行任务前预先生成；当前DeepSeek规划器仍需API，本地规划器才是无云端调用。本地字级对齐此前出现过NaN，新流水线必须修复并验收这一点，不能把旧缓存换算成功当作新音频对齐已成功。

同一家实时模型与独立TTS未必支持同一音色。Qwen当前实时longanqian_v3.1、StepFun和豆包各自TTS的精确兼容性要逐一核实；这是实现验收项，不预先声称三家全部支持。同音色不支持时遵守用户确认的失败策略。豆包当前最近一次接入仍为403资源未授权，三家函数与TTS能力的真实验收须在权限可用后完成；不能把适配器写好当作三家均已实测通过。

主程序只加载已就绪素材，不在比赛途中自动合成、对齐或规划录音动作。

## 八、配置与技能

conversation/config/conversation.json拟包含：provider=qwen、endpointing.mode=cloud_auto/local_vad、VAD模型/阈值/最短语音/静音时长/最长语音、listen_denoise/listen_agc，以及共同音频参数。供应商音色、原生语速、模型和搜索能力在各provider/config。任务profile只改变业务规则、工具和引用知识，不暗中覆盖全局供应商/音色；素材工具与实时会话使用同一份解析后的声音配置。

唤醒词与检测模型归共用audio能力，允许范围和触发含义归task；不继续放doubao专用目录。实验和正式调用同一个WakeEngine，检测线程独立于云端事件循环。连续同一段讲稿的ASR上下文不因SDK分包变化而重置；任务/问答状态切换仍通过epoch隔离旧结果，防止把实验与正式不同的切段行为再复制一份。

每个task/audio/provider/skills.json只声明白名单和配置，不承载任意可执行代码。函数实现在task/skills或provider的搜索适配器，conversation统一注册、分发与记录。tour_resume在三家保持相同逻辑参数和结果，协议schema由各provider转换。搜索若走原生能力，明确标为native；不把原生搜索伪装成客户端收到的函数调用，也不同时重复启用两套搜索。

任务1通常启用查询类工具；任务2增加tour_resume。导航、关节执行和任务跳转由本地任务控制器决定，不直接暴露给模型任意调用。

developer迁移对应关系：普通对话规则/知识→任务profile与assets/knowledge；actions prompt→GuideBot/actions；tour规则/点位→task/guide及navigation/assets；robot配置→robot/config；导航配置→navigation/config或maps；ROS运行参数→runtime/config；凭据实际文件位置不变，仅保留占位模板。

## 九、迁移顺序与验收

1. 冻结当前语音快照和05导航来源，保存映射与回滚点，先不整分支覆盖。
2. 定义TaskOutcome、TaskContext、TaskAudioProfile、导航到达事件、工具协议及资产schema，用Fake会话/导航/播放器验证三个任务和单任务退出。
3. 抽离conversation共用会话/音频，建立三家独立适配器，统一唤醒实现；跑原录音回归、参考时序与窗口边界验证。
4. gesture迁actions、移动对应prompt和配置，保持原动作时序与机器人执行协议。
5. 引入05导航及必要协同修改，拆除三点讲稿耦合，增加新电梯点配置与独立任务路线。
6. 注册场景素材目录，实现增量prepare_assets，核实三家TTS/函数能力和新音频时间戳；任务1/3占位保持待配置。
7. 实现consultant/guide/elevator及TaskRunner，main切换为三任务入口，更新资源预检和日志。
8. developer拆完后移除；docs迁test/docs并更新根AGENTS和全部引用；旧入口/工作区按来源归档。含本机凭据的workspace内容只能进入Git忽略的本地归档。
9. 运行单元、假设备流程和原生离线回归，再交操作员分模块实机验收；现场移动、动作、麦克风和播放仍由Enter授权。

必须通过的用例：全流程point0→point1→point2→elevator；三种--task均不自动进入下一任务；任务1回复期间不切换；任务2只打断讲稿不打断回复；三家函数context/plan闭环一致；切点后拒绝旧计划；标点续播和动作截断；导航失败不跳任务；资源未配置时在出发前拒绝；已有素材再次准备不新增API调用。

本方案未合并分支、未修改业务代码、未调用模型API、未生成TTS、未启动真实设备。

## 十、实施补充（用户已确认）

main.py --no-motion仅禁用实时回答的LLM动作规划，不改变导航、预录动作、音频、云端回复和任务流。不得把它实现为清空gesture_backend或机器人无运动。

本机实际API鉴权文件统一放/opt/api_keys，目录755、密钥644，管理员维护、所有本机账户可读。默认读取该目录，保留环境变量和显式配置文件覆盖；凭据不入Git。共享鉴权避免每个账户重新填写密钥，但Python/模型/ROS环境仍需要安装或复用。
