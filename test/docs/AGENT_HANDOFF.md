# 2026-12-14 恢复英语正常版本，保留粤语等待提示

功能：按用户确认的回退范围，撤回为粤语回答新增的语种回调/每轮语言约束、600 毫秒等待和上一轮语种回退，以及后续 session.update 指令位置实验；恢复原问答协议。流式 ASR 继续只用于选择等待提示，保留普通话、英语、已验收的 Kiki 粤语等待提示及未知语种提示音；Kiki 不参与正式回答合成。此前粤语实验录音与报告保留，均非当前配置。

受影响链路：正式/独立 Task 1 → 原 QwenDialogue 最终转写与事实路由 → 原 response.create.instructions → longanqian_v3.1 原生回答。旁路 ConsultantWaitPrompt → 流式 Qwen-ASR → 三语等待录音保持。protocol.py 与相关协议测试已与实验前 Git 基线一致；主 Prompt 与用户已确认英语正常的 consultant-conversation-20261214-202425-f43679/prompt.md 逐字节一致。等待模块恢复到实验前的清理行为，不再把语种结果留给回答链路。重启进程后加载。

本轮验证：54 项流式语种、协议、默认配置、预连接、声纹、咨询入口与导览空闲测试通过，git diff --check 通过。Kiki yue.wav SHA256 仍为 3ed169e6f537a36d25113ba0d2e89db2945b71e553bf525cc3c1edd685ff4e69，与已验收生成记录一致。未修改依赖；命名 GuideBot 仍为 Python 3.10，缺少 sherpa_onnx；Python 3.8 和整机待测。

本轮真实云端复测：重放上述英语正常场次第 1、3 问，保留各问全部 490 / 306 帧与原间隔，输入 PCM 哈希核对一致；省略了原场次中间一轮无关发言。两问分别识别为“Where can I find the nearest Cantonese restaurant nearby?”、“Can I book a hotel nearby?”，独立 ASR 均为 en，主问答均返回英文文本与完整音频。第一问触发 en.wav，保存的提示 PCM 与现有英语提示逐字节一致；第二问较快开始回答，不触发提示。请求日志确认只有初始化 session.update，没有每轮语种约束与额外 session 指令更新。原音色和 1.2 语速不变。数据在 ~/.local/state/guidebot/experiments/qwen-english-rollback-20261214/。

复测使用原日志起止时间而非重新运行本地 VAD；未启动麦克风或机器人播放。当前 Tailscale 100.101.36.77:18765 的 /english-rollback/ 含两问与英语等待提示的播放器/时间线，页面及五条 WAV 的 HTTP 200 和下载字节一致性已验证。英语音频已提供供用户试听，现场发音、扬声器与完整任务交接仍待现场验收。

---

# 2026-12-14 Qwen Audio 文本转 Kiki 离线试验

功能：按用户授权，用此前保存的两段提问重新调用当前 Qwen Audio，再将回答文本原样交给 qwen3-tts-flash / Kiki 合成，保持与已验收等待提示相同的 1.2 倍速处理。2/2 技术链路跑通，未改正式问答链路或回退后的 Prompt。

受影响链路：原问答上传音轨 → 真实 Qwen-ASR / qwen-audio-3.1-realtime-flash → 回答转写文本 → 实验脚本 test/tools/qwen/synthesize_kiki_answers.py → Kiki → 实验 WAV / 试听对照页。没有人工改写或额外文字模型；本次不是纯文本模式、分句流式合成或整机播放。详细方法与证据见 test/experiments/reports/qwen-kiki-answer-proof.md。

本轮验证：两问输入哈希与之前复测一致、ASR 均为 yue、TTS 输入逐字等于主模型回答、输出格式/哈希及非空非静音检查通过。含下载合成耗时 3.12 / 4.20 秒，后处理 9.16 / 0.15 秒；不是在线首音延迟。命名 GuideBot 当前 Python 3.10，未改依赖；未重跑本地 VAD，而使用录制控制时序。原始数据在 ~/.local/state/guidebot/experiments/qwen-audio-kiki-proof-20261214/。当前 Tailscale 100.101.36.77:18765 的 /kiki-answer-proof/ 页面和八条音频 HTTP 200 及下载字节一致性已验证。Kiki 回答发音/数字读法/听感待用户试听验收；现场与在线流式接入仍未验证。

---

# 2026-12-14 回退应用语种优先 Prompt

功能：按用户要求撤回上一轮“应用指定回复语种优先”实验，恢复全局自动跟随规则，以及本轮“独立语音识别判断……除非访客明确要求……”的原指令措辞。主 Prompt 与 consultant-conversation-20261214-204453-a82a51/prompt.md 快照逐字节一致。

受影响链路：Task 1 全局 Prompt 和 QwenDialogue 本轮回答指令恢复至本轮实验前；保留此前流式 ASR、600 毫秒等待/回退、session.update 指令发送和已验收 Kiki 等待提示。重启问答进程后加载恢复版本。实验录音/对照页保留作证据，不视为当前配置。

验证：快照字节一致性通过；7 项回答语种协议测试通过，git diff --check 通过。本轮未调用云端或启动硬件，未重新验收实际粤语发音；该问题仍未解决。

---

# 2026-12-14 应用指定回复语种优先

功能：按用户原文更新 Task 1 全局规则：「应用提供“本轮回复语种”时，以该设置决定回答文字和语音发音，不再自行根据输入音频、转写文字或历史对话重新选择语种。未提供时，才自动跟随访客语种。」核心任务与问候/澄清处的自动跟随表述统一引用该规则。每轮不再描述“独立识别判断”，改为直接设置“本轮回复语种：粤语/英语/普通话”，要求对应文字和语音发音；粤语附加自然措辞与发音要求。

受影响链路：Task 1 全局 prompt → 原流式 ASR 语种/600 毫秒回退 → QwenDialogue 本轮指令 → session.update → response.create → 原主音色语音。未更换模型、音色、语速或等待提示素材。上一版仅修正 session 指令位置，用户已试听确认仍是普通话，本轮检验全局自动跟随规则是否冲突。

本轮复测：脚本 test/tools/qwen/replay_answer_language.py 新增 --prompt，可明确加载修改后的提示并保存快照与哈希，避免沿用旧场次 prompt。用原 consultant-conversation-20261214-204453-a82a51 两问的 852 / 356 帧按原间隔连接真实主问答和 Qwen-ASR，结果在仓库外 ~/.local/state/guidebot/experiments/qwen-yue-language-priority-20261214/。两问输入 PCM 哈希与上一版复测一致，ASR 均为 yue，服务端两次回显确认全局原文与“本轮回复语种：粤语。”；返回完整音频 5.533 / 10.667 秒。仍使用录制起止时间，不重跑本地 VAD，不启动机器人播放。用户试听认为该轮效果仍不好，已要求回退本轮 Prompt 修改。

验证：命名 GuideBot 环境 61 项相关单测通过，git diff --check 通过。本环境实际 Python 3.10、缺少 sherpa_onnx，未改依赖，Python 3.8 与整机待测。已重新确认 Tailscale 地址 100.101.36.77、端口 18765；/language-priority-retest/ 新旧回答对照页保留播放器和时间线，页面及六条音频均 HTTP 200 且下载字节与本地一致。

---

# 2026-12-14 粤语回答改用官方 session 指令并同音频复测

功能：Task 1 的最终转写、路由事实和本轮语种要求统一通过 session.update.session.instructions 发送，再顺序发送 response.create；不再依赖该事件中未被官方列出的 response.instructions。最终转写失败的重说提示也使用同一发送方法。保留初始基础提示，下一轮从基础提示重新构造，避免上一轮问题和事实累积。

受影响链路：正式/独立 Task 1 → QwenDialogue._answer_final_asr → 流式 ASR 语种和事实路由 → session.update.instructions → response.create → 原主音色语音。保留 600 毫秒等待、主音色 longanqian_v3.1、1.2 倍速和 Kiki 等待提示。用户已授权把刚才录音上传真实云端复测，未启动现场收音或机器人播放。

本轮真实云端复测：source 为 consultant-conversation-20261214-204453-a82a51；结果在仓库外 ~/.local/state/guidebot/experiments/qwen-yue-session-instructions-20261214-replay/。完整复放两问的 852 / 356 帧，保留原上传间隔；question PCM 哈希与原音轨逐帧拼接完全一致。两轮独立 ASR 均判为 yue，未额外等待；两次服务端 session.updated 均回显了包含粤语发音要求的本轮指令，然后返回完整语音（5.533 / 10.4 秒）。回答转写仍接近原回答，用户试听确认仍是普通话；该版不能作为粤语发音验收通过。

环境限制：当前命名 GuideBot 为 Python 3.10 且缺少 sherpa_onnx，本轮不改依赖，离线复测直接使用原日志的语音起止/ASR 提交时刻，语种结果仍来自真实 Qwen-ASR，不重跑本地 VAD。复测脚本 test/tools/qwen/replay_answer_language.py 不连接任何硬件。Python 3.8 和整机待验证。

验证：先修改回归断言，确认旧代码因 response.create 内携带 instructions 失败，再修复发送位置。61 项相关语种、流式上传、协议、默认设置、预连接、声纹、咨询入口和导览空闲测试通过；扩大到 69 项时，68 通过，另 1 项导览主题过渡夹具因 assets/audio/guide_resume_transition/amenities.wav 缺失失败，该素材与函数未在本轮改动。git diff --check 通过。Tailscale 当前地址 100.101.36.77，端口 18765；/session-update-retest/ 的播放器/时间线页面及六条问答音频 HTTP 200 已验证。该页面保留原场次与本轮云端回答对照，不是现场声学录音。

---

# 2026-12-14 Task 1 ASR 语种约束回答

功能：Task 1 在最终转写与应用侧查询完成后、response.create 之前，读取当前流式 ASR 的语种结果，按普通话、英语、粤语加入本轮回答语言约束。粤语明确要求自然粤语措辞和粤语发音；访客明确指定其他语言仍优先。结果未返回时额外等待最多 600 毫秒，超时/失败沿用上一轮已确认语种；首轮未知时不强加语种。等待超时不会取消 ASR；等待提示播出后也保留结果，直至回答开始或轮次结束。

受影响链路：正式 Task 1 / tools/task1:consultant/test_conversation.py → QwenM260CSession 持有 ConsultantWaitPrompt → 流式 Qwen-ASR 语种 → QwenDialogue._answer_final_asr → 本轮 response.create.instructions → 原 Qwen Audio Realtime 语音。保留主问答音色 longanqian_v3.1、现有语速与 Kiki 粤语等待提示。日志 client.qwen.answer_language_ready 记录 current/previous/unknown、是否超时及额外等待时长；qwen.answer_language 绑定本轮 item_id 与实际发送的语言约束。这是输入语言与请求约束，不能视为模型返回的输出语言标签。

已有验收：用户已接受 Kiki 等待提示，旧版备份已删除；旧场次最终回答的转写虽包含粤语词，用户确认实际发音为普通话，不能据转写宣称粤语输出通过。本轮验证：先新增回归确认旧链路缺少语种传递，再在命名 GuideBot 环境运行 61 项回答语种、流式上传、Qwen 协议、默认配置、预连接、声纹、独立咨询与导览空闲测试，全通过。覆盖最终 response.create 语种注入、识别晚到、超时后保留任务、上一轮回退、三语切换、提示音先播不丢结果。git diff --check 通过。该环境实际 Python 3.10，未改依赖；Python 3.8 待验证。本轮未调用云端或启动收音/播放，实际粤语发音与现场延迟待用户 Enter 启动后复测。

---

# 2026-12-14 Kiki 粤语等待提示

功能：用户指出旧粤语读音不正确后，按要求调用 qwen3-tts-flash 的 Kiki 音色生成「請等陣，我幫您上網查一查。」。原生合成后经 librosa 保持音高加速到 1.2 倍，转为 16 kHz 单声道 PCM16，时长 1.867 秒。生成参数、请求 ID 与哈希保存在 assets/audio/consultant_wait/yue.provenance.json；原始 Kiki 合成保存在仓库外 ~/.local/state/guidebot/tts/kiki-wait/；用户试听接受后，旧粤语录音备份 previous-yue.wav 已删除。

受影响链路：Task 1 等待提示语种 yue → assets/audio/consultant_wait/yue.wav → 现有播放器。新音色为 Kiki，区别于主问答 longanqian_v3.1；未修改主问答音色或语速配置。真实云端生成成功，WAV 格式通过校验；通过当前 Tailscale 地址 100.101.36.77:18765 验证试听页与新音频 HTTP 200、下载字节与运行资产完全一致。用户已试听接受 Kiki 版；未启动机器人播放，整机播放待现场验证。

---

# 2026-12-14 Task 1 语种判断流式上传

功能：Task 1 开放问答时预连接 Qwen-ASR-Realtime；本地检测到开口后携带 500 毫秒前置缓存持续上传，判停后提交，以最终 language 与粤语词判断选择等待提示。仍按原判停时间计算三秒等待，结果未及时到达时使用 tone.wav。回答开始、重新提问、会话关闭会取消旧识别，上传队列有界，连接失败不阻塞主问答。

受影响链路：正式 Task 1 / 单点咨询入口 → QwenM260CSession → ConsultantWaitPrompt → LanguageStream → qwen3-asr-flash-realtime → 普通话/英语/粤语等待录音或提示音。主 Qwen 问答音频上传与手动 Enter 启动方式沿用现有链路。

本轮使用命名 GuideBot 环境运行 17 项流式语种、Qwen 协议和预连接测试，全通过；替身验证预连接、判停前上传、音频顺序完整、粤语结果、连续提问清理、回答取消与网络失败回退。git diff --check 通过。当前该环境实际为 Python 3.10，未改动依赖；项目要求的 Python 3.8 环境验证待补。未启动真实收音、播放或云 API，现场识别延迟与语种准确率待用户 Enter 启动验收，不能将替身测试视为云端或实机验收。

---

# 2026-12-14 Task 1 实时查询

Qwen 咨询在本地判停后等最终转写，由应用路由珠海香洲天气和本机北京时间，再交给 Qwen 口播。高德附近商户和园区出发的驾车时长使用 AMAP_API_KEY。缺少高德密钥、接口超时或查询失败时，适用的问题回到 Qwen 原生搜索。应用侧查询等待上限 4 秒。该咨询模式使用手动提交，声纹注册依赖自动判停。

53 项相关单测及 Task 1 资源预检通过。珠海香洲今天和明天的天气已实查，天气失败回退已验证。现场音频回放确认最终转写、结构化查询和 Qwen 语音出答连通。高德使用模拟回包验证，实际服务与整机问答待测。

---

# 2026-12-14 Task 1 提问提示和首轮唤醒保护

沙盘合并录音和正式 Task 1 使用的沙盘讲解录音均在末尾加上「现在，请您向我提问。」。尾句用原素材的 Qwen 音色与语速生成，沿用已有动作计划。新增尾句时间戳按波形估计。正式 Task 1 的咨询会话在首个成功语音回答播完后启用切换任务的唤醒检测。

录音拼接、素材校验、录音交接和比赛任务相关的 27 项单测通过。现场播放和唤醒切换待验证。

---

# 2026-12-14 站定后恢复导航

正式 main.py 在初始待机和站间交接时保存位姿检查点，停用站定里程计监测门槛。恢复时用保存的位姿作为 AMCL 初值，并等待新扫描、定位和代价地图。站定期间的累计位移、转角和历史里程计失联状态不再触发任务退出。

49 项站定交接、导航初始化和比赛任务单测通过。Point 1 问答结束后前往 Point 2 的实机交接待复测。

---

# 2026-12-14 导航受阻就地交接

正式 Task 和逐点测试共用的 Tour 05 在已下发导航目标后检测连续阻塞或平移停滞。满 10 秒时停稳，尝试按录点朝向原地转向，然后交接下一步。平移累计超过 0.1 米会重置无平移计时。Nav2 提前中止时停车等到该窗口结束。转向受阻或超时后在当前朝向交接。停位、朝向误差和原因写入导航状态日志。

39 项导航初始化和比赛任务测试通过。连续 10 秒触发、守卫转向和交接待实机验证。

---

# 2026-12-14 普通起步取消扫描匹配率门槛

正式任务和逐点工具共用的 Tour 05 普通起步流程直接进入路径预检。起步仍先确认停稳，按需刷新代价地图，行走由实时速度守卫监控。导航初始化和到站检查继续按原流程执行。

---

# 2026-12-14 正式任务诊断日志

新会话在各导航段保存 navigation-status.jsonl，记录阶段、目标、恢复动作、巡航限速和错误。Qwen 语音事件日志记录同一回复超过或等于 500 毫秒的到包间隔及可用的 WebSocket RTT。task-events.jsonl 记录导航、对齐和音频资源的清理进度及错误。后台清理测试显式等待线程结束并断言导航关闭。65 项相关单测通过，正式任务实机日志待验证。

---

# 2026-12-14 巡航速度上限

逐点导航和正式任务使用同一个 Tour 05 执行器。执行器转发守卫速度指令的平移上限及发送给 MPPI 的会话级 /speed_limit 统一为 0.8 m/s，新会话生效。执行器输出与 MPPI 默认值检查通过，17 项比赛任务单测通过。实机巡航待验证。

---

# 2026-12-13 正式 Task 2 本地续讲

main.py 的正式 Task 2 在 Qwen 与默认 hybrid 配置下，使用与单点语音工具相同的本地续讲会话。打断时从企业墙切点表锁定位置，Qwen 根据已讲内容和续讲首句回答并过渡，播放器从锁定位置恢复讲稿与手势。未给出过渡时走已有本地录音兜底。legacy 配置继续使用工具调用路径。

比赛任务、Qwen 会话、续讲规划和录音资产共 42 项专项测试通过。正式入口的现场导航、收音与续播待实测。

---

# 2026-12-13 Point 2 缩短续讲回退

在企业墙的产业方向与党群服务长句中补充五个有录音停顿的分句切点。单点语音工具仍将选定首句发给 Qwen，并给党群服务分句补足主语。切点表也供正式 Task 2 的 hybrid 续讲读取。

用 212644 实机日志中三处打断位置回放选点，回退时长分别从 7.41、19.71、11.53 秒降到 3.12、2.47、6.23 秒。12 项续讲与录音资产单测通过。新增切点的现场听感待验证。

---

# 2026-12-13 Point 2 本地续讲试用

单点语音入口 `python 'tools/task2:guide/test_conversation.py' --point 2 --local-resume` 按 Enter 启动。唤醒打断时按企业墙已验收切点锁定续讲位置，体系总览的指代句回退到总述。真实 Qwen 会话收到现场状态、已讲内容和锁定首句，回复播完后经现有播放与过渡兜底恢复录音。

已核对入口启动提示、本机测试会话构造、五个模拟播放位置的切点与会话提示，以及 git diff --check。现场唤醒、收音、播放和续讲待验证。

---

# 2026-12-13 Task 2 回复拒绝处理

正式 Task 2 和语音工具将 Qwen 因游客正在说话而拒绝 response.create 的事件记为非致命。M260C 继续按当前状态等待云端事件。无后续回复的离线回放触发原有兜底过渡与续讲路径。16 项 Qwen 专项测试通过。用同一录音片段模拟两段发言，在真实 Qwen 连接上复现该拒绝后，同一 WebSocket 继续提交第二段并完整返回语音回复。G1 现场收音、播放与续讲待验证。

---

# 2026-12-13 接入 adab25c 的 Qwen 问答

正式 Task 1 在沙盘讲解结束后开放问答，Task 2 到企业墙后可打断提问。正式入口和单点语音工具通过 M260C 与 Qwen 会话使用 adab25c 的提示词、工具和问答规则。游客说完约三秒仍在等回复音频时，由本地扬声器播放 consultant_wait 录音。Task 2 使用云端版本的续讲与超时行为。

等待提示代码和 WAV 已逐字节比对，比赛资源预检通过。全量 893 项中 892 项通过，历史采题夹具仍按旧提示词逐字校验。历史工具回包冲突的离线回归确认，云端基线会传递 response.create 错误。现场提示播放和 G1 收音待验证。

---

# 2026-12-13 企业墙 AEC 唤醒对照

运行 `python 'tools/task2:guide/test_tour_wake.py' --point 2 --mode aec-resume`，按 Enter 启动。播放时再按 Enter 标记喊词。命中后等待扬声器停播确认，从确认时间起等一秒，再从最近的续讲切点启动讲稿，由现有前端重置 AEC。改用 `--mode aec-mark` 可持续播报并在终端报告识别命中。

两个模式复用 M260C、LocalVQE 和 SeACo，保存分阶段音轨与事件日志。8 项唤醒与 AEC 单测、两个命令的启动提示检查通过。真实麦克风打断和扬声器续播待现场验证。

---

# 2026-12-13 恢复 ae3c9ea 续讲供测试

正式 Task 2 和单点语音测试恢复 ae3c9ea 的 Qwen 续讲提示词、工具定义和过渡处理。M260C 在 Qwen 回复播完后检查过渡句，必要时播放本地主题过渡，再从已确认切点播放企业墙录音。AEC 使用零参考补偿。

比赛资源预检、单点测试入口检查、46 项专项单测和差异检查通过。现场语音与 AEC 待测。

---

# 2026-12-13 Task 2 AEC 参考时序排查

正式 Task 2 和单点语音测试使用零参考补偿。播放线程以 PlayStream 调用开始时间标记参考，设备实际出声时间尚未测得。

离线回放发现首次打断前已有约 194 毫秒滞后，续讲后约 206–216 毫秒。两次录音的首播和续播都在约 16–21 毫秒内提交两块各 200 毫秒的音频。采音时间轴差为几十毫秒量级。G1 播放端何时开始消费首块仍待现场测量。15 项 AEC、前端和常驻资源单测通过。

---

# 2026-12-13 Task 2 恢复原续讲逻辑供测试

正式 Task 2 与单点语音工具恢复接入 kwx 前的 Qwen 导览提示词、工具定义及答完接回讲稿的逻辑。两入口共用 FunctionResumeMixin 和 M260C，通过现有企业墙素材继续播放。资源预检与专项单测通过，G1 现场 AEC 对照待测。

---

# 2026-12-13 Task 1 沙盘播报结束归位

Task 1 的 point1 沙盘录音播完后，经共享手势服务取消剩余播报动作并调度 B_Neutral_Rest，进入问答收听姿态。21 项录音交接和比赛流程单测通过，实际归位待 G1 验证。

---

# 2026-12-13 建图监看

运行 record_map.py 时，可以保留已有的浏览器 RViz。停止旧定位容器后按 Enter 开始只读 SLAM，浏览器查看同一 ROS 域的 /map 和 /scan。支持 X11 的终端也可用 --rviz 打开建图视图。

本轮 18 项导航工具与浏览器监控单测通过，并复测旧定位运行时的新提示。实时地图显示待现场建图验证。

---

# 2026-12-13 Task 2 重说时复用 Qwen

Task 2 等待超时并触发重说时，若云端尚未报告语音起止、提交或响应创建，且会话没有待处理回复，则保留当前 Qwen 连接。本地重置导览问答状态，播放提示后重新开放收音。若云端已进入旧轮次，继续使用原有换线流程。Qwen smart_turn_v2 会忽略清空输入缓冲指令。

本轮 302 项语音单测通过，覆盖复用和换线分支。真机重说与云端新发言的联调待验证。

---

# 2026-12-13 kwx 录音、提示词与续讲接入

正式 Task 1 在 point0 播放 13.41 秒欢迎词，在 point1 播放 182.95 秒沙盘讲解后开放问答。两段均来自 ae3c9ea 的 Qwen 1.1 倍速录音。现有流程经 TaskRuntime 和 AssetStore 加载分段素材，通过 G1 扬声器和固定动作调度播放。沙盘首个动作的入场过渡从 0.85 秒调为 0.82 秒，保留原关键帧锚点。

正式 Task 2 播放 9.36 秒离站词，到 point2 播放 194.99 秒企业墙录音。通过 Qwen 工具回包生成续讲过渡，识别不到过渡时由 M260C 播放主题或通用录音。Task 1 和 Task 2 使用 ae3c9ea 的对应提示词。两段重说提示使用同一 Qwen 音色以 1.1 倍速重录。

本轮核对两段 PCM 拼接与云端一致，沙盘和企业墙分别保留 77 和 65 个动作。资源预检、26 项专项测试和差异检查通过。全量 892 项中 891 项通过，历史采题夹具的逐字引用检查仍对应旧提示词。云端两站有独立真机试播记录，本机拆分版与续讲联调待验证。

---

# 2026-12-13 Task 2 问答期间的 Qwen 回复冲突

Task 2 问答期间，如果新发言和 tour_resume 工具回包后的回复请求重叠，继续收听。若云端拒绝创建回复，Qwen 协议适配器将这条特定错误通知 M260C 语音循环，恢复收音并保留现有超时重说流程。终端显示“检测到新发言，继续收听”。

本轮通过 301 项语音单测，其中包括按现场事件顺序回放工具回包、新语音开始、云端拒绝及新语音提交的回归测试。真实 Qwen 和 G1 麦克风联调待验证。

---

# 2026-12-12 正式导航 RViz

从支持 X11 的终端运行 main.py，出发准备通过并进入导航后自动打开 RViz。到站站稳并交还导航控制后关闭窗口。取消或故障也清理本段窗口。终端提示开关状态和 RViz 日志位置。无图形环境时继续导航。选择预录初始点可直接启动，手动初始定位仍需先打开 RViz。

正式任务的 Navigator 从 05 导航状态收到当前路段的 navigating 和 arrived，调用既有 Docker RViz 查看器脚本，通过 X11 显示 ROS 42 域的导航数据。每段只关闭自己启动的查看器。

本轮通过 59 项导航初始化、出发准备、到站交接、RViz 和比赛流程单测，以及 Bash 语法和 git diff 检查。真实 X11 窗口弹出和关闭待实机验证。

---

# 2026-12-12 比赛播报和问答交接

Task 1 启动时完成一次真实 Qwen 会话初始化验证并关闭探测连接。开场唤醒后在 point0 播放 14.52 秒欢迎词并准备前往 point1。到站后播放 193.78 秒沙盘讲解，末尾约 8 秒启动问答预连接。播完才开放收听，收听中的“小波小波”结束问答。

Task 2 接手后通过 G1 扬声器播放 1.0 倍速合成的 9.36 秒企业展示墙离站提示，同时准备前往 point2。行进期间后台准备 Qwen，到站后开放企业墙讲解、打断和续讲。Task 3 随后前往电梯。

离站录音更新后已重新生成时间戳和动作排程。资源校验、录音字节比对及 20 项任务与音频单测通过。实机播放和导航交接待验证。

三个新录音通过 prepare_assets.py 校验。切分后两段 PCM 拼接逐字节等于源录音，77 个固定动作全部保留。真实 Qwen 启动探测、889 项单测、整场资源预检和 git diff --check 通过。现场播报、导航与收听交接时延待实机验证。

---

# 2026-12-12 出发未知区域门槛

正式任务与试走工具共用的 tour_motion05 出发判定移除 8% 未知区域门槛。日志仍记录未知区域比例。出发判定继续检查有效点数、匹配分数、内点率和轮廓净空。

GuideBot 环境下已验证 19% 未知比例可通过，且低匹配质量或轮廓相交仍会被拒绝。实机待验证。

---

# 2026-12-12 G1 Nav2 轮廓调整

比赛导航和两套预览配置的全局、局部代价地图统一使用前 0.30 m、后 0.20 m、左右各 0.35 m 的轮廓。导航栈启动加载 YAML 后，代价地图和控制器使用新的轮廓。

GuideBot 环境下导航配置单测与六处 YAML 轮廓解析校验通过。待实机确认加载与通行效果。

---

# 2026-12-12 Task 2 问答超时重说

正式 Task 2 和单点真实 Qwen 测试中，首次问答超时且未收到回复音频时，播出本地 guide_retry 录音并重新收听。每次打断最多提示一次。重试用尽后由原有续讲流程处理。

M260C 超时后结束当前问答连接，Qwen 导览重置当轮控制状态并通过 G1 扬声器播提示。提示播完后用新的问答连接开启采音。提示录音来自 bcae1ca 的 guide_retry 资产。

本轮 889 项单测、Task 2 资源预检和 git diff --check 通过，已核对提示录音格式。真机提示、二次收音及续讲待验证。

---

# 2026-12-12 Task 2 无效语音轮次补答

正式导览与单点真实 Qwen 测试在同一轮收到 turn_invalid 和非空最终转写时，请求一次语音补答。Qwen 适配器将转写提交至当前会话，M260C 将补答关联到导览问答轮次，进入原有播放与续讲链路。

本轮 33 项 Qwen、导览和预连接相关测试及 git diff --check 通过。真实云端 turn_invalid 补答与续讲待实机验证。

---

# 2026-12-12 Task 1 无效语音轮次补答

同一轮收到 Qwen 的 turn_invalid 和非空最终转写时，直接使用转写补答，去掉语言关键词和长度筛选。Qwen 协议适配器在当前会话发送 conversation.item.create 和 response.create，请求文本与语音，现有问答链路接收并播放语音回复。

本轮 26 项相关单测及 git diff --check 通过。覆盖英文和短转写、事件顺序、重复事件、空转写及已提交轮次。真实 Qwen 语音补答待实机验证。

---

# 2026-12-11 Task 2 Qwen 后台预连接与换线

正式 Task 2 和单点真实问答入口在启动时后台连接 Qwen，采音和本地导览并行启动。空闲会话每 120 秒准备替换连接，新会话就绪后关闭旧连接。唤醒优先使用已准备好的会话，整轮问答期间保留该连接。没有可用连接时最多等待 7 秒，超时播放本地提示并恢复讲解。

入口经 QwenTourSession 调用 QwenPreconnection 管理 WebSocket。唤醒后更新当前点位和续讲上下文，再启用问答采音。结束本轮后后台补建连接。日志记录建连尝试、失败、就绪、会话取用及首帧上传。

889 项单元测试、Task 2 资源预检和 git diff --check 通过。新增离线覆盖后台连接等待超时、换线失败保留旧连接、用完补连与连接清理。实机跨 120 秒及真实 Qwen 往返待验证。

---

# 2026-12-11 Task 1 声纹按成功问答注册

正式 Task 1 和独立问答工具自动按成功的语音问答计轮。第三轮开始播报时后台注册。首次失败或到第四轮开播仍未就绪时重试一次。旧的本地音量、时长、静音比例和削波筛选已移除。

Qwen 主会话收集已上传 PCM，关联提交、回复音频和完成事件。后台经临时存储创建 Qwen 声纹候选会话。注册和历史同步完成后，在播放排空且当前样本确认成功时切换。

本轮 887 项单元测试（含 15 项声纹与独立入口专项测试）、main.py --check 和 git diff --check 通过。此前真机日志验证了旧版链路的注册、切换及第四轮应答。更新后的真机采播与实际云端注册待验证。

---

# 2026-12-11 Task 2 单点语音测试入口

运行 tools/task2:guide/test_conversation.py 后可选 point1 或 point2，再按 Enter 启动。选中的讲稿支持语音打断、真实 Qwen 问答及续讲，测试只启用语音设备。

入口复用 test_tour_wake.py 的真实模式及诊断记录。选定点位后读取离线讲稿，M260C、AEC 和本地唤醒负责打断，真实 Qwen 会话处理问答与续讲，日志和音频输出到终端列出的实验目录。

本轮验证两个点位均可选、选点后可取消，帮助输出正常，8 项导览唤醒和 AEC 回归测试通过。实机麦克风、扬声器和真实 Qwen 往返待验收。

---

# 2026-12-11 Task 2 AEC 仅在导览词播放时运行

Task 2 实际播放导览词时，M260C 用扬声器参考对麦克风音频做 AEC，供播放中的打断识别使用。暂停、播完、问答录音、等待回复及回复播放期间跳过 AEC。恢复播放导览词后重新进入 AEC 处理。

导览会话按播放 ID 识别导览词。M260C 采集前端仅在导览词有有效播放令牌时运行 AEC。问答采音按配置经过 DPDFNet 降噪和 AGC，再进入 Qwen 上传链路。

本轮 GuideBot 环境下 889 项单测通过，覆盖有效播放、问答及恢复播放。main.py --check 和 git diff --check 通过。实机播放和录音待验证。

---

# 2026-12-11 新地图启动提示

录图工具保存后打印实际地图名对应的导航启动命令。启动脚本收到无效地图名时列出当前 maps 目录中的可用地图。当前 maps 指向 assets/maps/current，地图名为 competition。

启动脚本使用地图名选择 YAML。已复测旧地图名被拒绝并列出 competition，bash 语法检查和 13 项导航工具单测通过。新地图的实机启动待验证。

---

# 2026-12-11 全链路并行唤醒复核

功能：所有共用 ASRWakeDetector 的入口对同一音频窗口并行运行 SeACo 和 Silero。阈值 0.10，最短人声 150 ms。两路均通过才触发。任务一开场使用单次“小波”，问答退出和导览打断按各阶段原有唤醒词配置。

受影响链路：M260C 各采音模式及实验监听 → 共用 ASRWakeDetector → 本地 SeACo 与 Silero（路径由 GUIDEBOT_VAD_MODEL 或默认本地模型目录决定）→ 唤醒结果及 VAD 拒绝日志。语音会话初始化时预热 VAD。

验证：888 项单测及 main.py --check、git diff --check 通过。实际模型离线复测任务一开场录音和六次播放中真人唤醒均通过。此前 43 窗并行回放提供吞吐基线。实机全负载和长期误唤醒率待验收。

---

# 2026-12-11 导览播放唤醒采集

功能：采集工具的 --detect-wake 使用导览唤醒词和 SeACo 默认识别参数。显式调用实时识别时不再读取已移除的类属性。第一次 Enter 启动播放和录音，后续 Enter 标记说唤醒词的时间。

受影响链路：collect_wake_during_tour.py → LiveWakeMonitor → 本地 LocalVQE AEC 和 SeACo → WAV 和标记日志。

验证：首次尝试在打开采音设备前停止。GuideBot 环境 7 项采集相关单测通过，真实本地 SeACo 和 LocalVQE 初始化及关闭通过。待现场重新按 Enter 采集。

---

# 2026-12-11 停车后固定朝向

功能：main.py 和默认逐点工具进入目标 0.85 米范围保持 0.3 秒或收到 Nav2 成功后结束行走，按点位录制的 yaw 原地对齐，随后确认站稳再交接。关闭观众检测和 audience_yaw 兜底。

受影响链路：Navigator → IntegratedNavigator（crowd off）→ 导航 worker → 转向守卫与到站确认。到站状态记录目标朝向和转向结果。

验证：170 项导航单测、main.py --check 和 git diff --check 通过。实机待现场 Enter 验收。

---

# 2026-12-11 恢复云端到站方案

功能：main.py 和逐点工具默认沿用云端 main fba2746 的到站流程。进入 0.85 米范围保持 0.3 秒或 Nav2 返回成功后停车，随后面向观众，观众方向不可用时使用 audience_yaw，最后确认站稳和 AMCL 稳定。

受影响链路：主流程及逐点工具 → Navigator 默认选项 → 导航 runner 的观众朝向及到站分支。逐点工具可显式指定 --nav2-arrival 进入本地末段对位试验。

验证：170 项导航单测、main.py --check 和 git diff --check 通过。实机到站待现场 Enter 验收。

---

# 2026-12-11 到站后取消补位

功能：正式 main.py 与默认逐点工具在末段停车后只允许按需原地转向。最终位置或朝向超出容差时，保持停车并报告误差。

受影响链路：Nav2 末段停车 → 稳定位姿确认 → 受保护的原地转向 → 到站验收。移除到站验收失败时重新提交 Nav2 目标的分支。

验证：导航单测、入口预检与差异检查通过。实机停车及转向待现场 Enter 验收。

---

# 2026-12-11 point2 与 point3 末段对位

功能：正式 main.py 和默认逐点工具进入目标 0.55 米范围后抑制瞬时前进与纯转向交替。进到 0.15 米或 Nav2 返回成功后，停车确认稳定，再由独立受保护的转向通道对齐录点朝向。站稳后复核误差，位置容差 0.15 米，朝向容差 0.2 弧度。最多一次补位。末段对位以 20 秒为预算，未收敛时停车并报错。

受影响链路：Navigator → Nav2 worker → 行驶速度守卫和独立转向守卫 → 速度桥 → 里程计和 AMCL 稳定确认。末段日志 terminal_velocity_history.jsonl 记录守卫最近一次报告的原始请求、守卫输出和送往速度桥的指令。导航状态记录末段尝试次数和位姿误差。

验证：170 项导航回归通过。实机仍需人工 Enter 复测 point2 与 point3 的指令切换、对位耗时及停稳精度。

---

# 2026-12-11 G1 轮廓与静态地图拒绝提示

功能：G1 本体轮廓为前 25 cm、后 20 cm、左右各 30 cm。沿用每边 3 cm 的余量。静态地图轮廓重叠导致出发受阻时，主流程与逐点工具显示具体原因。

受影响链路：Nav2 全局及局部代价地图 → 静态地图逐格求交与出发状态 → 导航事件 → 终端和主流程日志。

验证：170 项导航单测、main.py --check、合成栅格前后不对称检查和 git diff --check 通过。常驻 Nav2 需重启加载新配置，现场避障及出发提示待 Enter 复测。

---

# 2026-12-11 正式导航使用录点朝向

功能：正式 main.py 与逐点工具均以点位录制的 yaw 为到站朝向，由 Nav2 判定到达。取消站点的观众转向和 audience_yaw 兜底。

受影响链路：Navigator → IntegratedNavigator → Nav2 worker。预热、重规划和恢复发送目标时保留点位 yaw。路径接近角只用于路径相关计算。到站日志记录目标 yaw、估计 yaw 和偏差。

验证：Nav2 试验模式已有离线入口检查。此次 170 项导航单测、main.py --check、worker 语法检查与 git diff --check 通过。正式流程与逐点工具的实际停位朝向仍待人工 Enter 验收。

---

# 2026-12-11 修复 Nav2 到达试验启动

功能：逐点工具的 --nav2-arrival 模式可通过导航 runner 参数校验，并自动关闭观众转向。现场按 Enter 后，试验以 Nav2 SUCCEEDED 判定到达。

受影响链路：test_route.py → IntegratedNavigator → tour_integrated_05.py 参数校验 → 导航运行时。route-hf052wpj 的 navigation.log 记录了原参数冲突，进程在启动导航前退出。

验证：离线运行实际 runner 入口，在导航运行时调用处拦截，确认试验模式和正式参数均通过校验，单独指定 --crowd off 仍被拒绝。15 项导航相关单测和 git diff --check 通过。实机到达与日志采集待现场 Enter 复测。

---

# 2026-12-11 独立 Nav2 到达试验

功能：使用 GuideBot 环境运行 tools/navigation/test_route.py --nav2-arrival。每次人工 Enter 前往下一站，只认 Nav2 NavigateToPose SUCCEEDED。保留原 Nav2 目标容差与速度保护。关闭提前半径取消、近站几何替代到达、观众转向和额外到站位姿确认。可按原工具参数 --already-at-point0 跳过前往 point0。

受影响链路：逐点工具 → Navigator → IntegratedNavigator → Nav2 worker → 每轮工具目录的 arrivals.jsonl 与 navigation.log。到达记录包括 Nav2 成功时刻、目标和估计位姿、位置与朝向误差。

验证：15 项导航相关单测、入口帮助、语法和差异检查通过。实机需现场确认点位后逐站按 Enter，暂无本模式实机日志。

---

# 2026-12-11 point1 提前预热与 Nav2 恢复计时

功能：point1 播到“以上是香洲创港中心的整体规划与配套情况。”句首开始预热。完整录音触发于 200.212 秒，距录音结束约 8.082 秒。快速模式保留两句收尾词，触发于 2.665 秒，剩余约 7.423 秒。

受影响链路：导览播放进度 → 出发标记 → Navigator → 常驻 Nav2 恢复。navigation_resume_history.jsonl 按恢复请求编号记录传感器、定位、AMCL 稳定、导航激活、代价地图和位姿快照各阶段的起止、耗时与错误。

验证：用正式录音时间戳和实际裁切文件核对触发时间，19 项相关单测、快速模式入口预检和 git diff --check 通过。实机恢复耗时和出发等待待人工 Enter 复测。

---

# 2026-12-11 Qwen point1 问答预连接

功能：Qwen 模式下，point0 通过本地 M260C 唤醒，仍需最终 Enter 才接受唤醒词。欢迎词前后台准备 point1 首轮问答，到站才启动问答采音，提示音播完后开放麦克风上传。启用混合判停时，首轮会话就绪后后台初始化 smart_turn_v2 候选，回答播完后同步历史再切换。候选仍在准备时沿用首轮会话，下次回答结束再尝试切换。

受影响链路：任务一入口 → TaskConversation → 本地唤醒和预连接线程 → Qwen WebSocket → 到站采音及提示音门 → server_vad 首帧上传 → 语义判停候选交接。准备随任务取消，后台候选随主会话清理。声纹候选继续由合格样本触发。

验证：GuideBot 环境 888 项单测通过，main.py --check 与 git diff --check 通过。6 秒握手覆盖仍是按上一场实测时序的推算。实机待验证欢迎词到点、提示音后首帧、首轮回答后会话切换及历史同步。

---

# 2026-12-11 task2 快速导览

功能：main.py --fast 在 task2 播放精简录音。point1 保留首句和触发下一段导航预热的收尾句，point2 保留首句。

受影响链路：launcher → TaskConversation.guide → 按已验收切点生成会话录音 → 播放、续播和固定动作。片段内完整动作随音频重定位。预热标记按裁切后的时间轴触发。

验证：已使用真实素材生成并校验两站片段、动作和续播缓存。point1 约 6.20 秒，预热标记位于 2.665 秒。point2 约 6.54 秒。入口预检和 22 项相关单测通过。扬声器播放和实机导航交接待人工 Enter 验收。

---

# 2026-12-11 point1 重复动作交接退出

功能：同一次讲稿若已在尾部收到动作交接确认并完成上肢释放，播报结束时复用该确认，再提交出发。提前释放失败仍上报。

受影响链路：FunctionResumeMixin 等待上肢释放线程并记录对应播放 ID，TourSession 在播报结束时按 ID 复用确认。foxy-fo0vrtkf 在 7640.449 收到首次确认，原生归位及降权完成。7643.287 收到第二次交接输入后动作服务报错，上层等待 10 秒退出，point2 出发未提交。

验证：已核对现场任务、动作和原生日志。本轮 22 项相关单测和 git diff --check 通过。待人工 Enter 实机复测 point1 到 point2。

---

# 2026-12-11 归位短时腿速超限恢复

功能：上肢归位期间腿部关节速度连续 100 ms 达到或超过 0.12 rad/s 才保持当前上肢命令；低于阈值即清除超限计时，同一帧重复读取不增加窗口跨度，连续 100 ms 低于阈值后继续归位。累计暂停达到 3 秒仍会报错退出。底层反馈、急停和跟踪误差仍可中止归位。

受影响链路：固定播报尾部释放请求 → motion_library_server 归位 → 半秒降权 → 上层确认释放 → 导航提交。暂停期间冻结归位轨迹时钟，尚未完成释放时底盘不放行。

验证：foxy-1f89qk2n 原生现场记录显示 0.137 rad/s 触发旧保护。本轮默认原生程序编译通过，6 项 CTest 通过。短时超限后恢复及持续超限退出待人工实机验收。

---

# 2026-12-11 导览出发预热与固定动作加载

功能：固定播报期间预热下一段导航并预检路径，预热 worker 滚动累计站稳和连续 0.5 秒 AMCL 估计。固定收尾达到最后动作截止点后开始释放上肢，归位后按 50×10ms 降权。播报结束且上肢释放后提交出发。速度桥只有在定位仍稳定、路径复核通过及正式授权后放行。旧预热出发分支的扫描匹配与几何恢复重试已移除。

受影响链路：TaskConversation / FunctionResumeMixin → Navigator → Nav2 05 预热、路径检查及速度桥。原生 motion_library_server 完成归位和降权。到站桥静默后，导航待机保存、上肢接管、下一段离线动作表加载同时开始。动作服务加载时验证已注册动作及相对时窗，开播绑定音频起点，摘要后台批量写入。point1 提示音表有 0 项，point2 有 65 项。3 秒为动作受理异常超时，1 秒为正常加载目标。

长等待排查：预热出发提交后，AMCL 不稳定最多等 3 秒就报错。预检路径仍有效时直接复用，路径失效时单次规划，接受和结果各有 3 秒上限。启动阶段仍有重建代价地图 12 秒、导航就绪 15 秒、转向守卫就绪 5 秒等上限。到达稳定确认最多 30 秒，导航常驻转换 RPC 最长 75 秒，导航起步前对齐代码传入 120 秒。上肢接管及释放的异常等待上限分别 15 秒和 30 秒。没有进入预热分支时，旧通用入口仍可能走几何恢复及默认 120 秒的堵路重试。

验证：已有现场基线见下节。本轮 GuideBot 环境 888 项单测通过，随后导览收尾调整复测 30 项通过。main.py --check、git diff --check 通过。默认原生 motion_library_server 构建成功，6 项 CTest 通过。point2 真实离线素材通过本地动作服务模拟加载，提交到受理 41.1ms。待人工 Enter 验收真实 ROS 往返、位姿与路径预热命中、上肢交接表现和前两动作起手。现场音频与运动未执行。

---

# 2026-12-10 z1nlalnr复盘：出发恢复长尾与point2首两动作跳过（仅分析）

用户要求上传当前工作，已提交并普通推送云端main fba2746079520ce05de30d101f609256af46470f，远端核对一致，推送时工作区干净。包含startup最终Enter与此前current_pose四项解包修复，888单测已有通过，main --check复核。随后用户要求分析foxy-z1nlalnr两问题，未授权修复，本轮仅报告：test/diagnostics/session/reports/z1nlalnr-analysis.md，HTML ~/.answer-me-with-html/pages/z1nlalnr-analysis-20261210-234009.html。

point0欢迎词后→point1：请求到commit4.087s（释放4.070），commit到首非零10.489，总14.576；平移16.377。point1讲稿后→point2：4.111（释放4.099）+18.726=22.837；平移24.139。均为桥指令非物理里程计起步。出发几何恢复分别4/5次insufficient_gain未应用，搜索计算合计1.518/1.893s，固定3秒重试约12/15s，整个恢复分支15.862/19.657s，部分已与播报/释放重叠。最终departure_fix均applied=false/verified=true/stationary_multiscan_confirmed。finish_preparation只等生命周期resume，不等worker几何/路径ready，不能当所有准备就绪。上肢释放仍2秒归位+200×10ms降权约4.1秒；本轮只曾缩接管未缩释放。出发helper混用raw几何与departure_quality未知区放宽规则需后续评估，未直接删出发门槛。

新到达优化生效：停桥early handoff .497/.502s，接管1.016s，待机保存1.367/1.232s；point1 arrived→上传4.973s含2.866s提示音，提示音后65ms上传；point2 arrived→音频约1.87s。定位确认本身1.192/1.358s，3/4次停止候选重置，最终AMCL窗.509/.596s。

point2 rid tour-9767123d178f4cc28b87945bace6b97a-6，音频origin约51878.913。65planned事件51878.905→51880.555（1.651s），prepared51880.581；speaking51880.608；65scheduled51880.634→51882.392（1.758s）。第0 R_Center_Present计划音频+.402s，第1 B_Upright_Pair +2.410s，分别因lateness1.318/1.123跳过；第2 L_Single_Arm_Beat计划+7.610s，首动作命令51886.289（+7.38s）正常提交。不是接管未完成（音频前.35s已owned），不是云端LLM规划。_prepared逐个scheduler.add/_emit，scheduled也逐个_emit，DialogueSummary.observe每事件json.dumps全历史并同步写文件。摘要444838B/11responses，在实际节点同一GuideBot Python3.8.20只序列化三次26.91/25.47/25.43ms，和25～28ms事件间距吻合。日志增长关键瓶颈已明确；离线成本复核不是现场逐函数profile或重跑API。建议先把summary汇总移出关键线程、固定动作提前注册并等受理，避免只等prepared把无动作期移成开播等待；不建议直接放宽50ms迟到保护。

本次stop reason launcher_sigint，completed=false/errors=[]，point2播27.4s后人工退出；末尾gesture.error在清理阶段，非开场根因。没有生产代码改动、真实动作或云调用；新分析文档未推送。

---

# 2026-12-10 main最终Enter前验证真实采音并完成初始化

用户反馈foxy-kadthveb说双词后可能出现M260C两秒无原始音频；实际result microphone_packets/nonzero_packets均0，17.065 ready/20.253 error，旧ready只代表线程启动。core._start_audio现在调用M260C._wait_capture_ready，连续≥.2s原始帧且末包≤.5s才设置ready，静音也通过，无包/采集失败不得ready，初始化等待上限12s兼容控制口回执。原capture序号/处理链路不改。

main保留第一Enter授权设备（提示改initialize），新增最后Enter。launcher仅main设置internal final_start_confirmation，VoiceWorker附StartupGate并提供带fence的startup_status/startup_confirm；激活后轮询真实准备状态，失败/EOF不启动，提前Enter被丢弃，首次最终提示前清空TTY输入缓冲，最后Enter仅release。M260C dialogue在云端+音频准备后注册门，off+暂停上传、不进入_turns/_transport_ready，等待时收维护事件，连接过期/网络重开撤销准备且保持gate未释放。release打印providerless“已就绪，请说小波…”并放行；初始化没有模型/设备加载留到最终Enter后。TaskConversation第一阶段共享owner门，后续任务无需重复确认；独立task3先speaker.start再等门，prepared动作与录音均在门后。普通工具不额外加门，但获得raw readiness检查。stop/健康watchdog/原动作初始化仍由第一Enter授权后执行。未称修复物理USB或固件断流，运行后仍保留2秒断流保护。

12项专项+原测试共888单测通过/tmp/final-startup-gate-final-unit.log，main --check/py_compile/diff通过。新tests实际执行core_start_audio和M260C_capture、dialogue与task3 play（全部合成设备/网络，无真实动作/API）。修正旧gap fixture缺少capture_ready；browser monitor单测默认mock competition_active=False，显式active测试仍True，避免受宿主有人运行main锁影响。详见test/docs/startup-confirmation.md。现场待人工Enter验收；用户已授权将本轮与当前其余修改一并提交并发布到云端main。

注意工作区另有其他修改：tour_integrated_05的current_pose返回4项解包修复与对应arrival_stability真实current_pose测试，此前保留未动，不属于startup改动；此次按用户“当前工作”要求一并发布，已纳入888项全量回归。

---

# 2026-12-10 发布main：远端审核内容已合并，最终验证通过

当前整仓工作提交d9d967c，随后非强推合并origin/main的fde3809。重命名冲突保持当前GuideBot/actions与task结构，远端审核plan/release/review与旧编辑器保留在既有archive；实际动作接管PID保护与远端SIGINT延迟到取得子进程句柄后的清理修复同时保留。语音wav_info保留可配置max_duration_s，默认150秒兼容远端审核片段。合并后最终876单测通过/tmp/main-publish-final-unit.log，main --check、diff --check通过；原生代码未被远端再次修改，已编译本机默认程序，6项CTest全过。私密密钥、录音和运行缓存未入Git；误生成的CTest工作目录已移除并加入.gitignore。用户要求推送云端main，按普通快进推送发布，不覆盖远端历史。没有进行真实运动或云API实测，约2秒交接仍是预算值，point1提示音另计。

---

# 2026-12-10 done早交接、后台清理、1秒上肢接管（待现场验收）

用户授权worker done即交接，退出后台做，接管100×10ms。实现：turn4新增run-fenced mission-status/handoff-file；done无error/限速清理错误且已撤销授权、桥无fault时锁quiesced，清pending并禁止后续tick/send_velocity及finally零速，继续排空UDP避免worker清理阻塞。bridge_handoff.py写独立runtime/handoff-run.json。IntegratedNavigator传入该文件，finish_and_wait只等done+quiesced回执，finishing轮询20ms，monitor继续收尾；wait_cleanup独立join核对returncode。无回执旧模式仍等完整退出。Navigator成功路径不再finally cancel/join，旧driver/route退休到后台reaper；下一_create_leg和close必须drain，异常发cleanup_failed并置stopping，不隐藏故障。父runner成功handoff后不再晚发全局cancel_goals，检查worker非零退出；新旧run共享文件/锁待旧清理收完才交接新段。保留0.4s flush、到达/健康/授权保护。没有新增硬件最终零速回执门槛，遵照用户done边界；静默只代表软件不会再发运动请求。

motion_library_server.cpp ramp_up100步×10ms，ramp_down不变。已编译默认~/.local/share/guidebot/deps/motion/build-live-a-core-v2/motion_library_server，并编译所有原生目标。876单测通过/tmp/early-handoff-final-unit.log；6项原生CTest全过（工作目录build目录；老ctest不支持--test-dir）。原生测试原先两项过期：developer关节限制路径、已替换的prosody动作名，已更新测试到现有路径和动作名，未修改素材。8项early_handoff回归含真实tick/handoff/finally函数合成执行、错误run/授权/故障拒绝、done在进程存活时放行、后台失败暴露、下一段等待旧清理及正式Navigator音频先于后台结束。main --check/diff通过。无云调用/真实运动/新音频实测。

功能：main每段到达→parallel_stop_and_pose→worker done→桥静默→park/save与约1s arm acquire并行→任务。理想约2秒到任务可开始，非现场实测；point1到提示音结束后才Qwen首帧上传，另计提示音。已在amcl-confirmation-current.md记载。用户追加要求当前全部工作推送云端main，正在按非强推方式整合远端fde3809（本地分支领先13落后1），保留用户改动、密钥/诊断录音不入Git。

---

# 2026-12-10 arrived改为0.3秒站稳与0.5秒AMCL稳定并行

用户授权实现：首次里程计停止候选起，同时累计站稳短窗与AMCL稳定窗口。新arrival_stability.py纯策略类；tour_integrated_05.py到点转向退出后，启用作用域内/odom与/amcl_pose回调，只接受新鲜、正确frame和此后源时间戳。里程计覆盖≥.3s、位置<2cm/yaw<.03rad、间隔≤.15s；AMCL覆盖≥.5s、至少3独立帧、两两位置≤2cm/yaw≤2°、间隔≤.3s且新鲜。停止候选是暂定锚点，不等.3s通过才开始AMCL；后续移动/odom断流重置两窗，AMCL跳变需新稳定窗。ConfirmationLease仅维持作用域/反馈，不使用维护器原串行判定。新决策证据在tour_status.arrival_confirmation_policy=parallel_stop_and_pose、arrival_stability、arrival_confirmation_s。

已删除旧_finish_station_after_turn到达三帧几何复核/恢复/重走分支，保留行走近点停滞恢复recover_geometry及出发几何检查。新finish仅并行稳定后检查原目标到达半径和最终朝向容差、独立线程健康、stop/lease；30s不满足则零速失败。转向pending/blocked拒绝成功。after_ns阻隔转向前历史。保留停桥确认→导航待机/保存实际快照与上肢接管并行→恢复音频/提示音后Qwen上传。没有改默认初始化、AMCL更新频率、云端/音频算法或上肢接管。新订阅仅存在导航worker，不常驻语音任务。

验证：10项新测试覆盖真实helper、实际runner嵌套函数和实际订阅回调（抽取后合成时间执行，不启动ROS），.5s并行通过、重移动、缓慢平移/旋转、重复旧帧/错frame/旧源时间、断流、定位跳变、跨π、目标距离/朝向/健康拒绝与30s超时。完整868单测通过/tmp/arrival-parallel-final-unit.log；main --check、py_compile、diff --check通过。更新test/docs/amcl-confirmation-current.md和stationary-navigation-acceptance.md。未触发机器人、播放、采音或云API；无新策略实机总时延证据，不承诺实际.5s即开始任务。现场仍按原流程手动启导航+RViz再main并Enter授权，重启旧栈以载入代码。稳定不等于地图绝对正确；arrived_position_verified此时表示稳定+距离通过，arrival_geometry_required=false区分策略。所有改动保留未提交推送，用户其他编辑未动。

---

# 2026-12-10 Task 2 恢复本地打断判定

Qwen、StepFun、豆包正式导览和打断实验工具均使用本地完整双词匹配，沿用 2 秒识别窗、1 秒步长及默认热词生成。Task 2 不设置 600 ms 字间隙上限。沙盘固定收尾关闭唤醒并开始准备离站。PlayStop 后的处理器重置和回答后的审定续讲切点采用云端实现。

GuideBot Python 3.8 的 34 项专项与 868 项全量单测均通过，Task 2 资源预检通过。日志为 `/tmp/guidebot-local-interruption-targeted.log`、`/tmp/guidebot-local-interruption-unit.log` 和 `/tmp/guidebot-local-interruption-check.log`。现场采播待人工 Enter 验收。

---

# 2026-12-10 point1几何恢复6.812秒已找到精确触发

补查tour_status_01_history.jsonl/run a5197c发现最初样本完整保留：转向后首轮1.077s，两帧内点84.700/84.772%略低85%门槛；进入恢复后重新采样仍一帧失败，恢复搜索1.474s，候选2cm/1°、gain6.98%不够可信未应用。失败后固定retry_interval=3s，再采样全过，applied=false/verified=true。6.812s按状态分段约1.119+1.841+3.426+0.427，非AMCL2秒保活。之后还有外层.37s才arrived。前轮“原始失败样本未保留”不准确，现已更正。详见test/diagnostics/session/reports/point1-geometry-6812.md，生产逻辑未改。

---

# 2026-12-10 接入云端语音链路与 16 ms 采集分包

在本地工作区接入 `34b3a99..71ba48b`。正式任务仍由 Enter 授权。Task 1 在到点提示结束后开放收听，Qwen 首轮声学判停，首答播完后切换语义判停，并接入声纹注册、无效轮补答和超时重连。Task 2 使用完整双词打断，接入审定续讲切点、动作素材和续播 AEC 重置。本地沙盘收尾准备离站，导航恢复时清理旧 AEC 参考与挂起重置状态。

M260C 在 16 kHz 以 256 样本（16 ms）交付采集块，保留采集和 DSP 队列的时长预算。问答前端继续按云端实现组装 20 ms 上传帧。比赛级音频资源、对齐 worker、导航驻停和 motion 接管沿用本地链路。

GuideBot Python 3.8 全量 858 项单测通过。Task 1、2、3 的 `main.py --task N --check` 均通过。日志为 `/tmp/guidebot-71ba48b-unit.log` 与 `/tmp/guidebot-71ba48b-taskN-check.log`。实机采播、真实 Qwen 问答及完整导航联跑待现场 Enter 验收。

---

# 2026-12-10 main实机完整通过与日志审查

foxy-zsrlq3t3任务1→2→3完成，competition_completed/errors=[]，三段导航到达、归零和退出成功，无运动中TF超时，117条动作执行结果无拒绝。仅审查未改生产代码。报告：test/diagnostics/session/reports/zsrlq3t3-audit.md。主要隐患：导览问题聆听时连续AEC后台处理叠加DPDFNet+AGC，DSP最大排队782.967ms/40包，原始采集队列2包且无序号缺口；导航当时待机，不能归因于运动。两次唤醒到上传1.548/1.516s，重连和清理采音造成潜在问题开头损失；首次无转录后超时，未核实用户实际是否提问。外层健康5s超时、内部120s未取消，重试16.6ms成功，BrokenPipe疑为迟到响应，时间未证实。Qwen180s idle两次成功恢复。point1到达→真正上传7.689s；三段出发请求→非零指令4.326/4.546/4.423s，平移指令5.128/5.191/7.423s（不是物理起步）。完整证据与限制见报告。

---

# 2026-12-10 独立转向诊断入口已就绪（不跑比赛流程）

用户要求单独转向test。新增`python tools/navigation/test_turn.py`：复用正式tour05的align()/arrival_turn_guard0704/host_velocity_bridge_turn4及0.5s健康门槛，默认相对当前左转150°、正式0.8rad/s；--angle负数右转，绝对值10～170，--timeout 5～60，默认30。已有手动导航栈+RViz定位，不启动main、不导航到point1、不采音/播放/连云端。Enter前只检查/读位姿；Enter后安全retire已有motion控制器，确认1.2s站稳再放行；Ctrl+C按原桥协议撤销enable并归零。完成后保留导航栈。assert_checkout核对实际挂载本仓库，防止旧/其他仓库worker不认识turn-only而误走正常路线。

IntegratedNavigator仅工具配置带turn_only_degrees时给runner传--turn-only-degrees；Docker worker env绑定runUUID。turn_only.py分支在MPPI limiter/点位循环前运行且return，完全不发送NavigateToPose/ComputePath目标，复用align及原停止确认、lease/完成协议。crowd/重定位helper关闭，转向guard/健康/地图感知预热保留。正式任务未带标志不走分支。

--health-mode independent默认正式修复版；shared仅工具对照旧共用executor；导航Health新增可选independent参数默认true，shared不创建/销毁外部控制node。turn_diagnostics独立观察node记录两段原始TF收到时间/源龄/计数，odom/scan/AMCL，TF发布节点；同一trace记录worker TF缓存时间戳、xy/yaw、健康和阶段、采样间隔/负载。graph查询放观察线程，不阻塞控制。日志默认~/.local/state/guidebot/navigation/tools/turn-*，含experiment/result、turn-trace.jsonl、bridge.jsonl、navigation.log。README已写用法。

822全量单测通过/tmp/turn-trial-all-unit.log；之后assert_checkout与诊断元数据局部调整，7项相关回归通过。真实Humble隔离ROS93验证independent/shared两种模式和原始TF观察字段，最新结果~/.local/state/guidebot/diagnostics/health-executor-20261210/turn-observer-final.{json,jsonl}，无observer错误，tf/odom/scan/amcl均有数据、源位姿可读。控制线程停顿.65s independent健康、真实停源和停健康executor仍不健康，shared对照过期。main --check、工具--check、runner --check-route及compile/diff通过。实际机器人没有转向，用户需Enter现场验证。新模式实验没有模拟主流程全部模型/动作负载，单独不复现不等于主流程已解决。未提交推送。

---

# 2026-12-10 sttewag6转向TF超时：健康订阅独立执行器

用户反馈point1转向约2.5s后退出，foxy-sttewag6 run25a4682c0813461fb5023c1205616458。确认合成TF在worker缓存年龄0.50005s首次拒绝，保存失败0.510744s；odom/scan/AMCL年龄约.138/.291/.291，协方差有效，桥约9ms归零。0.5门槛本来就有，并非本轮新加。恢复后到失败无再次standby，现有证据不支持误停全部感知；但未记录当时两段TF，不能证明唯一根因是消费或发布端延迟。

发现并隔离验证Health和控制业务共用executor的调度耦合风险。navigation_health_turn09改为独立ROS节点+SingleThreadedExecutor线程；RLock保护健康快照，使用源时间戳，阈值/首次异常停桥/终止规则不改，executor异常fail closed，worker finally health.close并join。worker health_error调用先snapshot再取now，避免并发更新后旧now误判未来。故障日志新增map→odom与odom→base_link两段源时间戳、年龄和线程状态。AMCL分段TF可能postdate为负龄，仅诊断不作放宽门槛证据。

真实Humble隔离ROS93合成消息A/B：控制线程停spin .65s，旧TF日志age约.664s且不健康，新TF约.030s且健康；真正停传感器.65s仍不健康；停健康executor立即不健康。并非现场精确重放，尚需用户Enter实机转向验收，不能宣称唯一现场根因已证实/不会再停。复盘test/diagnostics/navigation/reports/sttewag6-tf-health.md，脚本resource_study/verify_health_executor.py，证据~/.local/state/guidebot/diagnostics/health-executor-20261210。817单测通过/tmp/health-executor-all-unit.log，main --check/diff通过，隔离容器退出，无真实运动/现场播放/API调用，用户prompt未改。未提交推送。

---

# 2026-12-10 main默认接管已有motion，而不是因占用直接退出

用户明确授权覆盖其他成员motion。MotionRuntime.start改为先retire_existing，再启动自己的native服务；新GuideBot/robot/motion/takeover.py按共享flock设备号/inode识别持锁PID、已知motion程序及自定义--socket-name，优先发送退出，等锁真正释放。控制接口不可用时，只向身份一致的已知旧motion发SIGTERM，最多35s，无SIGKILL/删除锁。正常抽象Unix控制接口支持跨本地用户自行退出；其他用户无端口工具且无信号权限仍需该用户停止，未增sudo权限。没有实际停止任何成员的控制器。

client.request新增expected_pid，用SO_PEERCRED发命令前核对目标PID；MotionRuntime整个控制/清理期间保留control_pid，避免旧实例清理误关新的默认socket服务。原C++互斥、站稳门禁、released启动和归位释放均保留，不需重编译。默认/自定义端口及flock延迟释放用隔离Python模拟控制器实际验证，不发SDK/机器人运动。

详情test/docs/motion-controller-takeover.md。全量814项通过/tmp/motion-takeover-final-unit.log；之后补自然退出竞态，24项相关回归通过/tmp/motion-takeover-focused.log，main --check/diff通过。全量回归顺手更新三供应商task2构造测试的旧单小波期望为用户已要求的双词（正式行为没再改）。所有工作未提交推送，保留前轮修改和用户prompt。

---

# 2026-12-10 修复真实Foxy宿主relay启动失败

用户启动导航时receiver退出。实际主因是host_nav_guard.log中的`AttributeError: can't set attribute`：host_sensor_bridge.Relay给Foxy Node只读subscriptions属性赋值。容器receiver的ConnectionRefused只是后果。将relay自有映射改名sensor_subscriptions，未改ROS依赖或导航/运动参数。新增只读属性构造回归旧代码先失败后通过；原测试只抽取check_flow方法、隔离导航实验用fixture relay，未覆盖真实Foxy Relay构造，这是前轮验证缺口。

真实Foxy ROS93构造4订阅；pause→0、resume→4、重复resume不重复、再pause/resume通过。实际Foxy Relay到真实Humble receiver的隔离跨版本传输通过：cloud157包、odom156包、暂停/恢复后重连1次，数据年龄约1～2ms，无运动接口。证据~/.local/state/guidebot/diagnostics/relay-foxy-fix-20261210/result.json及humble-receiver.log；复现脚本test/diagnostics/navigation/resource_study/verify_host_relay.py。144项navigation单测通过/tmp/relay-navigation-tests.log，回归构造测试包含本轮修复。实验容器和节点已退出，未重启用户正式导航栈。用户直接重试原start命令即可；没有改task2双词唤醒和用户prompt。更改未提交推送。

---

# 2026-12-10 task2正式导览与实验工具统一完整双唤醒词

用户要求task2打断必须完整转录“小波小波”。已将三家导览共同继承的TourQuestionSession.interrupt_wake_words设为仅小波小波；对应tools/task2:guide/test_tour_wake.py的模拟/真实模式共用该规则，终端提示与experiment.json同步。单小波不打断；两秒窗/一秒hop、AEC、Enter语义、固定收尾禁止唤醒逻辑均不变。task1初始唤醒与完整双词退出规则未改。仅本地无设备测试，不播放/采音/调用API。

---

# 2026-12-10 点位交接并行/提前准备与task1到达收音闸门

本轮已实现，未提交/推送，保留全部前轮和用户prompt/config修改。详见`test/experiments/reports/flow-overlap-20261210.md`。用户最新口径：站定→任务可开始以Qwen可收音计算，不以提示语开始；task1 point1可播“这里是中心沙盘，欢迎您向我提问！”。已新增`assets/audio/consultant_point1_arrival`完整素材，当前Qwen同音色2.8s，离线字时间戳、空动作列表（无动作LLM），真实TTS生成但没有现场播放。

正式Navigator.prepare两阶段出发：task1 point0欢迎播报开始→point1；task3开场播报→point3；guide point1在204.312s指定收尾句（总长208.294s）按实际播放id+续播偏移触发→point2，关闭point1后续唤醒并先停采音/ASR/对齐。point2唤醒保持。旧目标取消用常驻Nav runtime客户端回执；bootstrap(run绑定)确认取消完成后，05导入/DDS/健康与costmap重建和lifecycle恢复并行。桥`--defer-control`只查询FSM，enable前连零速7105都不发。固定播报排空/动作quiesce后，剩余准备与上肢释放并行；全部通过才写run+expiry commit文件。worker用最新站定/几何/路径再验证后才ready_for_enable，仍先零速ACK。已匹配复核用既有1.2s站定，需位姿恢复仍原3.2s；AMCL0.5s稳定和几何阈值没放松。05段内执行器仍按段创建，未共享旧目标/租约/几何缓存。

到达先退出速度桥，再并行导航待机和上肢acquire。两lifecycle manager并行pause。guard/updates/receiver保留PID、SIGSTOP待机/CONT恢复，close先CONT正常退出；host flow仍断订阅。stationary watcher整场复用，checkpoint id切换后重置epoch并等新raw odom，resume前后两次位移检查保持。

task1到达提示与Qwen连接/本地音频初始化并行；`listening_gate`在提示及动作收尾后才开，listen会清掉提示期间缓存。统一monotonic日志含arrived_confirmed/arrival_handoff_ready/departure_requested/departure_committed/voice.input_ready，最后一个在每轮实际首包PCM发送成功后输出。`tools/navigation/report_transitions.py --logs <本次ROS目录>`只读取数，缺失保留null，桥首非零指令不冒充物理开始运动。guide固定播报仍只本地唤醒、不上传麦克风；不能把播报开始当Qwen已聆听。

最终隔离域93真实Nav2/CDR三轮：standby含watcher交接1.179/1.182/1.125s，resume含0.5s新估计稳定和新costmap3.259/4.687/3.431s；standby取消旧目标0.096s；恢复+05并行到几何检查入口4.761s（主动结束，未规划放行或移动）。旧fixture完整预规划一次因pose_footprint_intersects_map保持等待75s，无非零速度，不能报完整出发时延。证据`~/.local/state/guidebot/diagnostics/flow-overlap-20261210-final`，容器/fixture/watcher已由trap清理。

语音A/B 30s相同录音，真实DPDFNet+AGC+每秒SeACo、20ms/32ms burst：导航冻结/本版待机/本版待机+正式配置GPU时间戳常驻暂停，均1500包、0错误、无持续积压，输出PCM SHA256完全相同f941b086...9576924；输出就绪P99 52.55/52.28/51.42ms，队列峰4/3/3。闲置10s导航2.69%单核、watcher1.19%、timestamp0.40%，不含实际SDK/宿主relay。真实Qwen初始化/首包专项0.350s/2.804s（模拟2.8s提示闸门，640字节20ms；不含真实硬件启动/上肢，不要求回复）。两次完整单题云回放未得到可用回复验证，不能宣称云端问答通过；第一次诊断错误等待未经规范化response.done，第二次仍超时，日志保留。正式Qwen协议/prompt/自动判停没改，不用强制提交来凑成功。证据`.../flow-overlap-20261210`。非正式默认timestamp参数warmup NaN属setup pilot，正式actions.timing单线程/reuse_predictor加载/预热/暂停已成功，未改默认历史参数。

完整物理“站定→Qwen首包”与“播报结束→实际出发”没有实机总值；必须用户Enter授权现场流程。下一次先按原命令stop/start导航栈加载新节点，main.py正常运行，报告工具取新monotonic日志。不要把1.16s子阶段或2.804s模拟提示当总时延，也不要删除地图匹配以完成测时。全量809单测通过/tmp/flow-final-complete-unit.log；之后缓存结尾时间戳并补日志取数测试，10项相关回归通过，main --check/编译/diff通过。实验容器、fixture、watcher和GPU时间戳实验进程已清理。报告记录串行依赖及测量边界。

---

# 2026-12-10 已接入20ms软件分块与正式导航常驻待机

用户要求改20ms并报告最终启停时延，本轮实现正式链路并用隔离域验证，非仅分析原型。capture.CAPTURE_FRAMES=320，采集队列102包约2.04s，CaptureWorker默认409包约8.18s，保持旧缓冲时间不扩大；缺口换算动态用CAPTURE_FRAMES，64ms小缺口上限/ASR两秒窗不改。此前把16ms称硬件协议不准确：foxy-kzztee2h串口kind6 payload8192字节/8通道PCM16=512采样/32ms原生帧，16/20都是软件重组。LocalVQE内部256/16ms hop不改。

新增Humble scripts/navigation_standby.py常驻PID1监督：保留inputs/map/AMCL/Nav2进程，pause lifecycle并停guard/update/receiver，host_sensor_bridge按随机token对应flow文件取消全部传感器订阅并关client；恢复数据后resume定位，发布退出前保存实际位姿，等0.5s新反馈稳定/TF/raw，resume Nav2并等新两套costmap/防护。无硬件速度桥或目标在监督节点内。nav2 launch guard参数默认true；监督节点用guard:=false并单独拥有guard子进程，避免关辅助进程牵连所有节点。原/plan→selected_goal.json观察合入监督节点。mapping_inputs空闲spin .5秒，输入事件可提前唤醒。

宿主runtime_client.py为token/seq/有效期/跨进程flock原子文件RPC，不再每段起ros2 CLI/读位姿子进程。lifecycle.prepare确认后停监控、RPC standby取实际快照、启动站定watcher；StationaryStack改为复用同一容器resume/suspend，仍校验地图摘要、容器实例Args令牌/挂载、watcher位移与freshness。Navigator既有速度桥正常退出/上肢release-acquire/05几何路径规则不改。取消初始授权会清理待机栈，失败也清自己实例；会话最终close停止自己容器并停watcher，拒绝接管replacement。旧运行栈必须用新代码stop/start一次；旧节点无常驻服务会明确报重启提示。进入单点待机不是2秒降频：导航启用时仍持续新scan更新，站点任务显式停整个数据通路。

最终真实宿主生命周期(含快照和真实Foxy站定watcher)隔离域93+固定CDR回放三轮：standby3.611/3.666/3.611秒；resume3.854/3.981/3.543秒（含注入位姿/0.5s稳定/新costmap与watcher交接）。整场导航销毁+停watcher5.410秒。不是arrived到播报或播报到实际移动总时长，不含真实上肢/SDK速度桥、05几何规划。CPU闲置10s导航约3.70%单核(含协调器)，watcher约2.50%，合计约6.19%，未含真实宿主relay/其他服务。

16vs20软件块按观测32ms原生突发回放，普通32秒/保守AEC并发压力40秒，真实每秒ASR。输出PCM SHA256两种分块在各组均完全一致。共同首样本时间模型的20ms输出P99：普通16=62.72ms、20=62.50ms；压力16=75.06ms、20=110.60ms。不是旧15ms处理调用P99，不含USB额外抖动/滤波群延迟/云端；20ms不保证性能更快，压力尾延迟反而略高。普通均无持续积压、队列峰值2，压力20峰值4。真实非零播放参考AEC/唤醒与完整main仍需人工Enter现场验收，未启动音频设备、底盘、SDK或云API。

800项全量单测通过/tmp/guidebot-packet20-retained-complete-unit.log，之后补回只读plan观察兼容，17项关键回归/py_compile/shell语法/main --check/diff检查通过。报告test/experiments/reports/packet20-retained-navigation-20261210.md，验收test/docs/stationary-navigation-acceptance.md。证据~/.local/state/guidebot/diagnostics/packet20-retained-20261210（host-cycles/packet-comparison/full-close/idleCPU/manifest）。实验容器guidebot-retained-study已删、fixture与watcher已退出，无后台模型试验进程。当前更改未提交推送，保留全部用户prompt/config与前轮未提交工作。

---

# 2026-12-10 导航站定待机资源实验完成；正式生命周期尚未替换

用户要求重点分析降噪实时性，授权实验。用3秒只读cloud/odom捕获+隔离域93/loopback一次性Humble容器回放，真实Nav2/map/AMCL/输入转换/guard/update节点；音频用正式Frontend+CaptureWorker按16ms回放foxy-kzztee2h录音，含真实SeACo两秒窗/每秒一次ASR。未创建硬件速度桥/SDK/导航目标/音频设备/云对话API。临时容器guidebot-resource-study已停止并删除，模型/实验进程均已退出。原始数据~/.local/state/guidebot/diagnostics/navigation-resource-20261210（summary/manifest/逐包CPU/transition/CLI成本）。脚本test/diagnostics/navigation/resource_study，报告test/experiments/reports/navigation-standby-resource-20261210.md。

导航CPU单核100%：完整约122～138%，仅Nav2 pause仍约90%，loc pause/停输入但helper轮询仍在约13%；进一步停helpers+取消回放timer+Inputs阻塞等待，定位active待机约5.6%，定位也lifecycle pause的深待机约0.94%。CPU账单排除人工回放器，未含真实Foxy relay/raw odom watcher；watcher前轮约5%单核，不能漏算。保留状态/内存，停输入和高频计算，stateless更新维护器和velocity guard可退出，速度桥须先安全退出。map/AMCL/Nav2 inactive空闲低CPU，不应整组销毁。

普通聆听DPDFNet+AGC+每秒ASR：完整P99 22.49ms/max36.90/队列2；浅待机P99 15.47/max23.28/队列1。保守压力组额外连续AEC，不等于单一正式播放阶段：完整30s P99 1063ms/队列66，音频0-1导航2-7分核仍1307ms/队列81；仅生命周期pause45s P99 777ms；浅待机45s P99 145ms；深待机45s P99 222ms；完全退出45s P99 44.74ms/max67.13/队列4。深待机CPU更低但P99不单调，短样本/未锁频/背景任务，不宣称硬实时无损。压力组平均每16ms包处理完整16.49ms、深待机15.47ms、完全退出15.30ms，余量薄；普通待机9.57ms。没有加载时间戳模型或动作SDK，非完整main验收。早期all-paused-asr与unit回归并发按excluded.json排除，pilot-1为日志故障试运行，均不用作主证据。

恢复实测：Nav2 pause约1.0～1.4s，loc pause .23～.41s，helper/guard退出 .64s；浅待机恢复helper/输入到新scan/AMCL/guard .774s；loc resume到新AMCL .22s，Nav2 resume到新costmap1.42～1.49s。initialpose计数保持1。AMCL lifecycle reactivation可重收地图，不能承诺粒子状态逐位保留，仍需.5秒稳定和几何检查。实验cold stop(grace3s)3.17s/start到活跃新数据5.18s；已就绪时原样串行CLI查询地图2.51s+定位lifecycle3.45s+导航lifecycle4.84s+新节点snapshot1.60s=12.41s。main此前20秒大量为重复进程/DDS发现，应改常驻协调客户端与已有节点输出快照，而非删除检查。

发现并修复mapping_inputs.report_health动态INFO/WARN共用调用点，在Humble暂停输入时ValueError Logger severity cannot be changed between calls导致节点退出。分开调用位置，真实暂停恢复验证通过；新回归旧代码先红后绿。全量791单测通过/tmp/guidebot-nav-resource-unit.log，main --check/py_compile/diff通过。除此之外正式main的StationaryStack全停全启未更改，只提供组合原型与建议。下一步若用户授权整合，保留原零输出/桥退出/新鲜数据/位移监测/0.5稳定+几何门槛；导航启用时持续newscan更新，不重引2秒降频；站点明确暂停整个数据通路。全部更改未提交推送。

---

# 2026-12-09 用户再次确认取消静止2秒降频

用户在诊断出发确认漏快速更新后明确认可导航运行期间持续更新。本轮已取消维护循环2秒普通分支，request_due不再受confirming门控；保留新scan/新鲜传感器/反馈等待/单异步请求机制。旧max-age/min-interval只兼容命令，help注明忽略。稳定0.5秒仍用于初始化/arrived判定，不再控制降频。19项确认测试通过，main --check与diff通过；未启动导航或硬件，旧栈需重启。此条覆盖以下所有恢复2秒策略的历史记录。

用户当前关注冷启动含义与耗时：第一段在point0恢复，用于point0→point1，22.129秒仅navigation.restoring→restored，非播报结束→运动总时长。该轮主流程还有此前4.299秒释放/清理，以及恢复后的runner启动、健康联锁、costmap、出发匹配与规划。第二段冷恢复20.272秒。旧日志未完整细分每个内部调用，新phase计时已在前轮加入。尚未改冷启动生命周期。

---

# 2026-12-09 完整main转换慢与task3退出诊断

分析foxy-kzztee2h：冷恢复两段22.129/20.272秒；point1出发前几何恢复35.467秒，5次invalid_recovery_inputs。根因每段只一目标，tour05在出发前把route设为单点走廊，wide search要求>=2点。已在实际relocalize构造器无有效走廊时改走既有bounded stationary matcher，有走廊仍wide；未伪造直线路径或放宽定位检查。提取实际函数的两项回归先红后绿。实际几何是否快速恢复未现场测。

到达arrived到下一语音约13.63/14.02秒，包含速度桥退出/新进程读位姿快照/watcher/停栈/上肢接管；guide两点播报间隔101.988秒。语音模型复用正常。task3播报结束后2.249秒ConnectionRefusedError，未启动leg3；motion-native最后RELEASE+Returning to startup pose in2s+Released arm_sdk，缺少正常释放完成行，表明返回过程退出/清理，但旧日志不足以确认具体安全检查项。新增原生CONTROL-EXIT主循环与return_home原因日志（调度延迟/ready/年龄/腿速/腰误差/手臂误差），阈值与所有权不变，原生目标已cmake -j2编译成功，未运行硬件。MotionRuntime子进程已退出时报告退出码与日志提示，不自动重启。新增状态错误回归先红后绿。

StationaryStack/Navigator新增navigation.phase_started/finished/failed分阶段耗时，不改顺序。完整790项单元测试通过/tmp/guidebot-transition-unit-final.log，main --check/编译/diff检查通过。未运行设备/导航/音频/API/机器人。整栈关闭策略仍在，冷启动20秒开销尚未消除；建议后续评估保留定位层、只停导航控制层，未擅自改生命周期。报告test/diagnostics/navigation/reports/main-transitions-kzztee2h.md；页面~/.answer-me-with-html/pages/main-task3-20261209-223418.html。当前修改未提交推送。

---

# 2026-12-09 恢复0.5秒稳定后2秒保活

用户撤回上一轮“永远动态更新”：恢复初始化/arrived/每次运动后站定时scan节奏快速确认，新AMCL估计连续0.5秒稳定后回2秒保活（普通最小请求间隔1秒）；显式租约保持到调用方退出，重新运动清空证据。request_due恢复confirming门控，维护循环恢复普通age/max-age/min-interval分支。19项定位确认测试通过，含实际维护循环mock验证稳定后转2秒保活；main --check与diff检查通过。未启动导航/运动；旧运行栈须重启加载。此条覆盖下面持续更新说明。全部修改未提交推送。

---

# 2026-12-09 取消2秒保活，持续AMCL更新

最新用户要求覆盖前轮降频策略：导航栈运行时，无论运动/静止/稳定确认完成，维护节点持续随新有效scan请求request_nomotion_update。ConfirmationControl.request_due不再以confirming为门控；实际维护循环取消age>=2/min_interval分支，每次请求均记录scan与反馈基线。旧max-age/min-interval仅兼容命令，不再生效。新鲜传感器、不同scan、反馈等待/有界重试及原异步服务处理保留。0.5秒稳定仍服务于初始化/arrived等确认，但不再控制更新频率；站定任务关闭导航栈的生命周期不改。19项定位确认测试通过，含真实维护主循环mock验证稳定后仍持续约10Hz；main --check、diff检查通过。全量测试日志/tmp/guidebot-amcl-continuous-unit.log。未现场运行导航或运动，旧栈须重启加载，未提交推送。现状test/docs/amcl-confirmation-current.md，以下2秒保活描述均为历史。

---

# 2026-12-09 每次运动后站定均快速确认

新增运动→满足静止阈值触发post_motion确认，不限于初始化/arrived。沿用0.45秒历史、覆盖至少0.3秒、2cm/0.03rad站稳判据，另要求里程计连续反馈间隔不超过0.15秒；初始已经静止不触发。停下后重新累计至少0.5秒独立AMCL新估计稳定，才回2秒保活；再次运动清掉旧窗口，租约不被覆盖、退出仍有待确认则接续自动确认。普通运动更新阈值、停车转向与到达几何判据不改。配置与细节见test/docs/amcl-confirmation-current.md。19项定位确认测试通过，完整787项单元测试通过（/tmp/guidebot-amcl-post-motion-unit.log），main --check、编译与diff检查通过。未现场启动导航或机器人运动，旧节点需重启加载。当前全部修改仍未提交推送。

---

# 2026-12-09 AMCL快速确认已按用户缩小范围实现

用户仅要求初始化（main/RViz2D）和arrived确认时随运动输入节奏快速更新，连续0.5秒估计基本不变后结束。未采用前轮固定5Hz、禁用宽松到达或重排停车转向等提议。新增scripts/localization_confirmation.py（纯策略、0.5s/2cm/2度/至少3条独立反馈、反馈最大间隔0.3s）、config/localization_confirmation.json；maintain_motion_localization监听/initialpose自动触发，显式main/arrived用带锁与TTL2秒、0.4秒心跳的ConfirmationLease。新有效scan驱动request_nomotion_update，最多一请求在途，跟踪AMCL反馈防堆积；没有新估计不算稳定。RViz自动确认稳定后回普通2秒保活；显式到达作用域在既有检查结束前保持新反馈，最后稳定才发arrived。

initialize_task_pose发布初值后等稳定；新wait_localization_confirmation.py用于main选择y，仅确认不改人工初值。tour05原finish_station_after_turn封装确认作用域，其位置/转身/宽松几何分支本身不改。估计稳定不等于地图匹配正确。普通运动阈值5cm/0.05rad与保活2秒/min1秒不变。日志localization_confirmation_status/request.json、nav_guard_motion_updates.log、arrival_estimate_stable标志。现状test/docs/amcl-confirmation-current.md；旧计划注明未采用内容。

13项含真实维护主循环模拟ROS测试通过，模拟10Hz输入确认快速请求/0.5秒稳定/退出后2秒普通保活，另覆盖旧重复反馈/跳变/间断/租约/超时；完整781项单元测试通过（/tmp/guidebot-amcl-confirmation-unit-final.log），main --check通过。未实际启动导航或发布初值/目标/速度；旧运行节点须重启导航栈加载。全部当前修改仍未提交推送。

---

# 2026-12-09 AMCL站定快速确认：讨论方案，尚未实施

用户提出站定AMCL约两秒更新导致arrived确认慢，要求讨论规划。已核对update_min_d=.05m/update_min_a=.05rad、maintain_motion_localization --max-age2/default min-interval1；三帧激光检查并非三次AMCL更新，慢还包括静止/转身/匹配/重定位/代价地图填充，尚未测出各部分耗时。建议保留普通运动阈值，仅初值注入/导航恢复/到达未确认期间用request_nomotion_update目标5Hz，跟踪新scan与AMCL反馈、单请求在途、带TTL；收敛要严格多帧匹配+位姿稳定+新鲜数据+协方差，不以小协方差代替正确性。建议正式arrived禁用宽松presentation_station路径；超时有界恢复，不无限高频或不断重发initialpose。稳定窗口0.6～1秒、2～3cm/2度仅候选未验证。计划test/docs/amcl-confirmation-plan.md；可视化~/.answer-me-with-html/pages/amcl-20261209-203918.html。未修改AMCL/helper参数/运行行为，未发初值或运动，等待用户后续决定。

---

# 2026-12-09 站定退出导航、逐段恢复与语音模型常驻已实现

用户明确要求落实page-20261209-171134.html全方案。本轮完成：main先持有跨用户只读flock（/tmp/guidebot-competition-navigation.lock，644，FD传给资源worker避免父进程退出提前释放），原人工导航/RViz和0/1/2/3/y定位保留；增加用户Enter确认后保存实际map位姿/36项协方差/地图摘要/原始里程计参考，启动只读监测，关闭GuideBot监控和导航，再进入原最终Enter授权流程。任务进行中监控启动器与手动nav start拒绝重开；每段自动恢复有内部leg标记。

新增GuideBot/navigation/lifecycle.py、stationary.py、系统Python stationary_watch.py。站定只订阅/dog_odom，DDS深度1、10Hz取最新值，位移>8cm或yaw>8度/时钟退跳/坐标系变化/失联锁存异常，下段不沿用旧先验。实际只读10秒采样约单核5%；未发布位姿/目标/速度。原始里程计看不出的搬动仍无法保证检出，文档有边界。read_current_pose新增--snapshot，initialize_task_pose支持协方差并设置不确定度下限。恢复必须新鲜AMCL/TF/raw odom、Nav2就绪且未位移，才建立一目标路线。Navigator正式任务采用每段新05 driver，正常finish_and_wait确认runner/速度桥成功退出后保存最终朝向、启动watcher并停栈，等宿主启动进程退出再恢复站定语音。故障先cancel_and_wait；启动途中取消会清理自己启动的进程组。非比赛的录点/试走工具仍保留原手动栈生命周期。

语音新增processing/resident.py：SeACo权重整场一次，但窗口/关键词/任务线程每阶段独立（strict双词只限task1退出）；两套DPDFNet、AGC库、AEC模型、扬声器SDK复用，流状态与回调清理。串口在阶段/行走切换时关闭再打开以丢弃旅行期输入，不保留旧音频；不是永久开启采音。导览移动前join采音、quiesce ASR、时间戳pause握手确认idle，后恢复采音和新讲稿唤醒。时间戳worker新增pause清状态/ack和租用重复关闭隔离。单点录音继续用离线动作和时间戳；云端允许现有空闲重连。

资源验证发现默认短空闲采样的声学线程有高占用，ASR明确ncpu=1，sdk_environment设OPENBLAS/OMP=1、PASSIVE/GOMP_SPINCOUNT=0；宿主传感器桥及站定监测也避免BLAS自旋。相同权重真实加载、30秒空闲、第二阶段复用验证：声学模型组首次16.52s、复用1.94ms、PSS3869MiB、CPU约单核0.0002%；时间戳首次12.97s、复用0.05ms、PSS3071MiB、CPU约单核0.47%。两组分别测，不当作并行峰值；没有启动扬声器SDK硬件来验证客户端，SDK复用由mock验证。诊断证据~/.local/state/guidebot/diagnostics/acoustic-resident、timestamp-resident、stationary-probe。所有测试进程已退出。

新增capture.dsp_health每2秒与DSP分阶段耗时，audio.resources加载次数/宿主PSS等日志。完整768项单元测试通过（/tmp/guidebot-stationary-unit-final.log），main.py --check通过。实际导航启停/先验恢复/到达与音频效果未现场验收；未启动导航、云API、录音播放或机器人运动。当前浏览器监控仍保留供用户初始化使用，程序只在用户确认后关闭。验收文档test/docs/stationary-navigation-acceptance.md，README和监控文档已同步。所有当前更改未提交推送；用户手改prompt、Qwen语速配置未改。

---

# 2026-12-09 时间戳worker整场常驻已实现

用户在时间戳初始化/常驻讨论后要求行动，本轮范围为时间戳复用，未实施站定关导航等前轮方案。新增alignment/resident.py，CompetitionSession持有worker并在TaskConversation._run给阶段租用；detach取消阶段回复，回调按独立前缀隔离，整场finally关闭worker。配置不匹配/worker死亡明确失败。新增首次backend加载耗时、reused日志与阶段PID/PSS/RSS/Swap/CPU累计量日志。预录讲稿不提交对齐，空闲不跑模型；已进入CUDA推理的调用不能中途取消，迟到结果被隔离。

真实当前CUDA模型验证：首次21.405秒=backend19.139秒+预热2.081秒；第二阶段借用约0.031ms（不代表整个语音初始化），同一PID；空闲4秒CPU单核0.5%、PSS3101MiB约3.03GiB、RSS3597MiB、Swap0；整场关闭后进程已退出。报告test/experiments/reports/resident-timestamps-20261209.md。本机证据~/.local/state/guidebot/diagnostics/timestamp-resident/，未采音/播放/云API/运动。6项复用隔离与真实TaskConversation阶段集成测试通过；完整749项单元测试通过，日志/tmp/guidebot-resident-unit-tests-final.log。未提交推送。

---

# 2026-12-09 清理多余RViz与启动检查

用户明确要求“加入检查，清理所有旧实例”。prepare_monitor.finish新增cleanup_viewers，在已选监控验证后只保留一套；按精确GuideBot容器名+rviz2命令识别，保留由端口label或本账户current确认的容器，无法确认不清理。不停止Nav2/任意宿主进程。停止浏览器viewer后原worker自动清理其X/VNC/web。实际已清理kwx的guidebot-browser-rviz-1001-6l_dtg和fk旧桌面guidebot-rviz-1002-_1001；仅保留fk浏览器6080 guidebot-browser-rviz-1002-tbl23z，docker/进程复查确实只一套RViz，导航容器仍在。12项启动器测试通过，含跨用户重复清理/不动导航/无保留对象不清理；README补多人连接迁移说明。当前更改尚未提交推送。此前免VNC修改已实际重启监控并RFB None认证通过，未发送键鼠。

---

# 2026-12-09 导航数据停更诊断与时钟恢复

用户报告浏览器RViz点不更新。只读探测原始cloud约10Hz、body_odom约47Hz仍更新，但/scan和/odom五秒无输出，map-base_link TF缺失；AMCL日志显示odom TF停于1796799465.874，后来initialpose仍失败。主机NTP inactive，源/主机偏移约588秒。FixedSensorClock原fault永久锁存是高可能原因，但旧进程未输出fault，因此未声称最终证实。用户要求修改：sensor_clock在fault后使用原offset基准，至少1秒25帧连续新鲜稳定数据才恢复，只允许有界向过去调整，绝不增加offset刷新积压数据；超限/旧数据仍拒绝。mapping_inputs新增即时fault/recovered日志及每5秒sensor_health（原始输入/输出/拒收/offset/恢复样本/odom年龄）。4项恢复测试先复现旧锁存失败，再通过；导航共93项通过。没有停止栈、发位姿或运动；既有进程须人工重启导航后加载代码。变更未提交推送。

---

# 2026-12-10 正式导览离线打断回归

通过 TaskConversation.guide 和正式 Qwen 导览会话，以原采集节奏注入 18:00 验收场的 AEC 音轨。使用真实 SeACo，本地模拟导航、扬声器和云端回答。三个双词均触发，单词时段未触发，共三次暂停、模拟回答、续讲和 AEC 重置事件。会话无错误。音频来自录制后的 AEC 输出，物理采播和实时消回声以先前真机场为准。Python 3.8 全量 770 项单元测试通过。正式 Task2 资源预检通过。离线证据保存在本机状态目录 task2-production-offline-dqRvXD。

## 本次分支改动

- Task1 咨询接入首轮声学判停及后续语义判停，完善声纹采样、会话切换、超时恢复、无效轮补答和诊断录音。
- Task2 使用严格双唤醒，暂停后续讲重置 LocalVQE，补齐时序诊断和现场验收工具。
- 更新沙盘与企业墙动作素材、连续轨迹检查和动作编辑器，补充续讲切点对照及离线测试。
- 同步测试、工具使用说明与交接记录。

---

# 2026-12-10 正式 Task 2 采用已验收的打断逻辑

正式 `main.py --task 2` 按 Enter 启动后，沙盘和企业墙讲解共用验收脚本的打断链路。M260C 经 LocalVQE 和 SeACo 确认完整「小波小波」，暂停讲解并进入提问。扬声器执行 PlayStop 后，下一次讲解开始时重置一次 LocalVQE，访客可以在续讲后再次打断。Qwen、StepFun、豆包共用这条链路，正式入口默认生效。

18:00 沙盘真机模拟问答场记录了三次双词成功打断、三次续讲和三次 AEC 重置，单词标记后未打断。证据位于本机 `experiments/tour-wake-point1-simulate-20261210-180013-4cf6a7/events.jsonl`。本轮正式 Task2 资源预检和 25 项专项测试通过，覆盖三个供应商的正式会话构造和双词配置。正式整机导航、动作和云端问答联验待现场完成。

---

# 2026-12-10 Task 2 续讲 AEC 恢复

**功能与链路**。人工 Enter 启动导览。StreamingSpeaker 完成 PlayStop 后裁剪旧参考尾部，下一次有效讲解播放由 M260C Frontend 进入 PlaybackEcho 时重置一次 LocalVQE 处理器。参考队列和采样时钟继续按原时间线工作，SeACo 接收 AEC 后的 PCM 并按完整双词打断。日志增加流 ID、代次、RPC 起止时间、参考入队时刻、参考末端、采集进度和迟到量。

**真机录音离线对照**。17:32 交互场首次实际说的是双词，实验标记误填成单词。使用同一原始麦克风、同一实际送入 AEC 的参考轨和原录制窗口，基线复现续讲段 0.53 dB 输入输出能量差，仅重置处理器得到 11.49 dB。保留首次双词，续讲四处从 0/4 恢复至 4/4，44 个录制窗的确认均靠近已知尝试。离线将续讲参考提前 47 ms 也改善能量差，但属于依赖本录音的对照，生产 delay 为 0。两段 PlayStream RPC 中位约 3 ms，现存日志未发现参考迟到的迹象，保留入队诊断用于现场核对。证据位于本机 `experiments/tour-wake-point1-simulate-20261210-173252-d41082` 的 `aec-retest.log` 和 `wake-retest-all.log`。

**验证边界**。专项 22 项和单元回归 770 项全过，Task2 资源预检通过。历史录音检验了转写恢复，模拟测试覆盖连续打断和续讲。重复 PlayStop 后实机采播待人工 Enter 现场复验。

---

# 2026-12-10 Task 2 双唤醒现场验收准备

先运行 `python test/diagnostics/audio/collect_wake_during_tour.py --detect-wake --quiet-run`，按 Enter 后保持安静，等 point1 整段播完，记录 SDK 播放参考、混音、AEC、ASR 转写和每次命中。再运行 `python 'tools/task2:guide/test_tour_wake.py' --point 1`，按 Enter 授权启动，讲解中输入 single 按 Enter 后说一次“小波”，空 Enter 后说“小波小波”。单词预期继续讲解，双词预期暂停并模拟回答后续讲。两种标记都带预期短语、采样位置和播放位置。可用 --point 2 重复，也可用 --mode real 验收 Qwen 回答与续讲。

M260C → LocalVQE → SeACo → 导览状态机的证据可用采样索引与事件时间对照。ASR 事件增加超间距拒绝、时间戳回退和去重后确认。现场输出目录在终端显示，保存在本机 guidebot/experiments 下。安静场使用观察器，交互场使用正式导览前端及模拟回答，正式导航和手势在整机验收时覆盖。

Python 3.8 专项 33 项通过，模拟链路验证了两个打断续讲循环和可读的原声、AEC、唤醒输入 WAV。Task2 资源预检、两个验收入口帮助、本地 SeACo 预热和 LocalVQE PCM 处理均通过。实际收音、扬声器及现场成功率待人工 Enter 验收。

---

# 2026-12-10 Task 1 正式接入混合判停与声纹

## 2026-12-10 导览动作与网页编辑器整合

正式 `main.py --task 2` 通过 AssetStore 读取沙盘和企业墙场景，接入 GuideBot-live-A 的 fde3809 审阅动作。沙盘保留合并开场并包含 77 个动作，企业墙 65 个。逐个比对源动作姿态对应文字和时间后重新绑定场景单位索引。连续单次强调的短过渡按动作安全速度校验，实机执行额外检查当前指令姿态与目标姿态之间的距离。

旧包使用 GuideBot-live-A 确认音频的 SHA256 对应素材恢复，三份原音频已分别纳入归档开场、归档沙盘和正式企业墙目录。重建并读回 3 点 11 段音频和动作，空缓存回归通过。

[导览动作编辑器](http://100.101.36.77:8785/) 直接使用正式场景音频、字时间戳、动作注册表及已审阅动作。选句、逐个调动作、试听和时间线均在网页，草稿存本机，终端试播按 Enter 启动。完整沙盘 77 个和企业墙 65 个动作都通过原生连续轨迹检查，Tailscale HTTP 实测可取得页面、音频和整点演示。正式 Task 2 资源预检及 770 个单元测试通过。另测的旧导览集成套件有 3 项仍调用已移除的 `--service tour` 或同名 Worker 配置。实机动作、唤醒续讲和导航待现场联验。


正式任务人工按 Enter 启动，抵达后进入 Qwen 自动判停问答。M260C 经 DPDFNet 和 AGC 上传，首轮 server_vad，播报结束后同步历史到 smart_turn_v2，继续自动问答。声纹样本达到至少两个合格轮次且累计有效语音 4.5 秒即后台注册。成功后在播报结束时切换，准备失败时继续当前普通问答。

15:15 完整录音 8179 帧按原时序分别回放至真实 Qwen，模拟扬声器。正常组第二轮达到 6.22 秒合格样本，40.305 秒触发注册，41.779 秒注册完成，50.963 秒切换并继续应答。故障组模拟 OSS 上传失败，40.700 秒记录回退，之后仍返回 8 次回复。每组共收到 10 次回复。日志位于 151558-359292 的 production-voiceprint-replay 和 production-voiceprint-failure-replay。

Python 3.8 单元回归 770 项中 769 项通过，唯一错误是既有旧导览音频包缺失或过期。新增回归覆盖正式入口作用范围及第二轮达标即注册。main.py --task 1 --check 通过，正式整机导航、实际收音与播放待人工 Enter 实测。

---

# 2026-12-10 Qwen 回复超时诊断

Task 1 问答超时会在关闭原连接前记录判停模式、连接编号、WebSocket 状态和关闭码、已有 Pong 往返延迟、最后云端事件及距今时间、最近提交与最终转写的条目编号。原连接超时、发起重连和新连接就绪共用 timeout_id。Pong 延迟取现有心跳观测，尚无测量时为空。

Python 3.8 专项 50 项通过，包含模拟提交后回复启动超时及诊断字段。真实云端发生超时时的日志待实机复验。

---

# 2026-12-10 Task 1 声纹生效前后的补答条件

普通咨询及独立验收的 Qwen smart_turn_v2 会话共用补答规则。同一连接内同一 item_id 收到 turn_invalid 和通过问句规则的最终转写，且尚未提交或开始回复时，使用转写触发一次语音补答。园区词、称呼和声纹状态均已从条件中移除。Python 3.8 专项 49 项通过，覆盖未启用声纹时「今天的天气怎么样？」触发一次、两种事件顺序、含糊短句和已提交轮次。此次条件调整待现场验收。

---

# 2026-12-10 Task 1 无效轮次补答与声纹采样复算

Qwen Task 1 普通咨询和独立入口在 smart_turn_v2 中按连接及 item_id 匹配 turn_invalid 与最终转写。当前轮尚未提交或回复且文字能通过问句规则时，将转写作为用户文本发给当前 Qwen 会话并请求一次语音回答。声纹生效前要求园区相关词或明确称呼。Enter 仍为测试标记。环境转写和含糊短句只记录。声纹生效仅代表增强会话状态。

14:40 整场 5114 帧按原有发帧时序输入真实 Qwen，模拟扬声器及问答状态机实际上传 4435 帧。48.800 秒复现 turn_invalid，49.129 秒触发一次补答，50.020 秒收到首包。全场五次正常提交及一次补答，共六个回复。补答复测关闭声纹，现场采播与声纹会话补答待验收。Python 3.8 专项 49 项通过。

同一场按上传索引与事件顺序离线重跑原声纹采样器。前两次提交累计采集窗口超过 8 秒，上一次开启聆听后的零散声音进入缓存。第三次通过，有效语音 1.68 秒。第四次只有 1.10 秒，低于 1.2 秒门槛。最终 1 个样本，累计 1.68 秒，低于至少 2 个样本及累计 4.5 秒的要求。证据位于该场次 enrollment-audit.txt 和 invalid-recovery-replay/result.json。

---

# 2026-12-10 Task 1 声纹样本不足时继续问答

14:40 实机首轮 server_vad 应答成功，随后切换 smart_turn_v2。产业问题两次漏答，一次云端标记 turn_invalid，一次返回环境转写。另一次楼层问题已提交，但回复内容与最终转写不符。末轮便利店回复刚开始播放，四个提交轮次用尽而声纹只接受一个 1.68 秒样本，独立验收入口因 insufficient_samples 提前退出。整场录音已保留。

独立入口收到 insufficient_samples 后提示继续普通问答，用户停止时仍记录声纹未通过及原因。Python 3.8 专项 16 项通过，包含样本不足后可以继续交互的回归。待再次人工按 Enter 验收实际播放和声纹。真机 DSP 最长排队约 4.52 秒，漏答与 DSP 积压的关系待整场时序对照。

---

# 2026-12-10 Task 1 单次提问标记与整场录音复现

独立测试按 Enter 启动。随后每题开口前按一次空 Enter。下一次标记会结束上一条尚打开的标记并开始新标记。标记只用于日志定位。Qwen 默认保存会话全程的原始、降噪、AGC、上传和播放音轨及帧索引。后续离线复测使用整场录音和原发帧时序，保留背景声、停顿和会话切换。

11:51 实机的 turn_invalid 出现在语义判停切换后、声纹切换前，也在声纹切换后出现。云端撤回了轮次，转写仍可到达。Python 3.8 专项 27 项通过，单次标记实机使用待验收。

---

# 2026-12-10 Task 1 混合判停真机验收入口

在独立咨询入口传入 `--hybrid-endpointing`，按 Enter 启动。M260C 混音经 DPDFNet 和 AGC 上传，首轮使用 Qwen server_vad（800 毫秒）。首轮播放排空后建立 smart_turn_v2 会话，同步首轮问答并重新聆听。该入口默认关闭声纹以匹配连续回放条件，可通过 `--verify-voiceprint` 加测。正式 Task 1 仍使用原配置。

每次提问前后用空 Enter 标记。诊断保存原始、降噪、AGC、实际上传及扬声器音轨和时间索引。切换事件记录耗时、历史条数，失败记录连接、会话初始化、历史同步或交接阶段。用 qwen.dialog_ready 核对首轮，用 qwen.semantic_turn_ready 核对切换。

使用接入后的 QwenM260CSession 回放 11:26 完整录音全部 2394 帧，按原时序输入，状态机实际上传 1934 帧。首轮及后两轮均提交并收到回复，25.194 秒完成切换并同步一组问答。云端真实，麦克风以录音代替，扬声器模拟播放时长。证据在场次目录 continuous-hybrid-acceptance/result.json。Python 3.8 专项 37 项通过，模型和串口可见，实机采播与实时 DSP 待人工验收。

---

# 2026-12-10 Task 1 首问复测口径

11:26 真机持续会话已启用 DPDFNet 和 smart_turn_v2。Qwen 完整转写首问，但将其记为环境语音，重问后才提交和应答。真机排查以连续会话的音轨、帧时序和事件为依据。

server_vad 按声学静音判停。截取问句、重排上传时序和补静音会改变判停条件。历史截片结果仅用于排查音频可识别性，从首问验收依据中撤下。后续 server_vad 如需对照，使用完整连续输入并保留开口前背景、自然停顿和原始发帧时序。

---

# 2026-12-10 Task 1 恢复聆听降噪

正式 Task 1 与独立 Qwen 测试在人工按 Enter 后按配置使用 M260C 混音 → DPDFNet → AGC → Qwen smart_turn_v2。退出词使用降噪后、AGC 前的音频。

11:17 漏答场次的原始收音通过当前 Frontend 处理，再按 20 毫秒帧发往三个新 Qwen 会话。三次均提交并收到首包及完整回复，两次在回复结束前收到最终转写，内容均为完整问句。提交到首包 0.029–0.737 秒。离线处理 10.208 秒音频耗时 5.742 秒。上轮原上传 PCM 的两个判停模式均无提交。证据在该场次 cloud-replay-restored/results.jsonl。Python 3.8 专项 49 项通过。现场实时采集、DSP 队列与声纹验收待人工复测。

---

# 2026-12-10 Task 1 恢复全程语义判停

正式 Task 1 与独立 Qwen 测试由人工按 Enter 启动。M260C 经 AGC 和上传队列进入 Qwen，普通会话从首问起使用 smart_turn_v2，首轮播完继续使用同一条连接，声纹注册完成后按原流程切换到增强会话。独立测试保留逐轮标记与音轨。Python 3.8 专项 47 项通过，实机待用户复测，可用 qwen.dialog_ready 中的 turn_detection.type 核对首轮配置。

---

# 2026-12-10 M260C 上传队列积压

11:00 真机堆栈确认 M260C DSP 线程向已满的 100 帧队列写入时抛出 queue.Full，会话在 21.931 秒退出。该场 DSP 排队最长约 2.21 秒，退出后出现 SSL 清理异常。

M260C 采集 → DSP → 上传队列 → Qwen 的上传循环在积压时临时缩短发帧间隔，追上实时采集后恢复正常节奏。队列仍满时淘汰最旧帧并在 events.jsonl 记录 capture.uplink_queue_drop 和丢弃帧序号，result.json 累计丢帧。本轮 Python 3.8 专项 53 项通过，包含队列满时继续接收新帧的回归。实机长时间问答与声纹验收待人工 Enter 启动。

---

# 2026-12-10 Task 1 空白异常诊断

异常消息为空时，终端和 events.jsonl 现在显示异常类型，日志额外记录文件名、行号和函数名。10:57 真机失败前 M260C 仍收帧，上传持续到 19.925 秒，19.944 秒会话报错。云端无语音开始或提交，扬声器音轨为空。旧日志缺异常类型和栈位置，退出后的 SSL 异常不能定位最初故障。专项通过，下一次人工 Enter 真机测试验证新增字段。

---

# 2026-12-10 Task 1 独立真机测试逐轮取证

独立 Qwen 测试按 Enter 启动，默认在本机私有实验目录同时保存 M260C 原始收音、上传 PCM、扬声器音轨、音频帧索引和云端事件，声纹注册可同时验收。每次提问前后用空 Enter 标记。同一时间轴可核对采集、上传、云端提交、回复和播放。正式入口沿用现有诊断设置。

10:32 真机日志确认本地录到产业问题，两种判停均漏提交，只有「你好，你好」得到回复。此前录音复测直接注入上传队列，只覆盖后半段链路。旧真机轮次缺实际上传音轨，漏判原因待逐轮证据确认。Python 3.8 专项 35 项通过，录音与声纹并行的现场验收待人工启动。

---

# 2026-12-10 Task 2 讲解双唤醒

**功能与链路**。人工按 Enter 启动 Task 2，播放讲稿时 M260C → 原 LocalVQE AEC → 本地 SeACo → 导览打断及提问。豆包、Qwen、StepFun 共用完整“小波小波”匹配，热词只传完整短语。两秒识别窗口内忽略分字空格，有有效时间戳时相邻匹配 token 间距上限为 600 毫秒。时间戳不可用时仍要求同一转写包含完整短语。回车可打断，AEC 沿用原配置。旁路诊断启用相同的唤醒规则，命中只写日志。

**本轮复测**。用本地 SeACo 对 4 段历史 point1 AEC 输出（129.552 秒）做新旧对照。以 Enter 标记后 3 秒内开始的匹配为标记命中，录音范围内 8 个标记两版均命中 7 个，另有 1 个标记在录音结束之后。标记窗外命中从 6 次降至 4 次，全部命中从 14 次降至 11 次。标记窗外命中未逐一核实来源。逐窗转写与命中保存在本机状态目录 `experiments/task2-strict-wake-6rJEt7/results.jsonl`。Python 3.8 专项 55 项全过，单元回归 763 项中 762 项通过，既有旧导览音频包缺失或过期仍报错。Task 2 资源预检和诊断工具帮助入口通过。

**待现场验收**。完整无人讲话的讲解播放和真人即时打断。诊断入口为 `python test/diagnostics/audio/collect_wake_during_tour.py --detect-wake`，须人工按 Enter 开始录放。

---

# 2026-12-10 Task 1 首轮声学判停、后续语义判停

**功能与链路**。正式 Task 1 或独立测试手动按 Enter → M260C/AGC → Qwen 首轮 `server_vad`（800 毫秒）→ 首轮回答播完 → 新建 `smart_turn_v2` 会话并同步首轮问答 → 恢复聆听。两条连接共用声纹采集器，连续保留采样阶段。后续声纹候选会话继续使用语义判停。

**复测**。历史首问在三次真实 Qwen 会话中均收到音频，三次都同步了一组问答并切换语义判停。开启声纹的两场均从后续问题接受两个样本，完成注册、OSS 临时对象清理和声纹会话切换。一场切换后的录音只有转写，无匹配提交。另一场在切换后重放已提交过的两段录音，均应答。复测用录音和模拟扬声器时长，实机待验收。追加复测退出时 Python 3.8 记录一次 SSL 清理异常。回放 `http://100.101.36.77:8769/hybrid.html`。

**回归**。专项 34 项通过，单元回归 762 项中 761 项通过，唯一错误仍为旧导览音频包缺失或过期。

---

# 2026-12-10 恢复 Task 1 语义判停并对照复测

**功能**。正式 Task 1 和独立测试在人工按 Enter 后使用 `smart_turn_v2`。继续使用聆听切换后提示就绪、分阶段超时和重试提示。普通咨询与声纹候选会话均使用语义判停。

**链路与复测**。12 月 9 日 22:54 的同一段首问上传音轨 → 更新后的 Task 1 问答状态机 → 真实 Qwen 新会话。五轮均在就绪后上传首帧，随后收到环境转写。每轮观察 12 秒，均无提交、回复创建或音频。四轮声纹开启，一轮关闭。上一轮 `server_vad` 用同一片段五轮均收到回复音频。当前语义判停配置下，单靠就绪和超时修改仍会复现这段录音的漏答。音轨直接注入上传队列，现场采集、DSP 和扬声器待实测。结果页 `http://100.101.36.77:8769/smart-turn.html` 已验证 HTTP 200。

**回归**。Python 3.8 专项 56 项通过。单元回归 762 项中 761 项通过，唯一错误仍为旧导览音频包缺失或过期。

---

# 2026-12-10 任务一首问就绪、超时恢复与录音复测

**功能**。正式问答与独立测试仍由人工按 Enter 启动。云端会话建立、本地设备初始化及聆听切换完成后提示提问。首轮提交后等待响应创建 25 秒，后续轮 12 秒，内容等待 25 秒。显式搜索等待 60 秒。提交确认、内容和播放按阶段记录。超时后关闭旧连接，重连并播放本地重试提示，再开放收听。

**链路**。Task 1 正式入口与独立测试 → M260C 混音及 AGC、退出词检测 → Qwen Realtime 普通咨询 `server_vad`（800 毫秒）→ 音频入播放队列。普通咨询跳过聆听 DPDFNet。启用聆听降噪的路径在开麦前用静音预热并重置。声纹默认开启，候选会话仍用 `smart_turn_v2`。

**已有证据**。12 月 9 日 22:54 旧场次的第一次提问只有环境转写，重问才提交。23:37 场次未保存麦克风音轨。本轮用 22:54 场次上传音轨第 10–15 秒做对照，旧模式复现环境转写且未提交，新模式 5/5 返回音频，提交至首包音频 0.095–0.910 秒。更新后的状态机对接真实 Qwen，声纹开关各一次均完成首问，收音与播放为测试替身。Python 3.8 专项 56 项全过，单元回归 762 项中 761 项通过，唯一错误仍是旧导览音频包缺失或过期。M260C 实机立即提问、重试提示实播及声纹采样交接待现场验收。复测音频和时序位于本机状态目录 `experiments/task1-cold-start-retest`。

---

# 2026-12-10 任务一默认声纹与身份回复

正式 Task 1 和独立问答测试均在人工按 Enter 后启动。Qwen 咨询默认启用单访客声纹，自动判停且默认关闭音频诊断，无需设置额外授权变量。普通会话从 M260C 采集素材，经私有 OSS 临时对象注册候选会话，回答播完后交接，注册失败继续普通问答。三个供应商的咨询提示词统一使用内部称呼“小波”，仅在问身份、名字或要求自介时使用固定身份句，并禁止在回复中说出自己的名字。

已有独立测试完成注册、切换和切换后应答。本轮 Python 3.8 单元回归 759 项中 758 项通过，唯一错误为旧版导览音频包缺失或过期。正式入口按新默认值的实机声纹交接和云端身份回复待现场验收。

---

# 2026-12-09 任务一 Qwen 首问漏答和收音积压

任务一正式咨询和独立测试在自动判停时使用 `consultant_turn_mode=server_vad`，云端静音阈值 800 毫秒。M260C 混音经 AGC 上传，退出词检测使用混音原始帧，沿用工作区中咨询聆听跳过 DPDFNet 的改动，以减轻 DSP 积压。现场仍按 Enter 授权开始。取得访客授权后可从普通会话采集声纹素材，注册成功的候选会话使用 `smart_turn_v2`，在回答播放结束后交接。

真实 Qwen WebSocket 回显模式和阈值。用本地合成英语首问以 20 毫秒帧实时上传，无显式提交，云端在 3.227 秒判停并提交，3.462 秒收到首包回复音频。专项回归 48 项通过。Python 3.8 环境单元测试 759 项中 758 项通过，唯一错误是旧导览音频 bundle 缺失或过期。现场 M260C、扬声器、退出词、DSP 队列和真实声纹交接仍待人工 Enter 启动验收。

---

# 2026-12-09 监控流程文档与Mac启动器修复，准备上传

用户已确认Mac启动器可用，并要求将当前工作上传云端。tools/navigation/README.md开头现在分别说明Windows SSH X11、Mac浏览器监控与共享的main初始化流程。原Mac socket路径实机仍过长，现改为用户专属、拒绝符号链接/异主目录的/tmp/gbm-UID/20位哈希，control-path仅存路径供停止连接使用；预留OpenSSH临时后缀。另修复macOS Bash3.2对$(...)内heredoc/case的解析问题，将远端heredoc移至remote_prepare函数。用户实机回复“可以”。8项启动器测试通过，含长HOME路径、远端脚本语法、重复隧道复用、失败不打开浏览器和私有URL不输出；未运行机器人音频/运动。用户Qwen speech_rate=1.2改动保留。下面较早条目中的长HOME socket路径说明已被本条取代。 上传前按文档执行全量unittest discover -s test -t .：775项中4个集成测试报错，均仍调用已归档service=tour（test_ros_managed_lifecycle/test_tour_lifecycle），相关入口与测试本次未改；不为通过测试恢复旧入口。日志/tmp/guidebot-pre-push-tests-correct.log。当前单元测试discover -s test/unit -t .全部735项通过，日志/tmp/guidebot-pre-push-unit.log。

---

# 2026-12-09 Mac/Windows本地一键监控启动器（默认unitree）

用户批准简化方案并说明所有本地已有SSH别名unitree。新增tools/navigation/clients/Open-GuideBot-Monitor.command、Open-GuideBot-Monitor.ps1及双击.cmd包装，均独立可复制到本地，无需本地clone或Python。默认remote repo ~/GuideBot-UniTree，可用--repo/-Repository覆盖；远端bootstrap查找本账户/opt的GuideBot Python。Mac使用私有SSH ControlMaster（短路径~/.guidebot-monitor/unitree/ssh-%C，避免macOS Unix socket路径长度限制），复用隧道、端口自动避冲突、私有URL只在变量中传给open，不打印密码。Windows支持SSH密码，准备后弹出独立ssh隧道窗口认证，验证PID+启动时间复用自己的隧道；.cmd仅本次PowerShell进程Bypass策略，不改全局；未在Windows实机/PowerShell运行，机器人上无pwsh。两端都显式绑定127.0.0.1，不误用任意已占用端口。

远端tools/navigation/prepare_monitor.py为显式一键准备入口，不改变main被动前置检查：依赖先检查，正确栈复用，不存在才后台启动当前地图栈；检查scripts/config/runtime/routes挂载属于当前checkout，其他checkout明确拒绝、不停止替换。复用/启动本用户浏览器监控，端口优先existing，缺省fk6080/kwx6081/lxy6082。--connection-info是本地脚本私有协议，startup日志stderr，stdout仅port/url标记（含VNC密码，不人工粘贴）。不运行main、不发布point/目标/速度、不启动速度桥、无云API/音频。依赖缺失不自动安装，说明给出一次性用户私有browser组件setup；其他账户环境仍须已配置。源NoMachine仍归档，不恢复。

6项准备/跨checkout拒绝/启动边界/Mac实际Bash配fake ssh-nc-open端到端测试通过/tmp/guidebot-monitor-launcher-tests.log：含单引号+命令替换样式repo安全引用、重复两次仅建一次隧道、失败不打开网页及不泄露URL到控制台。远端bootstrap已在真实当前栈/监控上执行并返回有效私有连接信息（值隐藏），未重启栈或移动机器人。完整733项回归通过/tmp/guidebot-monitor-launchers-all.log；随后显式loopback绑定和启动后checkout重核由6项针对性测试再次通过。Mac尚未实际双击/Windows尚未实际运行，需用户下载本地验收。clients/README.md含scp命令与关闭隧道。未提交/推送。

---

# 2026-12-09 Mac浏览器监控已适配现有Nav2并真实渲染

用户问Mac应如何使用，因XQuartz实测OpenGL1.4不满足RViz要求，为其实现机器人本地渲染+浏览器传图。新增GuideBot/navigation/browser_monitor.py与tools/navigation/browser_rviz.py start/status/stop，复用已存在的用户私有browser-rviz组件与现有Humble镜像，无安装/依赖变更。旧test/tools/navigation/browser_rviz.py会拉起独立旧导航/传感器和ROS域，未直接使用；只复用其RFB无键鼠验证工具，旧文档顶部标历史。

新工具先require手动现有定位栈，启动用户私有Xvfb/Fluxbox/x11vnc/websockify+viewer容器，ROS_DOMAIN_ID42/同Cyclone读取现有导航图，不起另一套Nav2/传感器、不发键鼠/initialpose/目标/速度。HTTP只127.0.0.1:6080，VNC仅本地且随机8字符密码，url口令fragment/私有Xauthority在700状态目录，秘密文件600，未在聊天/工具输出暴露。状态目录~/.local/state/guidebot/navigation/rviz-monitor/current，支持stop清理自己创建进程/容器，导航栈不停止；NoMachine不恢复/重启。main.require_rviz新增确认人工已运行且归本用户的browser worker+viewer容器路径，先用它通过前置检查，不要求DISPLAY/XQuartz；未启动浏览器时仍保留原X11。point选择与人工启动约定不变。

已真实启动fk浏览器监控，当前保持运行供用户使用：端口6080，目录desktop-j31g4xpf（用status/current核对而非写死）。RViz日志OpenGL4.5，读到实际454×395地图；noVNC RFB认证/1600×1000完整帧接收通过，错误密码拒绝；浏览器截图实际查看地图渲染，无键盘鼠标事件。地图shader日志警告但像素图已确认地图可见；扫描仍缺map TF，因为尚未做用户point初始化。没有移动机器人、没有调用云API。Mac尚需用户SSH转发6080并open从current/url读取的私有URL；随后普通SSH/VSCode可main，不需要XQuartz。

说明test/docs/browser-rviz-current.md包含完整Mac隧道/打开命令及边界。5项新browser状态/归属/不自动起栈测试+main前置测试共27通过/tmp/guidebot-browser-monitor-tests.log；完整727项回归通过/tmp/guidebot-browser-monitor-all.log。main --check通过。未提交/推送。

---

# 2026-12-09 XQuartz间接OpenGL实测1.4：RViz最低1.5，不是命令错误

用户重开脚本后Exit133/新后台PID再次消失。/tmp/guidebot-rviz.log首个有效错误为OpenGL 1.5 is not supported，后续OgreWindow already exists是重试中的内部窗口残留，不是用户开了两个窗口。扩大只读probe_glx.py：创建不可见1x1 GLX pixmap绑定上下文，glGetString(GL_VERSION)实测“1.4 (2.1 Metal - 90.5)”。之前仅GLX1.4/indirectcontext=true不能证明OpenGL版本或RViz兼容；用户+iglx已生效仍无法提高这条协议能力。没有尝试伪造MESA_GL_VERSION_OVERRIDE或继续反复RViz启动。

run_rviz_viewer.sh改为在同环境先运行probe_glx.py --require-rviz；已知实际OpenGL<1.5时明确报错退出2，不再进入100次初始化崩溃；无法获得版本但上下文存在时不假称版本不足，由RViz继续验证。补HOME/XDG_RUNTIME_DIR到可写/tmp路径，消除UID无passwd导致//.rviz2目录错误。rviz_render_error识别OpenGL1.5错误而不反复建议enable_iglx。真实手动脚本对同SSH代理测试：x11true/contexttrue/OpenGL1.4，立即清晰退出2，无可见新窗口/无运动，导航仍运行。版本解析测试锁定实测字符串前导1.4不可被括号2.1误判；共23项通过/tmp/guidebot-xquartz-version-tests.log，bash语法/diff通过。

当前Mac原始XQuartz SSH方案已证实不满足该RViz/OGRE最低要求。若继续实现Mac监控，需要用户决定允许服务器端渲染再传图（浏览器/VirtualGL等）或其他兼容RViz环境；不得宣称仅开iglx已修好，不得擅自恢复已归档NoMachine。未变导航算法/人工栈启动/point初始化；未调用API或运动。未提交/推送。

---

# 2026-12-09 XQuartz重启后间接GLX已恢复

用户贴Mac defaults=1、Xquartz进程+iglx/+extension GLX，并说明使用Mac终端非xterm。确认不必使用xterm，标准Mac终端/VS Code本地终端ssh -Y均可。机器人端检测到两个有效同UID转发localhost10/11；仅做不建窗口的独立GLX探针，两者均x11=true、GLX1.4、rgba_visual=true、indirect_context=true、errors0，说明用户此次重启后服务器已允许基本间接GLX，覆盖前条失败状态。未随机选择多会话启动窗口。为SSH专用run_rviz_viewer.sh追加LIBGL_ALWAYS_INDIRECT=1（保留软件渲染），避免GL尝试直接渲染；bash -n/diff检查通过。当前无localhost viewer残留，下一次手动rviz会使用新设置。完整RViz地图渲染尚待用户在目标SSH会话重开验证，导航栈未重启，未发送位姿或运动；未提交/推送。

---

# 2026-12-09 XQuartz RViz Initializing后退出：独立GLX探针失败

用户手动启动导航+SSH X11 RViz后Initializing消失。/tmp/guidebot-rviz.log确认100次GLXContext/OpenGL创建失败后RuntimeError退出，当前对应guidebot-rviz-1002-localhost_10_0容器已自动删除；导航guidebot-nav-guard仍正常。没有停止/重启导航或NoMachine。rviz2 --help（离屏临时容器）无--opengl命令行选项，不能建议不存在参数。

新增只读test/tools/navigation/probe_glx.py，经临时Xauth/当前SSH localhost:10.0在同image以LIBGL_ALWAYS_INDIRECT=1执行（不建窗口不发送任何位姿/运动），输出x11=true、glx_available=true、glx_version[1,4]、vendor SGI、rgba_visual=true、indirect_context=false、x11_errors1。说明SSH连通/GLX扩展存在，但XQuartz拒绝基本间接上下文；不能靠等待地图或发送point修复。需要用户Mac本机检查enable_iglx和XQuartz实际启动参数、彻底退出/重开XQuartz后重建SSH，机器人端无法代改Mac服务。不能声称已证实该偏好一定关闭，或开启后一定解决版本兼容。未改导航配置/模型代码、未调用API。脚本可复用作为后续对照探针。

---

# 2026-12-09 统一手动导航栈与SSH X11；NoMachine联动归档

用户明确归档NoMachine，所有用户统一最初转发方案：先人工开栈与RViz，才启动main，保留当前point初始化。归档至archive/legacy/nomachine-monitoring-20261209：NoMachine诊断/恢复/安装脚本、平台用户monitoring.json、专属测试，以及旧initialization与测试的完整快照。当前代码无NoMachine/用户名平台分流/恢复调用/桌面快捷方式生成。没有卸载/停止系统NX或GDM，之前root-owned helper/sudoers仍可能存在但现役代码不再引用；归档README明确残留状态，不宣称撤销或卸载。

GuideBot/navigation/stack.ensure_navigation与require_navigation统一仅验证已运行容器地图/地图服务器/AMCL，不再Popen；录点/试走同样要求人工启动定位栈。initialize_navigation先require_navigation→require_rviz（只检查当前/同用户唯一SSH X11显示上的已开窗口及已知GLX错误），通过才询问0/1/2/3、y、Enter默认初始位置。默认None/1→point0、2→point1、3→point2不变，先AMCL/TF确认再等规划节点ready，最后main原Enter授权任务不变。缺栈或窗口明确报手动命令，绝不自动启动。--check仍纯资源检查。tools/navigation/open_rviz.py保留为显式人工开窗工具，先验证已有栈；原run_guard... start地图/rviz脚本保留，通过独立当前用户显示容器修复跨checkout认证，不隐式NX。建图显式SLAM流程保留，文案统一SSH X11。

当前绑定地图lab_20261130。建议终端1在同一checkout手动bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130；终端2经ssh -Y(Mac/XQuartz)或ssh -X(WindowsXServer)连接，手动rviz（可后台运行），确认正常画面后在该终端python main.py选择初始point。tools/navigation/README.md改为权威逐步流程，README和验收文档顶部同步覆盖历史自动化描述。保留用户Qwen语速等其他未提交改动。

34项导航/人工前置/不自动launch/point初始化/录点工具回归通过/tmp/guidebot-manual-x11-tests.log；完整719项回归通过/tmp/guidebot-manual-x11-final.log。未启动/停止真实导航栈、GUI、NoMachine或机器人，未调用API。未提交/推送。

---

# 2026-12-09 VS Code接用已建立SSH X11与XQuartz GLX失败

用户Mac ssh -Y/xdpyinfo通过但main报Windows监控无X11。读代码确认load_dotenv override=False，nav_environment保留DISPLAY/XAUTHORITY；定位同用户仍运行的bash进程DISPLAY=localhost:10.0，原始/清理环境的xdpyinfo均通过。未证明同一进程的环境被覆盖，旧报错未带DISPLAY无法确认main是否来自另一VSCode终端。先用新回归重现“当前无DISPLAY但同用户已有有效转发”旧代码失败，再增加ssh_forwarded_environments：仅同UID、localhost/127.0.0.1:端口显示，绝不选择NoMachine :1001；当前会话优先，失效时测试候选，唯一可用自动复用并告知保持SSH/XQuartz开启，多个可用则明确要求用户选择，错误打印实际DISPLAY/xdpyinfo原因。windows模式保留用户当前fk=windows配置，测试改用临时monitoring fixture不依赖用户实际配置。

真实探测从无DISPLAY agent环境复用localhost:10.0成功；真实ensure_rviz在Mac XQuartz创建了RViz窗口，但日志持续OpenGL/GLXContext创建失败。已关闭本轮自己创建的失败viewer guidebot-rviz-1002-localhost_10_0，未影响NoMachine viewer/导航栈。新增rviz_render_error读取当前用户/display容器日志；已有窗口渲染失败不报可用，新启动窗口需稳定2秒且无已知GLX错误。提示用户在Mac本机defaults write org.xquartz.X11 enable_iglx -bool true后彻底重开XQuartz并重建ssh；此客户端动作无法在机器人代做，画面渲染仍待后续验收。没有设置初始位姿或运动。

25项初始化/复用/多会话/错误诊断/GLX拒绝测试通过/tmp/guidebot-x11-vscode-tests.log；完整726项回归通过/tmp/guidebot-x11-vscode-all.log。用户环境的dotenv首行警告未修改，非本次已验证X11故障根因。未提交/推送。

---

# 2026-12-09 fk专用恢复权限已安装确认

用户执行更新后的install_nomachine_recovery.py并回复已更新。sudo -n -l已核实当前系统的固定NOPASSWD恢复规则仅fk；/usr/local/libexec/guidebot/nomachine_headless.py与仓库当前仅接受fk版本SHA256一致。kwx/lxy代码监控路径仅Windows X11，不会调用或回退NoMachine。此次安装未重启桌面；下方“系统仍可能保留旧权限/待执行”的历史记录由本条覆盖。

---

# 2026-12-09 Windows X11与Mac NoMachine监控按用户隔离

用户明确NoMachine只保留fk，kwx/lxy恢复最初Windows X11方案，代码两套路径互不影响。新增GuideBot/navigation/config/monitoring.json：fk=mac，kwx/lxy=windows，其他用户默认windows。ensure_rviz按模式分流：Windows windows_environment只验证当前SSH的DISPLAY/XAUTHORITY，不扫描/proc找NX、不wait_desktop、不recover、不生成机器人桌面快捷方式；缺X11时报ssh -X/MobaXterm/WSLg步骤，不回退NX。Mac维持fk NoMachine无头恢复60秒等待与现有窗口复用/桌面图标。两路径共用独立当前UID/display的RViz viewer容器和同ROS域；原run_guard...sh rviz命令保留，Windows从有DISPLAY的X11 SSH中运行。没有重启服务、没有影响当前fk桌面或WindowsSSH。

recover_desktop代码入口仅fk，源恢复helper同样仅接受fk。安装器sudoers_rule从fk/kwx/lxy改为只fk；需用户再次sudo执行install_nomachine_recovery.py覆盖现有系统规则/更新root helper，当前系统仍可能保留上一轮三用户手动执行权限，不要声称已撤销。Windows代码路径已经保证不调用它。工具README与根README写明两套命令及单机器人任务控制仍互斥。

24项分流/窗口/固定授权回归通过/tmp/guidebot-monitor-modes-tests.log；完整722项回归通过/tmp/guidebot-monitor-modes-all.log。未连接真实Windows X Server，Windows路径由环境隔离与不得调用NX的测试验证；Mac窗口上一轮真实启动确认。未提交/推送。

---

# 2026-12-09 RViz跨用户/跨checkout显示修复与桌面入口

用户确认安装自动恢复权限，反馈main打印RViz已打开但实际无窗口，并允许桌面点击入口。sudo -n -l核实fk固定命令已授权，root-owned系统helper存在（安装器源为fk/kwx/lxy三用户固定规则）。日志No protocol specified；当前guidebot-nav-guard为UID1001，挂载来自/home/kwx/GuideBot-live-A-7933f83，而fk当前repo写入的600认证文件不在该容器/work/runtime中。测试旧docker exec默认UID/换fk UID均XOpenDisplay失败，证明仅改UID不够。独立docker run挂载自己认证文件、X11 socket、配置并按当前UID执行XOpenDisplay探针成功。

新增runtime/navigation/g1_nav2/scripts/run_rviz_viewer.sh，由原stack脚本rviz动作委派；每用户/显示器独立guidebot-rviz-<uid>-<display>容器，现有guidebot-nav2:humble镜像、host网络/ROS_DOMAIN_ID42/同Cyclone配置，不启硬件桥或修改导航容器。cookie临时文件600、不输出cookie，生命周期后清理。ensure_rviz以xwininfo检测当前桌面真实窗口，取代1秒进程存活就报成功；失败记录rviz.log并明确报错，不再假成功。已真实启动fk监控容器并检测到RViz窗口/地图话题接收，未发送初始位置、导航目标或机器人运动。日志仍有缺TF导致激光排队（未初始化定位）与软件GL地图shader警告，未据此更改地图或定位；截图工具超时，不能声称完成画面内容验收。

新增tools/navigation/open_rviz.py（--help不启动服务）：独立启动/复用地图定位栈并打开监控，既不初始化位置也不发送目标。main.ensure_rviz为当前用户自动生成Desktop/GuideBot-RViz.desktop及应用菜单入口，使用当前解释器/checkout；尝试gio信任标记。已为fk真实创建图标，kwx/lxy运行含本更新的main后各自创建；未越权写其他用户桌面，也未修改他们独立checkout。单个共享NoMachine无头桌面属恢复调用者，未声称三人独立同时远程桌面。29项导航/窗口确认测试通过/tmp/guidebot-rviz-viewer-tests.log，完整717项回归通过/tmp/guidebot-rviz-viewer-all.log。未提交/推送。

---

# 2026-12-09 main自动无头恢复与三用户固定免密权限（安装待用户sudo）

用户确认nomachine_headless.py --apply解决黑屏，要求main无可用桌面时自动执行该恢复并提示60秒内连接，随后补充fk/kwx/lxy均免密。已将wait_desktop默认120→60：先检查可访问桌面，存在直接复用；缺失则只执行一次sudo -n /usr/bin/python3 -I /usr/local/libexec/guidebot/nomachine_headless.py --apply，恢复完成后再开始60秒桌面发现等待/提示。恢复失败明确停止，不盲目循环重启。已有可用虚拟桌面会直接继续，不额外验证Mac客户端网络连接状态。

test/tools/deployment/install_nomachine_recovery.py需用户sudo执行一次：验证三个账户，复制stdlib-only恢复程序到root拥有0755系统目录，使用visudo校验后发布/etc/sudoers.d/guidebot-nomachine（fk,kwx,lxy只可免密执行上述固定-I/--apply命令，不可执行仓库脚本或任意root参数）。main检查helper及全部祖先root拥有且不可被其他用户写。恢复程序从sudo设置的SUDO_USER选择DisplayOwner（白名单fk/kwx/lxy），60秒提示也使用当前用户。恢复仍会影响共享NoMachine连接，无头配置与回滚备份沿用已验证方案，不自动禁用GDM开机服务。安装器自身不重启服务。当前账户sudo -n要求密码，因此系统授权尚未安装，等待用户执行一次sudo安装后再检查root权限/规则；不要宣称已安装。

17项初始化/多用户配置/固定授权回归通过/tmp/guidebot-auto-headless-tests.log；临时规则visudo -cf语法通过，未写系统sudoers或重启桌面。未提交/推送。

---

# 2026-12-09 NoMachine黑屏诊断与可回滚无头试验（尚未应用）

读取用户sudo采集/tmp/guidebot-nomachine-root.json：NoMachine开机曾DNS解析license.nomachine.com失败并标离线授权过期，但当前getent/curl已可达，nxserver --subscriptioninfo返回valid subscription，不能把启动时历史错误当作当前已确认根因。Xorg记录DFP0/DFP1断开、NULL模式640x480，当前仅gdm greeter，无fk图形桌面；NX fk会话成功连接物理显示但黑屏。其他用户转圈的确切直接原因尚未锁定。准备test/tools/deployment/nomachine_headless.py：默认只打印计划；--apply需sudo，备份/var/backups配置+GDM活动状态，临时stop gdm后设置CreateDisplay1、DisplayOwner fk、1920x1080并nxserver --restart。断全部NX/图形会话，SSH保留；不修改Xorg/驱动、不禁用GDM开机服务。失败尝试自动恢复，可--rollback备份目录。仅适用于当前开机试验，成功后再讨论持久化/多用户策略，不能宣称已修复。配置去重/幂等验证通过，系统配置与服务尚未修改。用户须在SSH自行sudo执行并从Mac重连验收。

---

# 2026-12-09 桌面登录等待与GDM状态诊断

用户main导航初始化报找不到桌面。直接执行desktop_environment复现；ps/loginctl显示只有gdm的gnome-shell/nxnode和root Xorg(:0)，无fk图形桌面，fk .Xauthority零字节。DISPLAY=:0用gdm auth测试仍No protocol specified，/run/user/124受限；因此当前是NoMachine连接GDM登录界面，不是fk已有会话被遗漏。不能用sudo拷贝gdm cookie或开放xhost绕过。新增DesktopUnavailable及wait_desktop(120)：main定位栈就绪后若无当前用户可访问桌面，提示在NoMachine内登录相同用户的Ubuntu桌面，并每2秒重新发现，最多120秒，成功后自动RViz继续；Ctrl+C取消，超时明确报错。已有可用桌面立即复用。专属12项测试通过/tmp/guidebot-desktop-login-tests.log，包含登录后继续和超时不启动RViz；未实际打开GUI或发送定位/运动指令，待用户登录后现场验收。未提交/推送。

---

# 2026-12-09 任务一结束仅接受完整“小波小波”

用户确认静息双词效果后要求只把任务一结束条件改为完整双词，其他场景保留单“小波”。新增task/consultant/wake.py configure_exit：复制阶段audio配置，设wake_words=['小波小波']，wake_hotwords='小波 小波小波'。正式TaskConversation._wake_stage仅task=consultant且listening=True调用，wait_wake(False)不变；独立tools/task1:consultant/test_conversation.py使用同一配置函数。M260C WakeWord支持可选wake_hotwords覆盖，防止只改接受关键词却自动生成四连词ASR提示。其他会话不传此字段，维持原行为；全局wake_words.txt仍小波，导览interrupt_wake_words仍小波。聆听结束的ASR严格匹配/异步迟到结果/回复不打断机制不变。修正正式任务一聆听阶段ready提示。

专属新2项+任务一独立测试/静息双词/正式任务/导览单词回归共31项通过/tmp/guidebot-task1-double-exit.log；完整708项回归通过/tmp/guidebot-task1-double-exit-all.log。未调用API/启动录音/机器人，未提交/推送。用户使用原main.py或独立任务一问答工具重新启动验证。

---

# 2026-12-09 静息完整“小波小波”唤醒采集测试

新增tools/task1:consultant/test_idle_wake.py，首Enter授权后不连接云端/播放/导航，只运行正式idle Frontend(mode=wake,tour=False)的DPDFNet→SeACo两秒窗一秒步进。局部WakeWord keywords仅小波小波，hotwords保持小波+小波小波（不新增四连热词）；不改全局配置、不拼接不同ASR窗，只忽略ASR分字空白，标点不跨接。Enter仅wake.mark即将发声，确认后持续测试，stop/Ctrl+C结束。Recorder保存原始8ch/混音，Frontend保存denoise/wake-input轨道；CaptureWorker有界队列分离采集DSP，gap走正式Frontend静音补齐/重置策略。ASR转录/耗时、采集序号/缺口、标记/确认均记events；退出先停采集再排空DSP/ASR后关日志，补尾窗确认有final_flush标记。外部实验目录idle-wake-double-*，session/result记录处理链路、识别耗时和跳窗；模型/串口失败也保留partial录音/日志。

测试6项覆盖单词拒绝/完整词接受、不能跨窗拼词、字级时戳、热词提示保持、标记无识别副作用及首Enter取消不触发录音，另9项正式缺口回归；15项通过/tmp/guidebot-idle-double-tests.log。--help跨cwd通过；未启动真实录音/模型/云API，用户现场验证。尚未提交/推送。

---

# 2026-12-09 当前工作上传

用户授权上传全部当前工作：包括导航栈/RViz/初始点初始化、任务一独立问答测试、用户移动后的任务二测试路径及只读M260C USB诊断工具。推送前完整700项单测通过（/tmp/guidebot-pre-push-20261209.log），main --check和四场景prepare_assets --check通过，暂存文件密钥特征扫描无命中，未调用云API或启动真实硬件。提交至当前codex/competition-integration-20261208，不合并main。下方“未提交/推送”是各轮实施时的历史状态，由本条覆盖。

---

# 2026-12-09 新增任务一独立问答/唤醒退出工具

新增tools/task1:consultant/test_conversation.py，首Enter授权真实云端/录音播放后直接进入listen，复用TaskConversation._options('consultant')加载三家正式prompt/工具白名单和共同DSP配置，复用conversation.build_session及正式detect_listen_wake/_task_wake回调。关闭欢迎语、timestamps、gestures；不导入/启动ROS或导航运行栈，不切任务二。聆听时唤醒结束为wake_detected成功，即使正式_task_wake也同时设置stopping不误判错误；回复期间不打断，正式迟到结果处理保持不变。Enter仅mark_speech，stop/Ctrl+C退出。默认全局供应商和判停，支持--voice-provider及--force-submit/--no-force-submit临时覆盖。实验目录在外部~/.local/state/guidebot/experiments/consultant-conversation-*，保存prompt/skills快照、experiment.json、result.json及会话原有日志/音频。脚本从祖先定位repo，支持VS Code直接运行。目录README含命令和范围。

5项专属测试验证三家正式profile与listen配置、生产_task_wake成功退出、Enter仅标记、启动取消无连接以及结果/清理；日志/tmp/guidebot-consultant-trial-tests.log。关联正式任务回归见/tmp/guidebot-consultant-trial-regression.log。未实际调用API/启动麦克风、播放或机器人。用户自行Enter现场验收；未提交/推送本轮。

---

# 2026-12-09 正式任务导航初始化、桌面RViz与点位初始定位

用户暂停M260C恢复，要求main.py初始化自动启动定位导航栈/打开RViz并交互设置初始位置。新增GuideBot/navigation/stack.py承接原tools/navigation/common.py的共用实现，工具保留同名导出；生产代码不依赖tools。初始化先检查/启动当前地图guidebot-nav-guard，等map_server和amcl active（不等需要map→odom的规划节点，避免未设初始位置互锁），检查当前地图一致性；同地图复用、不同地图明确拒绝。新GuideBot/navigation/initialization.py发现调用者或当前用户已有图形桌面DISPLAY/XAUTHORITY（支持SSH启动时寻找NoMachine已有会话），用xdpyinfo验证，再检查同显示器中的容器rviz2，已存在复用，否则后台打开并保存rviz.log。未找到可访问桌面时停止并提示先连接NoMachine，不启动运动。尚未真机验证自动桌面发现。

初始化提示0/1/2/3使用已录点坐标与yaw作为当前位置估计；y不发布initialpose，仅检查新鲜TF；空Enter默认None/1→point0、2→point1、3→point2。点0来自reference_start_point0，其他来自当前map绑定的waypoints。新容器helper initialize_task_pose.py（保留原set_initial_pose.py接口不改）等订阅者后发布map帧初始位姿，等待发布时间之后的AMCL反馈及新鲜TF；失败重选。成功后再等规划/控制/bt节点active。最后沿用main原Enter授权后才启动正式任务/运动/音频。--check在任何Docker/GUI/位置输入之前退出；conversation不触发导航初始化。定位初始化不证明物理位置正确，需用户在RViz核对激光与地图。导航定位栈与RViz退出任务后保留。

同时保留用户手工移动的tools/task2:guide/test_tour_wake.py，并将现役测试导入适配该路径；未恢复旧tools/test_tour_wake.py。完整695项单测通过；离线验证日志/tmp/guidebot-nav-bootstrap-final.log和/tmp/guidebot-nav-initialization-tests.log；main --check、--task3 --check通过。未启动真实导航容器、RViz、ROS、机器人运动/音频，未调用云API。本轮未提交/推送。

M260C问题证据：/tmp/guidebot-m260c-usb-root.json显示上电时整个1-2.1下游Hub缺席，开机1983秒插拔才出现，1994秒数据串口出现，不能归因于串口检测太快；用户要求先搁置。只读采集脚本test/tools/audio/diagnose_m260c_usb.py保留，未验证的恢复草稿已删除，没有安装USB复位或自启服务。

---

# 2026-12-09 VS Code直接运行唤醒工具的导入修复

用户已手工把tools/test_tour_wake.py移动到tools/task2:guide/test_tour_wake.py；旧parents[1]把tools误作仓库根导致ModuleNotFoundError。已保留用户移动，改为沿脚本祖先查找同时含main.py和GuideBot目录的根并加入sys.path，不依赖cwd或固定层数。从/tmp使用GuideBot Python运行新绝对路径--help通过；未启动音频/设备或调用API。原文档与测试中的旧入口引用尚未随用户此次手工移动整体迁移；此轮只修直接运行。未提交/推送此轮改动。

---

# 2026-12-08 历史归档、旧入口退役与电梯point3统一

用户确认归档清单并要求上传当前全部工作；随后明确电梯点位为point3。旧guide/config、qwen_resume_experiment.py、test/tools/tour及旧20题回放/标记修复/报告脚本归档archive/legacy/cleanup-20261208，manifest与README说明来源与非现役性质。旧流程专属测试随迁；混合测试仅移除已归档流程的用例、保留当前功能。旧launcher/services和部分测试/根README保留修改前快照。旧--service tour、--tour-config、--tour-resume-planner正式退役；main.py --task 2为正式导览，tools/test_tour_wake.py模拟/真实测试均保留。共享guide播放/控制器/注册原子写/动作验证/音频处理模块仍被正式链路依赖，不整文件搬走；旧plan默认配置路径仅指向归档副本供兼容函数/测试使用，不恢复旧入口。collect_wake_during_tour.py --detect-wake基线、采集工具和当前资产均保留。README改为当前入口，历史详细报告保持原位。

电梯导航统一为point3：任务3、默认导航路线、flow.json、配置及现场点位加载不再以elevator为点位别名；任务业务名elevator保留。录音目录/ID改assets/audio/elevator_point3_departure，相关catalog/任务引用/时间戳point_id/派生hash同步；原WAV内容未改。任务3仍先播放离开录音，再导航到point3，不含按电梯操作。

资源check、四场景prepare_assets --check通过；完整现役单测685项通过（旧流程专属测试已归档），日志/tmp/guidebot-archive-point3-final.log。未启动硬件/ROS/音频或调用模型API。推送目标为当前codex/competition-integration-20261208分支，包含此前所有本地未提交工作；不合并origin/main。API凭据和用户实验录音保持外部，不上传。

---

# 2026-12-08 Qwen文本续讲点与禁止向前跳讲

用户批准改为模型在prompt看完整讲稿，context只给已讲前缀，plan通过原文选续播点且不得晚于打断位置。已保留当前手工Qwen prompt（修改前备份/home/fk/.local/state/guidebot/refactors/resume-text-20261208/qwen-prompt-before.md），仅修改续讲段并追加assets/audio当前point1/2完整text.txt的静态副本。后续素材变更须人工同步prompt，不运行时额外注入。Qwen skills.json由boundary_id改resume_text；按完整讲稿逐字唯一匹配，必须标点后分句起点，且音频时间<=冻结播放时间。错误区分text_not_found/ambiguous_text/not_punctuation_boundary/future_boundary；失败不修改selected。仍先context再plan，保留interruption_id防陈旧调用；context只有ok/point_id/interruption_id/spoken_prefix，无候选表/时长。正式Qwen及旧显式Qwen实验拒绝boundary_id参数。模拟工具也改提交完整后缀原文，仍选择最近上一个标点；回答结束/动作恢复及空问题回退逻辑不变。

StepFun/豆包保留原boundary_id协议，正式FunctionResumeMixin context给它们的候选表仅保留不晚于打断位置；共享planner也硬拒绝未来位置。无API/硬件执行。完整717项单测通过，离线测试证据见/tmp/guidebot-resume-text-final.log及/tmp/guidebot-resume-text-targeted.log，task2 --check与wake --help通过。现场验收用python tools/test_tour_wake.py --point 1 --mode real（Enter授权开始，之后Enter仅标记）；自然衔接质量尚待真人验收。

---

# 2026-12-08 供应商目录统一与单一业务提示词来源

已按用户要求把任务guide/consultant的audio目录改为providers，conversation下doubao/qwen/stepfun移入conversation/providers，生产代码、工具、测试和当前配置引用同步迁移。实际assets/audio素材不变。迁移前备份在/home/fk/.local/state/guidebot/refactors/providers-20261208-214044，含merged-inputs.json保留原抽取知识/续讲规则证据。

取消park_knowledge运行时知识抽取，取消日期、搜索续答规则、导览续讲规则的隐式instructions追加。三家guide/providers/<provider>/prompt.md已合并各自原提示词、此前生效的知识与续讲规则；StepFun语音搜索规则移入guide及consultant的StepFun prompt。各供应商读取对应任务完整prompt，不要求标题、不从其他任务抽取内容。Qwen正式导览与tools/test_tour_wake.py --mode real共用guide/providers/qwen/prompt.md；技能白名单与tour_resume模型可见描述/参数定义位于同目录skills.json。导览instructions仅主prompt加技能point_id/interruption_id动态JSON，音频、工具schema与工具结果仍按协议发送。三家分别维护自身prompt，不强制共读Qwen文件。旧guide/config提示词归档archive/legacy/prompts/guide-before-provider-unification-20261208。音色/语速新位置GuideBot/conversation/providers/<provider>/config，凭据仍在/opt/api_keys。

完整单测715项通过（/tmp/guidebot-provider-migration-final.log）；task2 --check、wake工具--help、prepare_assets --check、diff --check通过。未调用API或启动硬件/ROS/音频。现有会话须重启读取新目录。此轮仅合并来源与迁目录，没有修正上轮Qwen真实实验的答非所问或续播点跨越过远，不声称效果改善；保留用户其他未提交资产/导航等改动。

---

# 2026-12-08 正式唤醒链路向最佳诊断对齐，新增反复打断实验

用户要求恢复单次“小波”，对比collect_wake_during_tour.py --detect-wake最佳现场识别与正式版，特别怀疑续播AEC失配，并在tools提供反复打断工具（默认point1/模拟，Enter只标记）。已将TourQuestionSession.interrupt_wake_words恢复('小波',)，三家共用。详细差异、方案与实测限制见test/docs/plans/tour-wake-parity-20261208.md。

确认代码差异：诊断200ms块、持续AEC、采集与DSP队列分离；正式默认1000ms块、off/listen不推进AEC且每次模式/token改变discard_pending重锚时钟、Frontend.echo没有收到SDK实际stop裁剪参考。现导览默认200ms（允许显式覆盖）；Frontend在导览实例所有阶段推进AEC旁路/保持样本时钟，只在合法播放token下将AEC输出用于ASR，上传仍按原listen DSP；M260C实际playback.stopped回调转发Frontend.stop_playback裁剪未播放参考。真实大缺口仍reset，小缺口补等长静音，不加入自动延迟校准。CaptureWorker有界512帧分离串口/DSP、原时间戳保留、队列满明确失败；采集时epoch/token随帧保存，陈旧帧只advance_echo不混进新ASR/上传分帧。wake.input增加采集序号/原接收时刻/ASR样本偏移/播放token映射。采集queue peak/delay/stale统计入result。

新tools/test_tour_wake.py：--point 1/2默认1；--mode simulate/real默认simulate；--pause默认2秒。单point使用正式FunctionResumeMixin+QwenTourSession+Frontend/StreamingSpeaker。模拟模式无Qwen凭据读取/网络/TTS，暂停后经本地context+plan选择打断前最近标点，用正式回复/drain过渡再续讲；real模式真实Qwen问答/函数规划。首Enter授权启动，之后Enter只写experiment.wake_mark，绝不request_wake；自动播完结束/stop提前结束，可重复多轮。均不启动ROS/导航/上肢/额外时间戳ASR，因此不声称复现完整动作负载。录音/日志/讲稿WAV与时间戳快照在~/.local/state/guidebot/experiments/tour-wake-point*-*，说明tools/README.md。

回归：新测试先复现AEC暂停不推进和实际stop未转发，修复后验证参考裁剪后续播不再受旧未来参考影响、陈旧采集不污染新listen分帧、有界队列保留时戳并隔离阻塞。真实本地播放器/采集/DSP/控制器循环配假SDK/DSP跑通2次打断续播及自然结束，确认标记不触发打断、模拟不调用Qwen连接/凭据。conversation247+tour93+runtime61+原诊断baseline7共408项通过：/tmp/guidebot-wake-conversation-tests.log、/tmp/guidebot-wake-tour-tests.log、/tmp/guidebot-wake-runtime-tests.log、/tmp/guidebot-wake-baseline-tests.log；task2 --check、--help、py_compile、diff检查通过。未启动真实麦克风/扬声器/ROS/机器人、未调用API，尚无现场识别率提升结论。原诊断入口保持不打断基线，未用离线对齐偷看唤醒位置。

---

# 2026-12-08 全部任务录音→导航统一确认交接

用户要求task1/2/3连跑也采用新动作收尾确认逻辑。TaskConversation.play（任务1欢迎和任务3离开录音共用）取消drained回调中的异步普通cancel，改为播放结束/无错误后、recording.finished返回前同步quiesce_for_navigation；确认失败则play抛错，TaskRunner不进入导航。TourSession最后一段effects=completed也先quiesce再报告结束，防止任务2尾部动作/Neutral_Rest与任务3重叠。无动作服务时路径照常，不启额外LLM；独立任务与完整任务复用相同方法。

新增测试先复现旧逻辑任务1/3不确认便导航（5个子场景失败），修复后验证task1和task3各自成功/失败、完整1→2→3序列中欢迎/离开录音的真实TaskConversation.play交接；guide真实scheduler/第二段prepared命令另由原test_navigation_handoff覆盖，并新增guide completed前确认的顺序测试。runtime61项+tour91项+handoff3项共155通过，/tmp/guidebot-all-task-runtime-tests.log、/tmp/guidebot-all-task-tour-tests.log；未启动硬件、播放或调用云API。用户运行python main.py连跑验收，新进程生效。

---

# 2026-12-08 修复导览导航交接杀死动作服务（第二段无动作）

用户foxy-utq0itgf：231秒第一段播完转导航，gesture.mode listening reason=playback.drained_estimated紧接Gesture service failed RuntimeError；264秒第二段prepared/playback仍接收但调度线程已退出。代码存在播完异步cancel→_listen请求Neutral_Rest与Navigator.release并发，native IPC拒绝已释放的控制权，RuntimeError穿透_emit终止动作服务。已用真实GestureService/Scheduler+ROSGestureService事件确认路径、模拟native归属复现交接次序错误（修复前无ack失败）。

TourSession在drained且effects包含navigate时改同步gestures.quiesce_for_navigation(rid)，不发送普通播完cancel。ROSGestureService发送现有cancel通道reason=tour_navigation_handoff，等待10秒内gesture.navigation_ready；GestureService取消所有遗留stage计划/动作，明确reset并确认native stop/idle成功，转navigation模式后ack，导航才go_to→release。navigation模式抑制迟到base_pose；下一段playback正常恢复speaking，无需重启动作服务/模型。若未ack则抛错，导航不会启动，不绕过控制权。SharedGestureHandle透传该接口。测试还实际提交第二段企业墙prepared计划并断言gesture.command发出，验证非仅模式切换。

另ROSGestureService传输日志从gesture.jsonl改为gesture-transport.jsonl，避免与ROS GestureService写同一路径造成覆盖/交错。完整gesture155项、tour/runtime/protocol36项共191项通过（/tmp/guidebot-handoff-gesture-tests.log及/tmp/guidebot-handoff-tour-tests.log）；task2 --check、diff检查通过。未启动实机/音频/云API；用户须先stop旧会话再python main.py --task2（实际参数--task 2）复测，旧进程中的已死动作线程不能靠新文件恢复。此前导航定位问题用户已确认运动成功，工具参数修订见下条。

---

# 2026-12-08 导航工具参数修订（覆盖前条默认顺序）

用户改为试走默认首次Enter先到point0，再逐次Enter走point1/2/3；已在point0时显式--already-at-point0才跳过point0。旧--return-to-point0删除。录单点改为--point 0/1/2/3（特别保证0不会当作未指定而重录全部），不再用--point point2。tools/navigation/README同步；新增真实main入口参数映射与路线构造回归，工具相关13项通过/tmp/guidebot-navigation-args-tests.log，两入口--help及diff检查通过；未启动设备/导航。

---

# 2026-12-08 新增三个日常导航工具，迁移一次性维护脚本

用户确认前轮运动成功。新要求一次性工具以后放test，tools/install_shared_credentials.py已迁test/tools/deployment/install_shared_credentials.py，setup/说明/单测导入已同步，无兼容旧入口。tools/navigation新增record_map.py（Enter启动SLAM、操作者自行移动、Enter保存，成功后归档旧地图YAML+图片至assets/maps/archive并替换assets/maps/current，Ctrl+C/q不发布；--rviz可开SLAM RViz）、record_points.py（四次Enter录新鲜map→base_link TF，point0接待位/point1沙盘前/point2企业展示墙/point3电梯；--point仅覆盖一处，无历史）、test_route.py（默认在point0，Enter逐次走point1/2/3；--return-to-point0要求先RViz校正实际定位，首次Enter回point0，不篡改初始位姿）。

新GuideBot/navigation/assets.py管理地图YAML+图片指纹和assets/navigation/points.json，记录全部点时首个成功point0重置旧列表，单点修改保留其他同地图点；新地图拒绝旧坐标，正式TaskRuntime.preflight优先load_navigation读取新资产，point3映射elevator，朝向与audience_yaw相同；无新资产时兼容competition.json。Navigator新增显式point_ids供测试路线，正式任务默认路线不变。共用common工具启动/复用正确地图的定位栈，不启底盘；试走由原05 runner在Enter后管理底盘。导出当前地图时runtime/maps软链接指向新current，旧地图已归档，点位不归档。tools/navigation/README.md有完整命令/停止旧栈/地图与点位关系说明。

离线navigation50项+runtime58项共108项通过，三入口--help、py_compile、main --task2 --check与git diff --check通过。日志/tmp/guidebot-navigation-all-tests.log、/tmp/guidebot-navigation-runtime-tests.log。未启动建图/容器/传感器/ROS/底盘，不含新模型或依赖安装；现场SLAM保存与新点实走仍待用户Enter验收。没有改现有地图/实际点位/用户audio素材，相关其他脏文件保持原样。

---

# 2026-12-08 foxy-uzk64rxw任务2导航等待定位

用户point1播完后不移动。核对实际session/navigation.log及同run be849e7fdfc54cb2b9eb02bdcb1a24f9的runtime/navigation/g1_nav2/logs/tour_status.json：自动Nav2 runner确已启动目标point2，非ManualNavigator；tour.awaiting_arrival原消息不分后端误称手动arrived，已修为自动后端等待定位/到达确认，仅ManualNavigator仍提示人工。状态stage=localization_wait，departure_quality.reason=pose_footprint_intersects_map、footprint_clear false；geometry_fix.reason=invalid_recovery_inputs，5次重定位失败；桥operator_enabled false/零速度。定位估计约(.156,.045,-.683)，不可据此自动设置point1历史坐标，应操作员先stop任务，再RViz2D Pose Estimate按现场位置校正地图/激光，避免修定位后未预期运动。未绕过定位/启用底盘或发目标。另出现234秒到达导航切换后236.96秒gesture service RuntimeError，疑似上肢释放与队列尾部动作交接，尚未复现根因、未修改动作行为，不声称已修。主问题等待人工校正定位。

---

# 2026-12-08 foxy-jn61ztgd健康查询20秒阻断心跳

用户附件98c99257日志末尾session_end/SSL Bad file descriptor不是首因。ros.log最早错误为motion_health TimeoutError；health-checks.jsonl显示该查询started_monotonic36124.060675，耗时20009.334ms；此前motion.health通常3-12ms。同一等待期间motion仍成功返回动作job33/34，不能认定动作节点已死。VoiceWorker的4秒失联watchdog先触发_deactivate，session/result.json无云端错误、completed false；ROS20秒后才报错。不能从旧日志区分该次ROS响应丢失还是回调延迟。

提取真实node_control RPC策略到runtime/orchestrator/node_control.py并由SessionManager调用：只读health每次1秒、一次超时重试（service发现最多.25秒），清除超时pending future；两次仍失败停机。start/stop仍单次20秒，不重试动作授权。增重试warning与节点侧health.callback时序记录，方便下次判定请求到达/响应延迟。离线故障注入先复现原20秒单次查询策略的问题（丢首响应不恢复/无pending清理），修复后通过；runtime单测58项通过/tmp/guidebot-health-budget-tests.log，py_compile及diff检查通过。未启动ROS/硬件/音频/云API重试；这修复了明显的20秒查询与4秒watchdog预算冲突，但不声称已确定底层DDS/RCL响应丢失原因。退出清理SSL异常未独立修复。

---

# 2026-12-08 导览改为完整“小波小波”才打断

按用户要求TourQuestionSession.interrupt_wake_words设为('小波小波',)，M260C构造时复制audio配置并覆盖仅该导览实例的wake_words，因此三家正式/兼容导览都需同一ASR窗口完整包含小波小波（分字空格会合并），单次小波/小波马板不触发；不把两个独立窗口的单次命中拼为双词。静息/任务一的配置未改，回车打断保留。StepFun导览终端提示同步从实际audio_options读取。离线真实ASR文本匹配、三家导览构造、回车/前端共20项通过/tmp/guidebot-double-wake-tests.log，未加载ASR模型/调用云API/启动硬件。重启python main.py --task 2后生效。

---

# 2026-12-08 导览误唤醒后的空问题恢复

现场foxy-bc2qzglh/session/01-guide/events.jsonl：63.715966秒asr.transcript为“小 波 马 板”（sample_offset544000，2秒窗），63.717777秒hits1，63.724309秒client.qwen.wake_detected source=wake_word，冻结讲稿39.112509秒；不是Enter、网络断线或180秒超时。10秒无问题后FunctionResumeMixin旧逻辑因没有云端plan永久暂停。现仅在本次打断未获得非空ASR且未开始云端回复、没有选定计划时，按冻结playhead之前最近的合法标点恢复（重播当前小句、不跳过内容），记录tour.empty_question_resume；真实提问/回答缺plan继续暂停。每次捕获打断点重置question_content_seen；云端on_event非空ASR/response.created/audio标记已有内容。新增实际ResumePlanner与混入层测试，先红后绿，相关30项通过/tmp/guidebot-empty-wake-tests.log。未改变唤醒关键词、热词或识别接受阈值，误唤醒识别根因尚未通过离线声学验证，不宣称根治；未运行硬件或云API。用户可再python main.py --task 2验证空误唤醒自动续播。

---

# 2026-12-08 Qwen导览180秒回复空闲超时恢复

用户现场任务2播报中收到Qwen response_idle_timeout（180秒未生成回复），旧逻辑_decode抛普通RuntimeError导致本地讲稿/动作和任务整体结束。新增精确异常CloudResponseIdleTimeout：真实_turns接收路径标记状态，_dialogue仅在导览idle_after_reply、ready、wake状态且没有active云端回复时重建云端连接；不调用speaker.interrupt、_finish_question或response.done，因此本地播放进度/预录动作/续播规划保留。不是用虚假回复保活。普通对话、提问/回答中或其他云端错误仍报错。新会话重新初始化prompt/工具；不承诺保留旧云端对话历史，导览进度上下文仍由本地函数提供。离线真实接收路径重放该错误，修复前失败、修复后通过；合并Qwen协议/默认、StepFun共享前端、任务/生命周期共57项通过，/tmp/guidebot-qwen-idle-tests.log，git diff --check通过。未调用云API/启动硬件，等待用户python main.py --task 2长时间现场复测。

---

# 2026-12-08 Task2启动健康检查竞态修复

现场foxy-86rhi6mg的ROS日志18:34:47先报host_heartbeat: FileNotFoundError，资源进程已报告任务调度ready，但首段ASR/对齐预热期间持久ROSGestureService尚未start、host.sock不存在；18:35后gesture ValueError为停机后的attach失败。CompetitionSession.start现先创建并启动持久动作端点，再启动任务线程并允许ready。用真实Unix socket、模拟ROS attach和阻塞任务阶段的无硬件测试复现缺socket（修复前失败），修复后通过。任务2 --check通过；未启动实机/音频/云端复测。另将占位资产测试改为显式mock，占位测试不再依赖用户尚未生成欢迎素材这一已失效假设。用户素材未改动。NoMachine已由用户升级10.2.3激活并成功连桌面/RViz。

---

# 2026-12-08 已按用户确认复用云端05地图和既有点位

用户已填写任务1/3文本，并确认复用云端地图与点位。competition.json已从lab05.example.json接入lab_20261130的point1、point2和起点参考；核对地图YAML SHA256与采点记录一致、两目的地四项坐标/朝向逐项一致，elevator仍null。main.py --task 2 --check通过。完整--check仍因两套新录音未prepare和电梯点未配置而失败。主机有guidebot-nav2:humble镜像，但docker ps -a为空，没有导航容器，尚未确认现场定位。只做读取与配置修改，没有启动导航/音频或调用API。用户修改的两份text.txt保持原样，未替用户运行付费素材准备。

---

# 2026-12-08 开场合入point1，所有模式从人工摆放起点开始

用户新要求：旧legacy_opening前接正式point1；任务一无论完整/独立模式均默认已在point0，任务二开始时已在point1。已删除任务一初始navigate(point0)，完整导航目的地变为point1→point2→elevator，point0不再要求目的地坐标。任务二本来就直接从point1讲稿开始，保留该行为。

正式guide_point1_sandbox现为原开场14.515916667秒+原point1 193.777791667秒，合计208.293708333秒（4999049帧/24kHz）。PCM逐字节连接，无DSP/合成。文本/905个单位起点/49个动作/哈希同步；第二段首动作入口按开场末姿态重算0.944秒。两份原件在archive/legacy/audio/point0-before-merge-20261208及point1-before-merge-20261208。旧分段诊断与旧Qwen实验仍用归档原件，正式TaskRuntime只用合并point1和原point2。

发现并修复上轮d7407d3的遗漏：*.wav通用忽略规则使迁移后的讲稿新路径未入提交。现精确放行assets/audio/*/audio.wav及archive/legacy/audio/*/audio.wav，已逐一核对2份正式WAV和2份归档源WAV进入Git索引且与磁盘字节一致；个人运行录音继续忽略。这是本机数据完整但Git发布缺音频的修复，不能再只测本机文件存在。

新增实际PCM拼接、时间/文本/动作偏移、所有模式无point0目的地的回归；全套671项单元测试通过，/tmp/guidebot-opening-merge-all-unit.log；两套素材--check通过。未调用云端API或TTS，未启动硬件。用户另问perception、两处tools、导航接入来源与audio/tour用途，详细说明在test/docs/module-and-navigation-20261208.md；包含准确的05速度/卡顿/租约条件和当前音频入口。

---

# 2026-12-08 三任务整合已实现，现场待配置验收

用户已批准整体整合，并确认--no-motion仅禁用实时回复的LLM手势规划，导航/预录动作全部保留；本机密钥应所有用户可读。当前工作分支codex/competition-integration-20261208；整合前268673f，共享鉴权与开关独立提交da323e3。正式main默认任务1→2→3，--task独立运行并在下一任务边界退出；旧--service入口只保留诊断兼容。

目录已迁：gesture→actions；三家conversation各有session/config，共享core与m260c，Qwen/StepFun不再继承DoubaoSession；tour→task/guide，增加consultant/elevator/runner/runtime；developer按归属拆分，残留历史说明归archive/legacy；docs→test/docs（本文件为权威交接）。旧workspace/m260c_adapter/空GuideBot/ros2在Git忽略的archive/local。机器人底层和动作资产保持，导航05来源固定9d951371，支持按任务路线而非按讲稿数绑定。

assets/audio按播放场景分目录；point1/2原WAV保留，43/51动作按原音频时间轴校验。任务1欢迎词、任务3出发词仍“请配置”；competition.json地图/坐标未配置，启动前明确拒绝。lab05.example.json仅原实验地图参考，电梯仍空，不能当比赛坐标。prepare_assets按当前provider/音色/语速增量合成、离线对齐和预规划动作，--check不调用API，哈希失效需显式重建；不换音色/不改原录音。Qwen/豆包同音色用各自实时文本朗读接口，真实服务支持仍待验收。

三家导览统一FunctionResumeMixin，先context取得已讲前缀，再plan选择标点边界；回复排空后续播，无计划暂停。只允许预录讲稿打断，回复/导航不接受唤醒或Enter打断。任务1聆听同时检测唤醒，取降噪后AGC前音频，云端取配置的聆听处理结果；晚到的完整识别结果等回复排空后切换，跨回复保留完整任务。任务流持有共享动作host通道，跨阶段不关闭它。--no-motion不启动动作LLM，prepared动作、导航与姿态交接不变。

/opt/api_keys由用户执行管理员迁移完成：root持有、目录755、conversation.env/qwen.env为644；原路径已链接。默认共享路径，环境变量/显式文件可覆盖，无密钥入Git；并不替代其他账户的环境/模型安装。

验证：668项单元测试通过；动作依赖签名后16项任务定向再次通过；两套素材--check通过；实际本地短录音新对齐64个有限起点，原时间戳未改。用户web_research代码逐字节保留。未启动实机/ROS/音频设备，未调用三家API/生成TTS，未推送。三家真实函数协议、TTS音色/朗读保真及导航现场仍待用户验收。详见test/docs/competition-acceptance-20261208.md和test/experiments/reports/competition-integration-20261208.md。后续从这些限制继续，不把旧“尚未实施”历史段落当现状。

---

# 2026-12-08 三任务整体整合方案（尚未实施）

已按用户方案及全部澄清形成 test/docs/plans/competition-integration-20261208.md。当前只规划，不迁移目录、不合并导航、不改正式入口。确认：任务1沙盘仅聆听时唤醒切任务2，回答不打断；任务2仅预录讲稿可打断，三家统一函数查询上下文和标点续播；任务3新增独立电梯点。默认云端自动判停，另支持本地VAD显式提交。独立--task默认人在起点，不自动进入下一任务。同音色/语速TTS不支持时明确失败，不替换音色；任务1/3未确定讲稿使用“请配置”并阻止未就绪运行。

拟拆conversation共享状态机与三家协议，gesture迁actions，业务进入task，developer按职责拆分，docs最后迁test/docs（此前本文件仍为权威交接）。素材按场景目录管理文本/音频/时间戳/动作与哈希，prepare_assets增量生成，已有人工资源不静默覆盖。

已fetch并核对导航分支 origin/snapshot/lxy-integrated05-20261208，固定9d951371c75b9fdc3b7d187450c912ce5b8c9bfb。05导航强制讲稿与导航点数量/顺序一致且有lxy绝对路径，须解除耦合后选择性引入，保留05定位/限速/卡顿恢复/上肢交接，勿整分支覆盖当前语音。新电梯点坐标待配置；实验地图不可直接当比赛地图。新音频FunASR对齐NaN、三家同音色TTS兼容、豆包403权限是后续验收限制，未声称已解决。未调用API、未启动硬件或ROS。

---

# 2026-12-08 整体整合前的组织架构现状清单

用户确认不上传2.2GB厂商SDK/视频，不使用LFS；此前代码快照已在远端codex/workspace-snapshot-20261207，commit5cfb1b2。新任务是进入整体整合阶段，先列明当前组织架构。本轮只只读梳理并新增docs/current-architecture-20261208.md及HTML现状图，没有移动目录/改业务代码/推送新提交/启动设备或模型API。

核实：main唯一正式入口，runtime管理ROS四节点(session/conversation/gesture/motion)、主机worker、IPC、生命周期；GuideBot包含conversation/tour/gesture/navigation/perception/robot，developer配置，assets素材，test测试及工具，archive历史。默认Qwen、StepFun可选、豆包最近403待权限；播放期PlaybackEcho(无校准delay0)v1.4→SeACo，聆听Qwen/StepFun DN→AGC；函数续讲仍显式Qwen语音实验。默认tour使用ManualNavigator，Nav2/建图/定位模块存在但未默认接入自动导览；感知主要点云预览。动作DeepSeek/localQwen规划独立于语音provider。

重点整合现状：共享RealtimeSession在stepfun.py、共享M260C状态机在DoubaoSession，Qwen/StepFun都继承它，导览有多重继承；共享麦克风配置仍在doubao目录、Qwen内部仍self.provider_options；prompt分散文件/动态模板/代码补充；实验与工具大多在test而非统一实验管理。根m260c_adapter/tools只有缓存，GuideBot/ros2为空，workspace旧本机资源不在Git根正式树，勿误判新入口。当前无统一业务Skill注册系统，prompt/function/控制器分担职责。后续等用户选择整合范围，不能将现状清单当作已批准的重构方案。

---

# 2026-12-07 foxy-h98nlpr_实际标记问答不响应分析，豆包权限阻断

用户要求查Qwen实际标记问题无回应，并问豆包能否回复。原session5个mark、4轮问答音频加问候，errors=[]、health无超时。mark1(9.408—11.465)明天下不下雨，实际上传31360samples，两本地ASR在4阶段均转正确，但无独立云端speech_started/commit；直到mark2今天天气怎么样(17.302—19.345)才于19.076首次speech_started、22.061commit、24.149首音频，却回复明天天气。reply日志把[1,2]都关联，不能计两题均回应。mark3/4疑似香企驿站（原话待确认），Qwen转相相形离的/相统一的，回复身份/转人工；原声本地识别已不稳，DSP后更差。mark5饭店问题Qwen识别正确，但provider原始回复确为重复首轮天气，且无本轮搜索，不是终端串错文本。问题分别为首次云端未及时起轮、专名识别不稳、已识别却答非所问，不能泛称全程无声或ROS超时。

5mark×4阶段原声/DN/AGC/uplink共20片段用SeACo及sherpa SenseVoice离线各转录一次，未再调用Qwen。mark1上传片段全窗RMS-44.7dBFS，但含静音/背景，不能当纯语音RMS或单一根因。保持prompt与业务代码不变。

已按用户语义授权尝试1次豆包自动连续回放相同实际上传30s PCM，不再次DSP、不按标记提交，使用原Qwen instructions快照。连接即HTTP403，source_cursor0、无音频上传。另1次纯握手诊断得到code45000030 requested resource not granted。是请求资源权限未授予/应用资源不匹配，不能据此判断豆包对音频是否回复。未输出密钥/改凭据/自动换资源，未因内容不满意重跑。

证据~/.local/state/guidebot/experiments/qwen-h98nlpr-audit/：report.md、20WAV、transcripts.json/csv、qwen-original-replies.json、prompt-snapshot.md、manifest源hash、doubao-auto-once结果和doubao-handshake-diagnostic.json。需用户核对豆包实时对话资源权限后才有条件补相同PCM验证；Qwen现场下一步应分开验证VAD起轮、专名/降噪保真和错答，不混同一个指标。未启动设备/ROS/动作，未修改正式配置。

---

# 2026-12-07 新增第二套20题录音题库

用户想换另一位说话人重录20题，随后要求另出一套题。新增test/fixtures/audio/questions-20-v2.json，保留8当前prompt原问原答/5紧邻且同位置上下文追问/5联网/2人工业务不可确认题，四位置各5题，20题文本均不与原题库重复。prompt源哈希、完整参考答案与前题关联均保存。collect_questions.py增加--questions选项，默认仍旧题；新命令python test/diagnostics/audio/collect_questions.py --questions test/fixtures/audio/questions-20-v2.json，输出仍新随机目录不覆盖旧录音，首次Enter授权、每题先按Enter看题再说、说完再按Enter。test/docs/questions-20-v2.md给完整题单与命令。

校验20题唯一性、8/5/5/2分类、5个追问同位置紧邻原题通过；13项原录音及wake采集回归通过，--list实际输出20题，git diff --check通过。未采音、未模型API/联网查询、未改第一套题。此前StepFun ValueError任务用户已自行修改并取消，未改用户speech.json或凭据。

---

# 2026-12-07 验收的无校准AEC+SeACo已接入正式tour

用户现场试只打印检测后反馈“不错，接入tour链路”。Frontend默认tour echo从CalibratedEcho(calibrate=True)改为PlaybackEcho，后者直接继承LocalVQEEcho，仅添加reference/near/far诊断及begin_playback接口，不估计延时、不移动参考、不在分段切换重置DSP。明确delay_ms=0、v1.4-aec-200K、默认aec_threads1；SeACo仍2秒窗1秒步、当前文件小波/热词小波小波，不加播放期DN/AGC。匹配后仍走现有_wake_tour停播/收听/问答/续讲，普通聆听DPDFNet→AGC→Qwen不变。默认tour与--tour-resume-planner共用前端都生效。启动新增frontend.tour_wake日志，结果AEC stats注明adapter=PlaybackEcho/calibration_enabled=false/reference_delay_ms=0。

发现用户此前删除的assets/audio/tour整个目录使默认load_bundle失败。为让授权的tour接入可用，manual.source_audio_path增加assets/audio/point_*.wav按SHA256寻找（保留旧原路径/legacy manifest兼容），使用用户已恢复的3份完整源音频离线prepare.py --gestures重建相同ID3985f...正式11段/100原动作，未调用TTS/API或重规划动作，也未恢复用户删除的旧3源WAV/manifest。正常tour prepare及实验prepare均成功；实际Qwen两session+Mock扬声器controller打断/续讲验证通过。

46项定向回归通过(/tmp/tour-wake-integration-focused.log)，涵盖直接echo、参考/采样顺序、Frontend模式/缺口、源音频重建、规划器、Qwen协议及live monitor。首次更宽范围多1条旧NativeTests受用户GuideBot/conversation/stepfun/config/speech.json speed1.1与旧StepFun固定1.0校验冲突失败；未修改用户语速，本次用无关旧测试以外的定向集合通过，未宣称全套通过。原录音前16.176秒实际Frontend与裸LocalVQEEcho全样本相同（258816 samples，SHA aa0fe4dc0a63dcc79ad4743adae085c0b0136f3fa40762929b2e08fb565f8fae），日志/tmp/tour-wake-frontend-parity.log。git diff --check通过。

未启动现场收音/播放/ROS/动作或云端API。用户运行python main.py --service tour（旧本地恢复），或追加--tour-resume-planner（同函数规划续讲）并Enter现场验收。test/docs/qwen-default-acceptance及conversation-controls更新。后续若反馈现场性能，核对AEC时序、asr.skipped及真正停播/收听体验，不能直接把旧录音53/53推广所有环境。

---

# 2026-12-07 实时最佳唤醒方案只打印的验收开关

用户要求试实时识别，命中提示词只终端打印。已在独立collect_wake_during_tour.py加--detect-wake，完整播放point_1不打断；首次Enter授权后加载模型，使用LocalVQEEcho v1.4 200K、threads1、delay0（不启用CalibratedEcho）、六麦混音→AEC→SeACo2秒窗/1秒步、固定小波/热词小波小波，不加DN/AGC/云端。LiveWakeMonitor独立有界队列处理实际麦克风帧，SDK reference回调实时送AEC；打印和wake.detected仅观察，不触发播放控制。Enter继续仅标记，播放排空自动收尾。

保留原8ch/rawmono/SDKreference轨道，新增microphone-aec-16k.wav、aec-index.jsonl、ASR时戳/跳窗/推理耗时及metadata.live_wake统计。队列满显式失败，不静默丢ASR音频。小采集缺口补零，大缺口重建AEC时间轴并保持旧完整ASR任务；序号倒退硬重置。收尾先停扬声器/捕获再flush ASR、关闭诊断文件。纯录音默认行为保留。

16项无硬件单元回归通过，含模型授权取消不加载、不取消播放、真实帧/参考回调、gap处理、旧录音测试。另用原录音前17秒的8通道与SDKref按真实时间喂入实际AEC+ASR同时处理，识别3次、无错误，日志/tmp/live-wake-observer-verify.log，产物Git外live-wake-observer-offline-日期时间。此验证未访问设备/调用云端，现场仍由用户运行python test/diagnostics/audio/collect_wake_during_tour.py --detect-wake并Enter开始。test/docs/wake-point1-recording.md更新验收命令和产物；git diff --check通过。未改正式tour默认链路。

---

# 2026-12-07 小波关键词优化goal按第1条件完成

用户显式/goal优化wake-point1-20261207-063108-9618c6，停止任一：>=95%；满1小时>=90%；满2小时一次不优于最佳。开始北京时间06:41:50。原195.168秒/53次Enter，0capturegap，所有53入分母。原声六麦→SeACo严格小波仅1/53；LocalVQEEcho v1.4-aec-200K threads1 delay0→SeACo CUDA、hotword小波/小波小波、2s窗1s步、无额外DN/AGC，整段因果处理+固定全局窗（不使用标记选窗）53/53、54检测事件其中1标记外。达到第1条件后停止新模型调参，仅冻结复核。原有ASRWakeDetector以真实16ms节奏读因果AEC缓存，53/53、1标记外、0skipped、额外节奏迟滞p95 .094ms；相对Enter中位检测延迟1.184s，未人工标注词结束，不当作词结束后延迟。

原始音频未改，source hashes全量复核。唯一标记外事件原声时间87.61—88.35s，尚未独立听验，不直接称真正误唤醒；85—91s raw/AEC复盘片段已导出。标签是53次用户意图，未独立人工逐字标注；这是同一录音开发/测试召回，不外推通用95%。正式Frontend使用CalibratedEcho，本次LocalVQEEcho不保证与其字节一致；未改正式供应商、麦克风或唤醒代码。实时复核是ASR读预先因果AEC缓存，非在线AEC+ASR全链路硬件测试；AEC平均RTF .306单hop最大32.19ms是在与ASR并发时测得，不保证每hop16ms按时。

另下载官方k2-fsa/sherpa-onnx kws-models发布的WenetSpeech Zipformer3.3M到Git外deps（已有sherpa-onnx，无依赖修改），默认threshold.25/score1/paths4/epoch12，实际15次到达均匹配意图。首次把KWS段内token时戳当文件绝对时间导致0/53错误评分已明确metrics_valid=false；按实际到达时钟重评分15/53、无标记外，口径不同不作为严格对比排名。未继续调参（已达停止条件）。无云端API/现场设备启动。

全部脚本/逐窗转录/因果AEC完整WAV/106试听片段/逐标记CSV/模型与源hash/最佳配置/报告在~/.local/state/guidebot/experiments/wake-opt-20261207-064150。report.md和best-config.json给复现命令；manifest存stop_condition1。下一步按用户意愿人工试听标记外事件或单独授权推广校准/调度参数，不扩大本轮搜索。

---

# 2026-12-07 新增point_1不停播+Enter唤醒词起点标记的录音实验

用户要求完整播放point_1，不被打断；每次Enter表示即将说一个短唤醒词，不标结束；播放结束自动结束，用于后续打断效果对比。新增test/diagnostics/audio/collect_wake_during_tour.py，直接运行后首次Enter才启动M260C采集与G1扬声器，默认193.78秒point_1。不开ASR/AEC/DN/AGC或云端，不启动ROS/导航/动作。播放中Enter仅追加wake.mark，绝不暂停/取消。等StreamingSpeaker drain事件及is_playing尾部排空后自动收尾，stop/Ctrl+C可提前结束。

复用Recorder采集8ch原声与0—5六麦混音，完整录音保留seqgap/接收/消费索引；增加SDK实际提交的16k参考及参考索引、24k源WAV快照/hash、session.json wake_markers（按键相对时间/麦克风样本偏移/估计playhead）。标记不是实测语音起始，也不伪造终点或片段；后续离线以原声找实际词起点，按capture-index处理缺口。默认输出~/.local/state/guidebot/experiments/wake-point1-日期时间-随机号，自动打印绝对路径。串口--control/--data，gain默认1.5/SDK音量100。test/docs/wake-point1-recording.md给命令与产物语义。

13项无硬件回归通过(/tmp/wake-point1-tests.log)，含不切换结束标记、不触发interrupt、播放排空自动完成、授权取消不创建设备和旧录音回归。git diff --check通过。未启动真实录音/播放/模型API/机器人，需用户运行命令并Enter开始。

---

# 2026-12-07 Qwen同函数查询上下文/规划续播独立现场实验完成

用户要求为assets/audio/point_0/1/2离线生成字级时间戳，打断后云端先通过同一function查询本点位开头至打断字上下文、答复自然衔接并提交标点边界续播位置，音频回复结束本地立即续播。用户明确选择独立现场实验（唤醒词或Enter打断真实向Qwen提问）。新增--tour-resume-planner，只允许tour+qwen，无动作；普通入口不启用实验。命令python main.py --service tour --voice-provider qwen --tour-resume-planner；依旧用户Enter授权，未自动设备/API。

新增point_0/1/2.timestamps.json，64/841/873单元。首先尝试现有FunASR MonotonicBackend重新推理，CPU/GPU都因frontend产生NaN导致无有效边界；没有用失败输出或均匀伪时间戳。最终test/tools/tour/align_point_audio.py按音频SHA256逐份匹配已有确认的GuideBot/task/guide/config/motion_plans字起始锚点，扣除prefix_s并加原crop.start_s换算完整WAV时间轴，校验文本/数量/偏移/单调性，明确标注复用已验证离线缓存、并非新推理、没有word-end。播放游标依然估算。临时排查脚本与log均在/tmp，无业务模型修改/依赖安装。

GuideBot/task/guide/resume_planner.py实现tour_resume(action=context/plan)，冻结interruption_id和前缀，标点边界以point+text_offset唯一ID返回；不接受任意时间/字偏移、过期token或未context就plan。GuideBot/task/guide/qwen_resume_experiment.py复用本地M260C/DPDFNet→AGC/LocalVQE打断和controller，直接播放三个完整point.wav（每点1段），独立prompt GuideBot/task/guide/config/resume_planner_prompt.md。不依赖旧11段包（用户现已删除assets/audio/tour目录，未恢复）。wav_info新增显式max_duration_s，正式仍120，实验仅本地600，speaker原300秒buffer足以容纳最长208.55秒。原正式asset_root不动。

Qwen协议新增可选tools/tool_handler，多事件同call去重，工具轮done不作为回答结束，函数事件扩展等待；终结plan在已有答复音频后不再response.create多说口头确认。新Qwen工具hooks默认None，旧普通对话不启用。通用续播停顿用可选resume_pause_s默认1秒、实验0；实验关闭固定过渡语，模型自然衔接。缺有效计划则通过controller暂停后question_finish，防旧偏移静默恢复；切点/新打断使旧计划失效。

20项定向无设备回归通过（工具/边界/去重/终结plan/无plan暂停/旧Qwen及health）；真实三个源WAV prepare/read_pcm成功；实际Qwen实验构造+Mock扬声器/controller从start→question_begin→context→plan→question_finish恢复选定偏移及切点旧token拒绝通过。git diff --check通过。test/docs/qwen-tour-resume-experiment.md给命令、完整逻辑和4个真实关键词/秒数打断例子。尚未Qwen真实工具调用/现场试听，不宣称模型调用遵从或切点音质已实测。未新发API/重新合成/启动硬件/提交推送。用户下一步按Enter验收，现场日志关键tour.planner.interrupted/function/no_plan和tour.narrating.offset_s。

---

# 2026-12-07 当前正式导览包迁入仓库assets/audio

用户要求迁移当前讲稿目录到/home/fk/GuideBot-UniTree/assets/audio。已将唯一当前包3985f917fcfb18f5f172f8294d12d6bf483facadabbd97ce9fecc82d621f896f从~/.local/share/guidebot/tours/bundles移至assets/audio/tour/bundles/同ID；保留audio/11WAV、manifest.json、gestures.json共13文件，逐文件SHA256迁移前后一致。旧目录此包已移走，其它历史包/实验未动。GuideBot/task/guide/assets.asset_root改仓库assets/audio/tour，load_bundle和registration共用；XDG_DATA_HOME不再决定导览包根目录。.gitignore排除bundles/cache/candidates/prepare.lock，发布包不入Git。实际load_bundle验证11WAV，load_gestures验证11段，runtime.services.prepare(tour)成功且路径为新目录。没有播放、API、设备或重新生成音频。

迁移证据~/.local/state/guidebot/migrations/tour-assets-20261207-053221/migration.json。注意用户在本轮开始前已删除assets/audio原README、audio1/2文本及tour三份源录音/manifest（git status显示D），未恢复或覆盖这些用户删除。test_versioned_audio中2项因这些源文件缺失/迁移中尚未移动文件而失败，后用正式新目录真实加载及完整性验证成功；不能声称旧源音频回归通过。现成发布包播放不依赖原三份源录音，但从零重建需要恢复相应来源。首次临时迁移命令误用系统Python因audioop缺失未执行，已用GuideBot Python3.8完成。git diff --check通过。

---

# 2026-12-07 修复Qwen启动日志参数冲突

现场foxy-j8hfneh_握手后_audio_trace() got multiple values for argument event。QwenDialogue.observe同时以位置传事件名和event=传原始云端事件，正式DoubaoSession._audio_trace(self,event,...)重复绑定；旧实验回调/无trace测试未捕获。改原始载荷键为provider_event，保留脱敏，不改共享日志接口。新增真实运行时_audio_trace回调握手+response回归，修复前明确复现同一TypeError，修复后通过。9项定向离线测试通过，git diff --check通过；不调用API或设备。扩展导览测试发现当前用户共享speech.json不满足旧固定speed1.0校验，12项导览相关测试受该独立配置影响；未覆盖用户配置或扩大本次修复。正式Qwen语速仍使用独立qwen/realtime.json。下一步用户重启现场验收。

---

# 2026-12-07 Qwen已提升为正式默认，原生语速可配置

用户要求将刚完成唯一20题回放的Qwen作为默认供应商并配置语速。runtime/app/services与launcher现默认qwen，conversation/tour均显式构造QwenM260CSession/QwenTourSession；StepFun和豆包保留显式备用入口，旧程序直接调用conversation.session无provider的兼容分支未改。Qwen凭据仍Git外~/.config/guidebot/qwen.env，未输出密钥。新GuideBot/conversation/qwen/config/realtime.json配置voice、speech_rate(默认1.0，有限数0.5—2.0)、turn_mode(smart_turn_v2)、enable_search(true)，重启生效，两入口共享；不改变预录导览讲稿语速。

复用M260C/DPDFNet→AGC2/静息SeACo/导览LocalVQE及本地Enter打断续讲动作。Qwen原生16k上行/24k下行，不走StepFun重采样上传与搜索key；原生搜索保持试验配置。共享基类新增可覆盖语音配置方法，避免Qwen音色被StepFun锁定校验拒绝。Qwen最终ASR不是语义判停，最终转录不提前暂停上传，以commit或response.created关上传；现有StepFun/豆包策略不改。协议支持固定问候/过渡语，空闲不发response.cancel，活动回复可取消；导览本地停播并重连，不宣称Flash支持云端语音打断。

627项无硬件单元测试通过(/tmp/qwen-default-tests-final.log)，包含配置异常、原生语速下发、问候、ASR提前仍继续上传、Qwen导览实际controller打断续讲切点、旧provider回归。真实两服务prepare只读验证Qwen/1.0/降噪AGC均开启。原单测硬编码小创与用户当前wake_words小波冲突，改为验证配置词非空，未改用户唤醒配置。git diff --check通过。没有新API调用、没有重跑20题、没有启动实际设备/ROS/录音播放或动作、没有安装依赖/提交推送。文档docs/qwen-default-acceptance.md给现场命令及限制；README和conversation-controls更新默认，历史回放记录保留。下一步由用户Enter启动现场验收。

---

# 2026-12-07 Qwen20题唯一DPDFNet-auto-AGC实验完成

用户要求先填密钥后直接测旧20题，只用DPDFNet+auto+AGC。已生成Git外setup-qwen-credentials.sh（wizard技能模板，用户手动运行隐藏key输入），用户明确“填好了”后只发起一次完整回放。Qwen凭据独立~/.config/guidebot/qwen.env，不覆盖StepFun配置，不输出或快照key。

新增GuideBot/conversation/qwen_realtime.py为16k上行/24k下行协议适配和独立凭据读取（workspace域名或官方仍支持的地域通用域名），仅供实验，未添加main.py生产provider。原模型qwen-audio-3.1-realtime-flash、默认longanqian_v3.1、speech_rate1.0、smart_turn_v2/threshold.5、enable_search+enable_source、max_history_turns50，服务端实际回显确认。自动模式不发commit或clear；ASR完成不提前暂停，commit或response.created才暂停源时间轴，避免ASR/语义判停异步次序造成卡死。13项无硬件离线协议/回放/计时测试通过。新增test/diagnostics/audio/replay_qwen_questions.py只构造一次force=False条件，通用Replay支持qwen，默认旧12组不增新条件。

实验根 ~/.local/state/guidebot/experiments/qwen-20-dpdfnet-auto-agc-20261207-040158/：20题有语音回应、21云端轮（题5拆两轮），平均首音频0.883秒，中位0.735秒，3题相对人工尾键提前。不是20/20答对，是否任务完美明确待人工审核。实际原生搜索4次，题2/8/11/19，由response.done.response.usage.plugins.search.count核对；返回sources在search_info.search_results，住房题15未搜索。没有API错误、无模型重连/程序中断。源音频210.872秒含15秒录得背景，全部tick回放；实际上行逐字节等于原连续因果DPDFNet+AGC缓存，p95额外调度迟滞0。代码/prompt启动前冻结，结束哈希未变；未根据回答内容改码/补测。

20题原始映射：1→1,2→2,3→3,4→4,5→5/6,6→7,7→8,8→9,9→10,10→11,11→12,12→13,13→14,14→15,15→16,16→17,17→18,18→19,19→20,20→21。产物questions.csv、questions-full.json、full-replies.md（完整原文+实际输入ASR+各轮WAV+搜索来源）、summary.json、manifest.json、code-snapshot、原始events/上传/回复WAV及report.md。首包计时沿用旧标记/暂停外推口径；原文不修改。

限制：历史日期固定12/6，但Q19输出“今天12月7日”，需人工审核，未修正重跑。Q16 ASR“截图。”后转人工；Q17回复住房门户，原文保留。累计输入+输出399.66秒，官方300秒音频历史会自动移除早期音频；没有逐条裁剪回执，不把累计I/O当当前保留历史，也不声称与StepFun纯模型同条件（语义判停/音色/原生搜索有差异）。默认服务仍StepFun，未启动现场收音/播放/SDK/ROS/动作，未安装依赖、提交或推送。按用户下一步决定是否现场接入或后续测试。

---

# 2026-12-07 Qwen Audio 3.1 Realtime Flash接入规划完成，尚未实现

用户要求尝试新provider并规划接入，随后明确官方模型ID qwen-audio-3.1-realtime-flash 和官方页 https://help.aliyun.com/zh/model-studio/qwen-audio-3-1-realtime-flash 。本轮只公开文档GET核验、代码只读与规划；没有模型API调用、鉴权试连、模型回放、依赖安装、密钥读写、音频/SDK/ROS启动或默认供应商变更。默认仍StepFun+DPDFNet+AGC+auto+用户版web_research。

已核实该模型不是Omni，支持输入pcm16k/16bit单声道、输出pcm24k/16bit单声道（协议format字符串pcm，别套Step的pcm16）、server_vad/smart_turn/smart_turn_v2推荐/push-to-talk(null+commit+response.create；自动模式忽略commit)、原生enable_search且可同时Function Calling、search_options.enable_source、session.speech_rate原生0.5—2默认1.0、默认音色longanqian_v3.1。Flash专属页明确语音打断不支持，但系列通用文档描述打断/response.cancel，规划保守按不支持云端语音打断处理：保留本地ASR/Enter停播+旧response隔离、显式取消/新会话需实测。不要把普通云端barge-in支持当已确认。

北京/新加坡官方workspace域名 wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=... 与 ap-southeast-1 同结构，Bearer key与地区workspace匹配。需后续用户本机配置key/region/workspace，不在聊天提供密钥。计划新provider=qwen可选，默认仍stepfun；原生搜索优先，旧web_research工具模式可选但仍需STEP_SECRET调用Step搜索，不能错传Qwen key。语速1.0作对照，可单独1.2/1.4；50轮/300秒音频历史限制影响20题195秒输入+输出，需记录裁剪而非偷偷重连删题。测试遵循冻结配置每条件一次，不因答案不满改代码重跑。

计划docs/plans/qwen-audio-31-realtime-integration.md，一手审计docs/research/qwen-realtime-official-sources-20261207.md（research技能要求的资料agent已完成）；HTML见本轮最终链接。规划中的模块/配置/命令均未实现，目前--voice-provider qwen不能运行。后续按用户指示实施。

---

# 2026-12-07 prompt启动校验改为只要求文件存在

用户因foxy-g7_lwsd7激活ValueError追问，已用相同worker options的prepare复现park_knowledge拒绝无知识库标题；用户明确要求只校验prompt存在。GuideBot/configuration.read_prompt移除非空检查，仍正常读取UTF8文件，缺失抛FileNotFoundError；因此共享conversation/tour等prompt可为空。doubao.park_knowledge保留可选目录/内嵌资料提取，没有资料或固定标题返回空字符串，不再阻止启动；不恢复用户删除的资料，不改用户prompt。StepFun和豆包复用该逻辑。

相关单测覆盖空文件、普通聊天prompt、无知识库目录、可选内嵌资料及缺文件错误；StepFun settings用真实临时prompt读取路径验证。原失败worker options实际prepare已通过。未连接云端、未收音/播放/ROS或运动。dotenv第一行解析警告仍是独立问题，本轮未触及密钥文件；ROS只显示错误类型的日志简略问题本轮未扩大修改。现场需用户重新运行原命令并Enter启动。

---

# 2026-12-07 正式默认已统一StepFun＋DPDFNet＋AGC＋自动＋用户新版搜索

用户要求作为conversation与guide（CLI服务名tour）的默认回复链路并给测试。已正式接入：runtime/app/services.py两服务默认stepfun；tour不再走旧UDP/LocalVQE1.2路径，新GuideBot/task/guide/stepfun.py通过DoubaoTourSession+StepFunM260CSession复用M260C/打断/续讲/切点/动作控制，问答走StepFun。已准备的导览音频不重新生成，SeedDuplex音频资产不再限制在线回复必须豆包；显式--voice-provider doubao仍保留。当前导览3点位配置和conversation实际prepare已只读验证输出DPDFNet=True、AGC=True、search=True，无豆包auth需求。

StepFun settings开启listen_denoise/listen_agc，Frontend独立聆听DPDFNet实例＋AGC2，固定320采样20ms输入帧再打包发送，以便适配M260C256采样16ms采集，输出与实验一致；模式切换清空待发残量但监听DSP状态独立于唤醒状态。唤醒仍DPDFNet→SeACo、无AGC/VAD；导览播放期LocalVQE1.4→SeACo或Enter打断，监听不做AEC，普通对话不打断。默认force_submit=False，StepFun仍server_vad；Enter只作日志（导览播放期为打断）。新增降噪/AGC音轨沿用原诊断文件名，stop汇报真实AGC配置及stats。

正式web_search.py原样拷贝用户现用版本SHA256 322d3ed16f7a60327dd327547c2cce73e491467c086a9e2cd3d582ff3b845ce2，含用户后来加的“不超过100字”。来源旧单次试验code-snapshot/0/web_search.py，该文件在旧试跑后被用户改动（旧试跑当时hash45d...，不得声称100字版已当时实测）。未根据回复内容改写用户代码。StepFun适配器按用户版2参数search接口及VOICE_SEARCH_POLICY回传，移除旧focused_query/compact_result/程序补查/required_answer，调用预算仍3、硬上限6；旧相关分类单元测试换为用户版接口/原文透传验证。实验Replay的search callback也适配2参数。导览连接时注入当前播放器/续讲快照，不要求未注册get_tour_state工具。正式会话重启启用。

604项无硬件单元测试通过（/tmp/stepfun-default-unit-tests-final.log），含新StepFun tour继承与实际controller打断/续讲/切点隔离、默认路由、包长/增益顺序、云端server_vad及搜索闭环。另用真实录音48000起32000采样（2秒）比对新Frontend的256采样输入与实验Pipeline的320采样输入：最终输出32000采样逐字节一致。初次未固定DN输入帧时最多差3LSB，已通过固定320输入帧修正并重验；不把短段一致性当作现场实时性能保证。未自动采音/播放/ROS/动作，也未重跑云端问答内容实验，未安装依赖或重生成音频。

备份Git外 ~/.local/state/guidebot/backups/stepfun-defaults-20261207-023513；部署代码快照/604测试日志/native-dsp-check.json/manifest保存于 /home/fk/.local/state/guidebot/experiments/stepfun-default-deployment-20261207-024953。文档README、test/docs/conversation-controls.md、test/docs/web-search-configuration.md已标当前；test/docs/stepfun-default-acceptance.md提供两入口现场命令和日志预期，HTML /home/fk/.answer-me-with-html/pages/stepfun-default-20261207-024826.html。旧豆包验收文档保留为历史并提示新入口。未提交推送；现场需用户Enter验收，下一步按新反馈检查日志，不因模型答案不满意自动改搜索重跑。

---

# 2026-12-07 用户版web_search只跑一次，原文待人工审核

用户确认所写新版位于此前实验 final-code-snapshot/GuideBot/conversation/web_search.py（SHA256 45d053775e564a73b68d65e1fc4a9df11940c36b9a57fea16b4e74f3fc7928f8），明确要求采用这一版跑一遍，禁止因模型输出不满意改代码/重跑。本轮严格只执行一次完整原20题回放（StepFun+DPDFNet+AGC+auto；历史日期12/6、原连续缓存、20ms节奏、不用句尾标记提交、EOF15秒背景+30秒等候）。API无错误、complete=true，21轮实际回复；上传PCM逐字节与原缓存相同，所有源文件hash前后未变，未评分、未补测、未改用户源码。

独立实验适配器保留用户TOOL/VOICE_SEARCH_POLICY/search原样，桥接2参数search接口，跳过旧focused_query/compact_result/强制补查及固定兜底；传输和3次预算保留。当前园区prompt也独立快照；没有覆盖正式入口源码。所有运行前代码快照、脚本、manifest、上传/回复WAV和事件保存在 ~/.local/state/guidebot/experiments/user-web-research-20261207-012732/。联网题2→轮2、8→轮8、11→轮11、15→轮15和16、19→轮20，均保留完整provider response_id原文（包括工具前导如有，不只看最后一段）；web-questions-full-replies.md/json为5题，all-recorded-replies.md/json为全部21轮。run_policy明确Exactly one full replay；output_based_code_changes=0、output_based_retries=0。

本次按用户要求只交原文供人工审核，不自行纠正年份/日期/内容，不基于输出启动新的实验。初次搜寻时未见web_research文件，用户明确确认上面快照路径后才开跑；切勿后来误用仍在正式业务入口的旧web_search.py。用户如需正式接入或后续改动，按下一条指示处理。未现场录放/ROS/动作、未提交推送。

---

# 2026-12-07 StepFun语音搜索已完成真实验证（保留未解决限制）

用户回复账户“可用了”，随后跑完整原20题（StepFun+DPDFNet+AGC+auto），根 ~/.local/state/guidebot/experiments/stepfun-voice-search-20261207-002014/。新prompt+新搜索实现，历史日期12/6、同一连续DSP因果缓存、20ms节奏、非标定句尾提交；旧16组320条未覆盖。联网2/8/11/15/19均有实质答复，首轮旧→新字符72→33、488→111、219→76、555→72、252→38；实际音频17.14→6.08、113.78→27.76、51.94→19.14、115.04→16.18、50.98→8.66秒。合计1586→330字符、348.88→77.82秒。不宣称更准确/更快，首包4/5比旧长（旧可能过渡语）。Q8首轮命中延期日期，但成文日期被称发布；Q15入口对、最新政策不足。

实际发现并修复：Q11市区拥堵/平均速无法证明机场路线ETA；compact_result对route若无候选路线车程证据则required_answer明确无法确认。Q19模型query含预警却focus=weather，focused_query现优先显式预警/截止；alert若无官方同日期预警材料则required_answer。最初兜底长指令被模型读出，已改用verified“请原样说”用户消息+只朗读指令，最后spoken-fallback-retest/q11、q19成功只说自然一句无法确认，不再播内部指令/无依据数字。住房摘录同时选入口与资格/政策，不能只两段入口广告；通用后续回答提醒成文非发布、住房同时问政策入口需保留条件。

保留限制：policy-focus-retest/q08两轮仍未查到截止，q15虽有资格+入口但声称旧批次正在申请，现有证据未证明12/6仍开放，不计完美。不得声称5/5任务完美或稳定准确。独立补测与首轮完整20题分开，不将混合版本拼成最终正式20题成功率。真实最终38项相关回归通过；此前完整592项单元通过。8次完整/补测运行complete且无API错误，PCM逐字节等于各自选取缓存，p95额外调度迟滞0；旧12组272文件hash保持一致。初次402零音频记录在001453，manifest已指向恢复验证。

产物：web-question-comparison.csv、reviewed-comparison.json、final-targeted-retests.json、manifest.json、完整及每次补测events/上传/回复WAV、原始及最终代码快照、各次脚本、report.md；仓库报告docs/research/stepfun-voice-search.md。test/docs/web-search-configuration.md已更新，正式会话重启启用新逻辑，DSP默认不动。未现场录放/ROS/动作、未提交或推送。下一步按用户新任务。

---

# 2026-12-07 StepFun语音聚焦搜索已实现；真实语音复测HTTP402阻塞

用户要求落实“围绕问题缺口搜索→提取直接证据→先结论1—3句短答→追问展开”，并用StepFun+DPDFNet自动方案验证联网题。已修改web_search.py：TOOL可选question/focus、目标推断/补缺失日期、literal证据提取、保留地区批次/相邻条件、官方域名与原文时间字段、索引时间非发布时间、过滤高企辅导会报名和未指定机场的机场天气、按园区珠海/广东相关性过滤。模型证据回传不再每篇4000字全文，不调用另一个LLM摘要。新增STEP_SEARCH_RESULTS/EXCERPTS/TIMEOUT/MAX_CALLS默认3/2/20/3，secrets.env.example与docs/web-search-configuration.md已说明。

StepFun适配器initialize追加VOICE_SEARCH_POLICY并设置当前北京时间（历史instructions可明确固定日期）；工具结束后以response.create instructions要求先结论、1—3句约120字保留必要条件。若联网主题短空承诺且没调用工具，最多一次本地补查；先发pending_search给共享会话延长等待，证据以明确标注的用户消息注入，不伪造function_call_id；不是强制每题搜索，也不能修复云端没接话。输入item按聆听phase归属防止已知旧ASR污染补查；不改DSP或默认服务商。developer/conversation/prompt.md保留用户强烈接话文字，仅追加语音联网答法段。实验Replay的search callback与正式服务回调均先取raw搜索响应，再由适配器按原问题精简一次，避免双重摘录丢信息。

真实回放计划为原20题完整上下文，只审阅联网2/8/11/15/19，DPDFNet连续因果缓存+AGC开、云端自动判停，固定历史2026-12-06；新prompt和搜索实现同时变动，非单变量比较。首次握手HTTP402、0音频、0回复，用户已收到异步问题检查余额/额度，尚未答复。不能宣称新版模型更短/更准/更快。需用户恢复账户后补跑，不自动反复发起失败计费请求。

Git外证据 /home/fk/.local/state/guidebot/experiments/stepfun-voice-search-20261207-001453/：manifest、prompt快照、code-snapshot、replay.py、失败results/事件、offline-evidence-audit.json、report.md。离线仅重处理旧基线5次搜索响应，序列化字符32166→7449（-76.8%），不是token/语音长度/准确率。34项最终相关回归通过；完整592项单元通过（正确入口unittest discover -s test/unit -t .；首次漏-t .产生模块遮蔽导入错误，已正确重跑）。旧12组272文件hash仍一致，原16组320条数据未覆盖。未现场录放/ROS/动作、未提交或推送。正式短答模型行为待实测，不强行裁音频；弱事实或历史材料仍需模型如实说明未确认。

---

# 2026-12-06 新增不降噪无AGC四组：16组320条完成

用户要求回到所有模型对照，新增豆包/StepFun×不降噪×auto/1秒VAD×AGC关闭。沿用录制时旧prompt快照，不使用强化接话版，保留整段顺序上下文/搜索/20ms节奏/EOF15秒真实背景+30秒等候/尾键只事后计时，VAD仍1秒不是1.5秒。只API回放，无现场录放、ROS或动作。

四组（回应/确认完整完成/平均首音频秒）：豆包none-noagc auto12/11/1.343；豆包VAD11/7/0.190（5题提前开口，别把0.19当改善）；StepFun auto9/9/1.261；StepFun VAD20/16/8.066（12轮合并答20题，有延后回复，3题提前；不是所有题即时正确）。豆包VAD住房题跑成人社稳岗返还，连带诉求/小程序追问跑到粤省事；StepFun强制组四个联网题8/11/15/19如实说明无法确认或请求澄清，没有完成实际查询，不计完美。原评分标准不变。

新四组无API错误，实际上传16k PCM逐字节等于原声+背景完整20ms帧，未降噪/归一化/AGC；末尾192样本为12ms背景残量，原协议不flush，p95额外调度迟滞均0。原12组272文件hash、240行、12汇总及review逐项保持一致；Git外matrix/before-noagc-20261206-233751存快照。总实验root不变，现在all-questions.csv320条、summary16组、type-summary64条、reviewed-assignments16组，noagc-extension.json记录协议/hash/输入保真验证。StepFun强制组第1轮先答区位再search答天气，results文本只剩最后段；原始音频/事件完整，report新可选response_text_overrides按原始output_text.done补齐，原结果不修改、旧12组不重评。

实验CLI增加--no-agc（默认仍开启AGC，缓存AGC不能混用），条件名*-none-noagc-*，report追加已有无AGC条件。只实验代码变动，正式会话默认未动。7项相关无硬件测试通过，包含关闭AGC不加载增益处理器且PCM逐字节透传、事件补齐文本不改原始results、原端点与计时回归。未提交或推送。完整新HTML /home/fk/.answer-me-with-html/pages/questions-20-matrix-20261206-234446.html，旧12组页面保留。

---

# 2026-12-06 豆包强化接话prompt：四组降噪失败题补测完成

用户要求使用其最新prompt，只重试豆包GTCRN/DPDFNet×auto/1s提交四组未回应题。原CSV选出9条：GTCRN两组各1/6；DPDFNet auto13/16/17、强制13/16。读取并保存当前developer/conversation/prompt.md，不改用户prompt或正式默认；逐题独立会话，保留原连续DSP缓存、AGC、20ms实时节奏与计算耗时，取题开始至下一题开始，不用标定句尾控制；追加15秒缓存背景+等30秒。13/17附前题及原实际回答（无回复明确标注），不能当整段上下文完全复现。

结果仅DPDFNet auto第17题获得实质回应，准确回答粤当家小程序；其余8条无ASR文字/实质回答。强制组均收到提交确认后空答，不将空response.done计成功；API无错误，9条完整回放，实际上传PCM逐字节匹配选取缓存，p95额外调度迟滞均0。最新prompt要求接话仍未解决大多数漏答；没有同条件旧prompt逐题控制，不能因果归因或替换原12组240条统计。事件不足以定位声学门控/端点/生成的内部责任。

证据Git外 /home/fk/.local/state/guidebot/experiments/doubao-prompt-retry-20261206-232550/：prompt-snapshot.md、plan.json、replay.py、results.csv、reviewed-results.json、report.md，每条run含事件/上传WAV/回复WAV。初次切片尾部不足320样本导致长度不匹配，在GTCRN部分题停止；失败尝试目录232506完整保留，不能用于正式统计，attempts-note.md说明。修正为完整750tick背景后重试，全部校验通过。没有现场录放/ROS/动作，也未提交或推送；原12组未修改。

---

# 2026-12-06 更新StepFun密钥后补跑完成：12组240条已齐全

用户说“stepfun密钥已更新”，本轮沿用此前已约定协议，仅补跑GTCRN/DPDFNet × auto/1s静音显式提交4组。先验证新有效key realtime handshake与搜索均成功，不打印/保存密钥。之前4个HTTP402零音频失败目录已移入 matrix/failed-handshakes/20261206-230139，8组有效旧结果未重跑；matrix/before-stepfun-resume-20261206-230139含旧报告/评分和40个原始结果文件hash，补跑后逐一验证不变，旧8组summary/人工review也逐项相等。

新4组结果（回应/确认完整完成/平均首音频等待秒）：
- StepFun GTCRN auto：19/20，15/20，0.451秒；4题相对人工尾键提前开口，不能将均值0.45直接理解为更快完成任务。第20题无实质回应。
- StepFun GTCRN 1sVAD：20/20，16/20，2.472秒。高企截止仍给原7/27、8/27而未反映延期8/5、9/4；路况/预警答偏；人才住房把高新区80/60/40平方米标准泛化、未说明香洲为100/50/30，保守不计该题完美。
- StepFun DPDFNet auto：20/20，14/20，1.097秒。高企未查到日期，住房新增流程公示排序与已核验香洲公告不同（面积100/50/30是正确的，不要误判面积），诉求题请求澄清后追问接到住房程序，预警检索无法支撑当前无预警结论。
- StepFun DPDFNet 1sVAD：18/20，14/20，1.679秒。路况只有帮您查一下，不算回应；诉求题只有身份问候，不算实质回应；住房说11/16–30批次仍正在进行而当前12/6，时态错误。

4组均complete=true/error=null，全部因果缓存ticks回放，p95超出20ms帧预算的调度迟滞为0；实际上传PCM逐字节等于同源NS+AGC缓存完整输出，没有缺帧或剩余未送帧。其余条件、模型/提示词快照和日期、AGC、背景尾音、计时均沿用旧实验。没有启动任何现场收音/播放/机器人。未额外补跑旧组或修改正式会话默认DSP。

最终240条all-questions.csv、12组summary.json/csv、type-summary.csv和人工review在原Git外根 ~/.local/state/guidebot/experiments/questions-20261206-matrix/ 已更新。HTML完整可筛选报告 /home/fk/.answer-me-with-html/pages/questions-20-matrix-20261206-231716.html（254 table rows=汇总13+明细241），保留之前8组旧HTML便于追溯。新report rootbuild脚本现校验12组240行；旧8组脚本/文件有快照。experiment.json和stepfun-resume.json标记12完成、0暂缓、记录本轮更新，未含任何凭据。协议docs/research/question-matrix-protocol.md修正旧Step暂缓状态，运行和报告的业务代码本轮未修改，因此未重跑此前通过的单元全套，仅执行数据/时序/输入保真/旧结果hash/表格行数一致性检查；git diff --check通过。未提交Git或推送。

关键口径不变：有回应包含针对问题的澄清/答错，不等于正确；纯招呼/搜索承诺不计。完美是保守内容核验，未核实不等于已证明错误；首音频不是完整回答到齐；结束键仅用于事后计时，输入暂停时用pause事件外推尾键以免回复自己造成伪负值。两家搜索适配不同，Step工具n=3、正文4000字符上限等亦影响结果，不能把端到端结果归为纯基础模型能力差异。当前任务完成，下一步按用户新指令。

---

# 2026-12-06 20题修复与对照实验已完成（8组有效，StepFun4组用户明确暂缓）

用户已确认旧采集UI歧义：先显示“请说”而脚本要先按开始键，导致20题start/end交错一位。按用户确认，WAV0准备题1、第1次Enter结束题1、第2次开始题2……第39次结束题20、最后额外一次不用。已另存同级 questions-20261206-212353-bd8662-corrected，原目录完整保留；20段SenseVoice转录均能对应题目，仍有错词，不冒充逐字人工真值。入口现在开始键之后才显示问题；并修复capture停止期间队列超时被误报采集线程异常的竞态。

原实验要求与已确认口径均执行：2服务商×3降噪×AGC开×auto/1s无语音提交；不按标定句尾提交、未回复自然续播、回复/等待期间暂停源时间轴、EOF续15秒录得背景、结束键到首包音频计时。豆包搜索key已配置且直接搜索API HTTP200；StepFun原STEP_SECRET搜索API及实时function调用→结果回传→继续生成均已验证，无需另申请key。搜索默认STEP_WEBSEARCH=1、=0关闭。

有效结果（每组20题，格式回应/完美确认/平均首音频等待秒）：
- 豆包 不降噪 auto：11 /10 /1.676；1s提交：10 /9 /6.090。
- 豆包 GTCRN auto：18 /14 /1.626；1s提交：18 /16 /1.406。
- 豆包 DPDFNet auto：17 /14 /1.627；1s提交：18 /14 /1.562。
- StepFun 不降噪 auto：9 /9 /1.391；1s提交：17 /14 /13.345。
- StepFun GTCRN/DPDFNet×auto/1s共4组：握手HTTP402、0音频；用户明确“现在先跳过，我后面会让你补跑”。本轮未补跑，统计标未执行，不算0/20；以后需要用户再次授权才补跑，且不得重发已完成8组。

方法审计：第一批并行live算4条降噪链路CPU争用、p95超时7–10s，已整体移入 timing-invalid，不计入正式统计（包括当时旧审阅表/混合汇总）。随后单pipeline按固定320采样连续状态、无flush、无结束标记预处理；保存每tick可用的输出与实测compute_s，GTCRN RTF0.194122/DPDFNet0.656687。正式4组通过CachedPipeline校验输入hash，只在对应输入tick之后释放帧，async sleep补回真实实测计算耗时，不把预计算当零延迟；全部tick回放、p95超出20ms输入帧预算的额外调度滞后为0。此为因果流式缓存模拟实时，不是4个实时神经推理worker并行性能保证。原4组none基线p95=0有效保留。缓存单元证明即使磁盘已有后续音频也不提前发出。

证据根 ~/.local/state/guidebot/experiments/questions-20261206-matrix/：summary.json/csv、all-questions.csv（160行）、每组合questions.csv（20行）、type-summary.csv、reviewed-assignments.json（人工审阅问题→回复关联与判定说明）、experiment-report.md、experiment.json（模型/数据/代码hash）、reproducibility代码快照、8有效组实际上传与逐轮回复WAV/事件/处理统计、4跳过StepFun握手失败记录、timing-invalid排除4组、causal-dsp逐tick缓存。单一可筛选完整HTML：/home/fk/.answer-me-with-html/pages/questions-20-matrix-20261206-224742.html（174个table rows=汇总13+逐题161）。实测原文不能为文风lint改写，所以该证据页style off，不修改全局技能设置。160行合计118题有回应、100题确认完美，但跨条件总数不是稳定成功率。

评分：有独立语音但答非所问可记回应、完美否；多题合并不以candidate_ids/ASR全计成功，只关联实际答到的题，迟到补答关联原题；单纯承诺搜索和空答不算。完美按关键事实/真实上下文/可验证时效/恰当人工转介，非逐字匹配。无法独立核验当前预警或实时路况时不计“已确认完美”，不宣称已证明其答案错误。补充独立来源已核实2026高企延长日期、住无忧、5工作日公示/通知后10日内入住、真实运营方13318971674/住建局2635663、2026年9月21日安居房票、智慧安居微信小程序真实存在；不要再把这些公开信息泛称编造。具体评分原因在JSON/CSV，允许以后仅重评不重发API。

延迟：结束键仅事后评分，首包可能过渡语，不等于答案齐。源时间轴在判停/提交后冻结；如人工尾键尚未到达，以本轮实际pause事件wall/source外推该尾键，避免把自己的回复暂停加到尾键产生伪负延迟，标extrapolated_from_input_pause，其余observed_marker。负值原样保留，表示相对人工按键提前，可能按键滞后或真实截断，不凭负值直接归因VAD。Step强制组合8轮多题合并、后题补答造成平均13.345s，不把它误称每轮服务端固有13s延迟。

代码与文档：新增diagnostics/audio/{repair_question_marks,replay_question_matrix,report_question_matrix}.py，collector collect_question UI修复；新增conversation/web_search.py、StepFun function闭环及pending_search延长等待；SpeechEndpoint可选silence_s/max_speech_s，正式默认0.5/30不变，实验1/600；test/docs/research/question-matrix-protocol.md为完整协议；test/docs/question-recording-experiment.md含修复方式；test/docs/web-search-configuration.md更新已实现搜索。全仓624项通过 /tmp/guidebot-question-matrix-final-tests.log；新增缓存测试后29项针对性回归通过，git diff --check通过。未运行现场设备、未提交Git或推送，现有其他用户改动保留。当前实验已完成到用户授权范围，下一任务以用户新指令为准。

---

# 2026-12-06 20题标记重解释、搜索接入与12组回放（正在运行）

用户明确实验：豆包/StepFun × 不降噪/GTCRN/DPDFNet × AGC固定开 × 自动判停/本地VAD连续1秒无语音显式提交，共12组20题。用户已确认：回复期间暂停输入录音时间轴、先接通两家搜索、句尾Enter标记只事后计算“结束→首包音频”延迟（不参与控制）、EOF续发15秒同场景录得背景。不强制时不按题重置/提交，无回复自然续播下一题。普通原声正式聆听逻辑不被实验DSP改变。

用户确认录音 /home/fk/.local/state/guidebot/experiments/questions-20261206-212353-bd8662。旧UI提前显示题目，操作者先念再按Enter，与脚本start/end相反；先前按旧标签裁剪SV多为空/我，不是整轨没录到问题。用户明确真实序列：WAV0准备题1，第1次Enter结束题1，第2次Enter开始题2，第3次结束题2……第39次结束题20，最后额外第40次不用。已新增test/diagnostics/audio/repair_question_marks.py纯离线重解释，原始数据完全保留，新目录同级 questions-20261206-212353-bd8662-corrected，session.json存来源/原标记/hash、corrected-boundaries.csv、20 clips；原音轨引用旧目录绝对路径。修正后20段SenseVoice均有与题目对应内容但仍错词，transcripts-sensevoice.json在修正目录，不冒充人工逐字真值。SeACo整轨分段文字/字时间在 experiments/search-integration/recording-alignment.json，确认题1约2.99–7.83s而旧start8.128s。采集index时钟偏移首3.822末3.800约22ms差，不是几秒级漂移。

collect_questions UI已改collect_question函数：先等开始Enter再记录begin，然后才打印“（Enter）请说：[题]”，说完Enter记录end并打印“（Enter）说话结束”。旧录完source捕获错误为停止时queue.get超时、reader正常退出却被误判；m260c/capture.py在Empty后先检查stopping，回归覆盖此竞态。采集结束错误在20题之后，不影响原声数据。相关测试8+1项。

豆包用户已填搜索key。已通过本地读取确认开、key非空；真实 native 语音回放修正题2+AGC拿到天气文字/音频。另用该搜索key直接调用 https://open.feedcoopapi.com/search_api/web_search （Query/SearchType:web/Count:3）HTTP200、真实结果含 weather.zhuhai.gov.cn，已验证权限。native实时协议不会暴露所有搜索调用/来源，回答声称联网不自动当作完美；需要核验。

StepFun现有STEP_SECRET调用官方POST https://api.stepfun.com/v1/search成功，无需另申请搜索key。新增conversation/web_search.py：requests、3条结果、内容截断、错误脱敏；TOOL function web_search。stepfun_m260c.settings新增web_search默认STEP_WEBSEARCH!=0（默认开），session实例适配器传async搜索函数到executor。initialize声明并验证工具回显；recv收集function_call_arguments.done/output_item.done去重，在response.done有调用时执行搜索、发function_call_output和response.create，抑制工具前导播报的done，直到真实回答结束。shared _turns收到pending_search延长等待。每listen搜索上限3次、硬上限6。已真实API verified工具调用→搜索→回传→最终语音；证据 experiments/search-integration/stepfun-verified.json、verify-stepfun.py、doubao-verified.json、verify-doubao.py、doubao-search-api-verified.json。web-search-configuration.md、secrets.env.example已更新。同样源prompt双方附加当前北京时间2026-12-06避免模型自行用2025查询；没有改用户prompt正文。

新增test/diagnostics/audio/replay_question_matrix.py：API-only，不构造设备/模型唤醒/ROS，不现场播放。source为修正目录，20ms真实节奏；三种DSP在源音频推进时连续状态，NS→AGC2，StepFun16→24k；所有接收首音频和ASR/搜索/输入提交详细记录。VAD模型同现场Silero，silence_s=1，max_speech_s=600（不会用旧30s上限误触发）；SpeechEndpoint ctor允许可选参数，正式默认0.5/30不变。句尾标签只生成marker_walls/candidates，单元回归改变end_sample后上传PCM和commit序列完全一致。回复/提交等待时暂停源cursor，保持模型整段上下文。不强制不按题切会话；只有云端自然回复或提交后才重开listen。首2秒（SeACo核实人声2.99秒才开始）的真实背景循环补足EOF15秒，再等30秒，不手动EOFcommit。AGC/NS不归一化、不按题重置；live处理compute与pacing lag落盘；无flush提前偷看。

输出Git外 experiments/questions-20261206-matrix/，每条件results.json、events.jsonl、uploaded-16k.wav/实际wire.wav、reply-NN-24k.wav、pipeline.json。第一批none四组已完成，无网络/程序错误；真实回复轮次豆包auto11/vad1s12（含空答）、Stepauto9/vad1s8，有合并多题、截断和漏答，不能用轮次数当回答题数。其余gtcrn/dpdfnet八组已启动；其中StepFun的gtcrn auto/vad1s及dpdfnet auto在0音频时握手HTTP402，均不是模型0/20；已向用户通知并发异步问题要求检查余额/额度，用户随后明确“现在先跳过，我后面会让你补跑”，因此本轮不再补跑StepFun4组，报告标未执行，不能算0/20；以后只有用户再授权才补跑。豆包四组仍正常执行。exec session_id=91824，日志 experiments/search-integration/matrix-denoise.log；parallel4，2家条件混排。勿重跑已完成付费请求，CLI会跳过已有results.json。当前尚未做240题最终回答映射/任务评分，用户要求序号/问题/类型/是否回答/延迟/内容/是否完美与12组统计，必须继续完成。原问题没回复但下一轮实际补答可关联同一响应，不要仅凭candidate_ids认为每题均已回答。

计时注意：source回放在commit/ASR后暂停，如云端判停早于人工结束键，不能把后续回复暂停时间加到该结束键导致人为巨负延迟。应从该round的client.mute/commit pause事件wall及source_cursor向前推算尚未送到的少量尾标记（仅事后计时，明确标为extrapolated），否则用实际marker_walls。记录提前回答/截断。平均仅有回复题；是否完美按关键事实/上下文/真实来源与时间/人工转介，不以字符串完全匹配冒充语义评价。实时路况无专用导航接口时不得把常识45分钟当完美。native未暴露搜索明细时需要独立来源核查；独立5道联网题检索证据采集已启动 experiments/search-integration/ground-truth-search.py（exec67520），保存ground-truth-search.json。

全仓621项通过 /tmp/guidebot-repair-search-replay-tests.log，之后只修改文档及无算法变更。需要完成剩余回放、审阅评分、生成逐题CSV/统计/可读报告后再最终汇报。后续新增审计：四条live降噪pipeline并行使CPU排队，p95发送滞后7–10s，原降噪4组不可作为模拟实时正式结果，已移到matrix/timing-invalid（含旧审阅表/混合汇总）。有效none四组保留。当前正由 experiments/search-integration/prepare-causal-cache.py（exec26882）单pipeline因果流式预处理两种NS+AGC，保存matrix/causal-dsp/<mode>/{ticks.json,emitted-pcm16.bin,pipeline.json}，无flush、无标定句尾，记录每个输入320采样tick可发的输出帧及实测compute_s。GTCRN实测RTF0.194已完成，DPDFNet仍处理。新增CachedPipeline验证输入hash，只在对应输入tick释放帧，回放时async sleep补回实测处理耗时，不把预计算当作零延迟。缓存好后仅重跑豆包4组（--providers doubao --noise gtcrn dpdfnet --parallel 4 --cache-root .../causal-dsp），不要调用用户已要求跳过的StepFun组。缓存回归证明首tick即使缓存未来音频也不提前发出；单元通过。之后重新审阅新结果，旧4组评分不能直接复用。当前这轮尚未提交Git或推送。

---

# 2026-12-06 独立20题原声采集入口（待用户手动录制）

用户要求不回复、不接云端，持续后台录音，Enter交替标记开始/结束，固定混排20题供语音模型数据。入口 python -m test.diagnostics.audio.collect_questions；--list仅显示、不启设备。首次Enter授权后开启M260C串口，等首包就绪；每题显示“（Enter）请说：[题目]”，按下后念，下一行“（Enter）说话结束”再按结束。无需唤醒。stop/Ctrl+C提前退出保留数据，20题完成录500ms尾巴后停止。不运行ROS、SDK播放、动作、云端API、ASR/VAD/NS/AGC/AEC。未自动启动真实设备。

题库test/fixtures/audio/questions-20.json，源为当前developer/conversation/prompt.md（SHA256 6f58b475262553ad666d5ada3dd632ab68cfbb185885efaa724ebc1da5ee06f3）。8道原题1/3/6/9/12/14/16/20逐字原问+完整原答；5道追问4/7/10/13/17紧跟前题，context_question_id关联；5道联网2/8/11/15/19为园区出行天气/申报通知/机场路况/人才住房政策/实时预警，标注查询要求非伪造实时答案；2道转人工5/18为实时最终租赁成交信息和内部人才房审批承诺。类别交错固定顺序，不每次重排，便于逐字对照。操作者仅念问题、不念答案。追问数据无机器人回复，后续模型评估须先回放父题获取回复，或注入父题参考回答；不能孤立评估“那它…”；脚本参考文本不冒充人工复核转录，verbatim_verified=false。

每5题一个位置，默认计划距离1/1.5/2/2.5米，可--distances四个递增正数调整；提示移位，无新增确认键。planned_distance_m为建议值、actual_distance_m=null，不声称实测。每题只录一个位置，不足以对距离做严格控制实验；若需严格比较，后续同题多位置重复录制。

默认Git外 ~/.local/state/guidebot/experiments/questions-日期时间-随机编号/；--output可指定新目录（存在则拒绝覆盖）；沿用GUIDEBOT_M260C_SERIAL、GUIDEBOT_M260C_DATA_SERIAL或--control/--data。输出microphone-16k.wav（前6通道mean+round，与正式聆听相同）、microphone-8ch-16k.wav（设备8通道原始PCM16，不是8物理麦克风）、session.json（题目/答案/上下文、按键monotonic时间及当时已写样本数、状态、计划距离、采集stats/error）、capture-index.jsonl（seq/接收时间/写样本偏移/消费时间）、events.jsonl（标记与串口诊断、缺口只记录不填补）、prompt-snapshot.md、clips/question-NN.wav（标记前300ms后最多500ms）。源prompt变化会提醒且保留当前快照和题库源hash，不静默改题。波形writeframes逐包更新header，中断也保存；题目未结束则interrupted，不冒充完整。以收包时间和样本定位为准，不冒充硬件同步声学时间。无远端播放参考，因此该数据不用于AEC效果测试。

新增5项离线回归验证20题类型数量/原题原答与prompt一致/父题关系、list与取消不构造Recorder、模拟16ms原始8ch和mono逐字节保真/缺口/标记/裁剪、采集失败保留未完成题和WAV、拒绝覆盖。全仓612测试通过 /tmp/guidebot-question-capture-tests.log。文档docs/question-recording-experiment.md含完整列表、标注限制和命令；test/README.md已链接。未修改正式对话链路，未提交Git或推送。

---

# 2026-12-06 StepFun强制提交启动回执误判修复

用户foxy-w5hhzyi3在已连接后报“StepFun did not disable server_vad for explicit submission”。按diagnosing-bugs复现：仅连接API、用真实StepFunDialogue.initialize，无设备，发送turn_detection:null，真实session.updated回显turn_detection:{"type":""}，旧代码严格要求None而拒绝。旧7段forced实验的actual_vad也全部是同样空type回执；并不是这次服务端未关闭VAD。上轮只有null模拟回归、未跑真实握手，遗漏真实回执格式。全仓607项离线回归通过：/tmp/guidebot-stepfun-vad-echo-tests.log。

stepfun_m260c.py现接受显式null或dict type空字符串，仍拒绝缺失字段、空dict、false、server_vad及未知type。自动模式检查保持server_vad要求。session.updated新增安全日志turn_detection_present/turn_detection，不记录prompt或凭据。先新增真实回执回归并看到相同错误，再修复通过。

实际API握手复验PASS；正式adapter+本地SpeechEndpoint回放旧#6，20ms原声实时发送，本地3.78s判停，故意再等1s确认无speech_started/committed/response.created，再显式commit+response.create，收到文字和音频（639840个24k样本），内容正确解释一中心一站点三平台。未启动麦克风、扬声器、机器人。当前prompt导致回复先自我介绍，此轮只修连接校验、不改prompt。证据Git外 ~/.local/state/guidebot/experiments/stepfun-force-handshake/：probe.py/handshake.json（仅安全字段）、verify_turn.py/verified-turn.json/reply-24k.wav；无需启动硬件即可重验。原命令无需修改：python main.py --service conversation --voice-provider stepfun --force-submit。Enter仅日志语义不变。

---

# 2026-12-06 main.py供应商/本地VAD显式提交开关（待现场验收）

用户明确强制提交是StepFun录音实验的input_audio_buffer.commit+response.create，回车只作日志；随后确认“本地VAD判停后显式提交”。已实现main.py --force-submit/--no-force-submit，默认False，现有--voice-provider stepfun/doubao保留。普通对话默认StepFun、导览默认豆包；模型/SDK设备仍需操作者Enter授权，不自动启动实际音频或机器人。

原声16k/20ms实时上传，不加NS/AGC/GTCRN，StepFun仅连续重采样24k。新增processing/endpoint.py使用现有sherpa-onnx1.12.40+既有 ~/.local/share/guidebot/deps/seed-duplex-models/silero_vad.onnx（SHA256 9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6），GUIDEBOT_VAD_MODEL可覆盖，缺失报错、不自动下载。阈值0.5/最短人声250ms/静音500ms/最长连续人声30s；512采样VAD窗从同一已上传PCM流有序拼接，触发句尾的20ms包先发再commit，停止后续上传等待回复。每次_listen重置，旧队列由现有epoch与discard隔离；完全不按Enter也自动判停。每次标记仍只有SpeechMarks日志，无控制请求。

StepFun force开启时session.update turn_detection=None并验证回显，adapter commit时依次发送commit和response.create且禁止本轮重复提交/继续append；下一轮clear重置。关闭force保留云端server_vad4999，--vad-energy只影响云端自动模式。豆包force只发送commit再mute，不发送不支持的response.create、不关闭其云端判停；不能称与StepFun完全相同或保证强制出答。豆包导览提问支持force；旧StepFun导览不支持，明确拒绝。无可见输出的response.done/response.output_audio.done结束等待并恢复收听（导览恢复逻辑沿用）。日志local_vad_ready/start、explicit_submit、cloud committed和first_text/audio区分检测/提交/出答。

测试发现当前用户工作区已删除developer/conversation/knowledge/Q&A.md、把知识库合入prompt。未恢复删除文件，park_knowledge兼容从现有prompt非空“## 知识库”节取事实，独立目录存在时优先沿用，二者都空仍报错。新增覆盖无目录inline读取、空节拒绝；相应现有配置测试改为校验实际知识加载而非强制旧目录。

新增6项回归覆盖CLI/工厂、云端VAD禁用确认、commit/create顺序与防重、判停尾帧先上传且旧积压不误传、两轮连续收听和迟到ASR、无输出恢复、强制模式回车仍日志、VAD分帧/reset。全仓606项通过：/tmp/guidebot-force-submit-tests.log。未调用云端或硬件现场测试。额外离线旧7段隔离片段+最多2s数字静音（非现场背景）检测6/7，弱#5未触发；结果 ~/.local/state/guidebot/experiments/stepfun-local-endpoint/results.json。0.4/0.3仍漏#5、0.2句尾不稳定，不宣称调低更好。之前已知句尾的显式提交7/7回复不能当实时VAD成功率。

验收命令：python main.py --service conversation --voice-provider stepfun --force-submit；对照改--no-force-submit；切豆包改--voice-provider doubao。Enter授权→小创唤醒→问候播完→提问→停顿约500ms→看explicit_submit和首回复；回车只标记，stop/Ctrl+C退出。README、controls、acceptance已更新。现有其他未提交/未跟踪内容保留，未提交Git或推送。

---

# 2026-12-06 GTCRN离线处理与转录（未上线）

用户在原声RMS不达标后要求试GTCRN。本轮只离线处理/测量/转录/试听，无语音API或设备调用，正式仍原声。复用GuideBot Python3.8已安装sherpa_onnx1.12.40 OnlineSpeechDenoiser，下载官方单输入降噪gtcrn_simple.onnx到 ~/.local/share/guidebot/deps/GTCRN/，535638字节，SHA256 e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534；不是LocalVQE目录内GTCRN-AEC变体，无pip/依赖变更。

完整ob43l12_麦克风154.88秒保持流式状态处理，16k/256hop/CPU1线程，无AGC/归一化，flush输出2478080样本与输入同长，用户强语音窗相关峰0采样偏移（相关0.753）。耗时18.15秒RTF0.117，仅离线吞吐非实机并行保证。沿原标记测量，#1–#7背景变为−71.96/−65.86/−67.17/−65.43/−75.26/−67.58/−63.28dBFS，停顿抑制24.4–36.3dB，全部低于−45。发言标记内混音为−45.86/−45.35/−39.05/−41.83/−48.28/−45.47/−43.26。仍不能将混音当纯人声，也不能以静音噪声底推断真实SNR。能量下降含被去掉的噪声，不能直接称人声衰减相同dB。

双模型中性热词转录：#2入驻企业改善，#3保持；#4原声SeACo/SenseVoice都“湘企驿站是什么”，GTCRN后“想起一站式”/“相西一站是”；#5末尾问句进一步丢失；#6原声SeACo完整三平台，GTCRN变“一中新一站点三平台直播市场”；#7也退化。#1 SeACo仍完整，SenseVoice从水煮牛肉变水煮流。为排除电平因素额外做GTCRN固定+12dB诊断（不是AGC），7段无削波、峰值−15.6到−9.9，但关键错词未稳定恢复。不能只用音量解释，也不能根据两种本地ASR直接断言云端一定更差；不建议未做云端对照即上线。

全部外部证据 ~/.local/state/guidebot/experiments/ob43l12-gtcrn/：gtcrn-16k.wav整轨、原声/GTCRN/+12dB七段连播（三条只在片段间加500ms静音供试听）、clips/逐段、results/transcripts/final.json、处理/转录脚本与report.md。RMS不使用拼接静音。后续可复用这些片段做云端对照，本轮尚未执行GTCRN语音API回放。

---

# 2026-12-06 ob43l12_原声RMS核查

用户询问7段语音是否符合纯人声RMS≥−37dBFS、背景≤−45dBFS。原始16k单声道PCM16按标记时间映射测量：#1–#7发言标记内混合RMS分别−36.67/−35.39/−33.99/−36.26/−37.81/−36.92/−36.33；发言前1.5秒背景分别−38.51/−38.45/−37.95/−38.35/−38.96/−39.05/−38.84dBFS，全部超背景上限约6–7dB。所有背景区间在listen，无机器人播放。#1→2/#2→3/#5→6/#6→7间去掉两端各1秒的长停顿为11.04/6.08/7.45/3.67秒，RMS−38.34/−37.97/−38.99/−39.07，同样不达标。

关键限制：发言栏为人声+噪声，含句中停顿，不能冒充纯人声；没有干净人声真值，无法可靠断言纯人声≥−37达标。不做不稳定的背景能量相减来伪称精确人声/SNR。整体结论是背景明确失败、纯人声项未能证明达标，因此不能称这批音频满足准入质量。不能只因人耳可辨就全部归责服务商，直接整体放大也会抬噪声。脚本、JSON和report.md在Git外 ~/.local/state/guidebot/experiments/ob43l12-rms-audit/。未调用API、启动设备或改策略。

---

# 2026-12-06 豆包input_audio_buffer.commit录音API实测

用户要求实测豆包是否能类似StepFun显式句尾提交后出答。仅回放ob43l12_原7段标记原声，16k/无NS无AGC无AEC，500ms原背景前缀，20ms发送节奏（尾包可短），每段独立会话。使用正式DoubaoSession._connected_dialog/_open_dialog而不构造设备或模型；步骤unmute→append→input_audio_buffer.commit→mute，不发送response.create。7/7收到input_audio_buffer.committed确认，4/7可见回复：#2/#3/#6/#7有，#1水煮牛肉/#4香企驿站/#5第一遍三平台无。成功首回复距commit约0.37/0.45/0.41/0.27秒。

失败3段首轮均无ASR started/delta/completed、无可见输出，但response.done已返回。初版脚本以audio.done等待，导致无音频案例走满25秒窗口；这不是服务端一直未结束。随后对#1/#4/#5加入固定问候请求后独立复测，按response.done或audio.done结束，仍0/3回复。复测done usage确认input audio tokens=56/44/52、output audio tokens均0，虽计了内部text tokens但无可见文字，不能猜测内部内容。明确区分commit确认、轮次结束和实际回答。豆包支持强制判停，但本次不保证强制出答；StepFun前次7/7还使用关闭VAD+response.create，控制机制不同，不宣称严格优劣排名。

证据在Git外 ~/.local/state/guidebot/experiments/doubao-ob43l12-forced/（results/summary.json、逐段输入/回复WAV、完整API事件、run.py、greeted.py和greeted/追加复测、report.md）。未启动设备或播放音频，未改正式对话逻辑、默认服务商或回车。普通对话仍StepFun，导览仍豆包；回车只记标记。当前API实测为单次独立片段，不承诺现场成功率。官方协议支持commit已重新联网核对，但不能据文档能力推断7/7回复。

---

# 2026-12-06 普通对话切换StepFun，保留M260C链路（当前默认）

用户要求普通对话从豆包改StepFun，并明确确认“保留当前M260C原声上传、静息唤醒和回车标记，只替换云端”。runtime/app/services.voice_provider默认conversation/空service→stepfun，tour→doubao，显式覆盖保留。services.prepare/build规范化provider后路由conversation/session到新StepFunM260CSession；旧低层RealtimeSession仍保留兼容与旧导览，正式普通入口不再走G1组播旧前端。导览模型、缓存、动作与默认豆包不变。正式命令python main.py --service conversation；显式--voice-provider doubao切回。

新GuideBot/conversation/stepfun_m260c.py：StepFunM260CSession复用DoubaoSession的M260C/唤醒/缺口/标记/半双工策略，StepFunDialogue仅转换云端协议。原声16k/20ms，经连续audioop重采样到StepFun要求24k；没有NS/AGC/本地VAD或回车commit。server_vad沿用4999门槛、prefix500ms、silence300ms。静息DPDFNet→SeACo两秒窗一秒步长，普通播放不打断，Enter只作发言日志，stop/Ctrl+C退出。已扩展资源RPC与终端标记到共享StepFun前端。StepFun用STEP_SECRET/STEP_API_KEY，直接注入与豆包相同本地园区资料，不强制依赖旧检索缓存；显式sync才发布检索并校验回执。未改密钥文件。

StepFun事件顺序与豆包不同：input_audio_buffer.committed结束输入/计轮，最终ASR可能晚于回复。适配器保留原事件诊断，shared _turns识别StepFun commit；已知item的迟到ASR只记日志，不关闭下一轮上传、不重复计轮。response_id用服务端真实ID，response.done保留completed/incomplete状态。问候通过text item+response.create生成；实际API验证返回精确固定问候，后续#6原声自动回复三平台。此验证绕过设备构造，只连接API。

音轨：shared microphone-uploaded-16k.wav现为StepFun重采样前源输入，实际发送PCM为microphone-uploaded-24k.wav，stepfun-uplink-index.jsonl关联24k输出和16k输入偏移/listen_phase。首包转换可能少1采样点，后续状态连续。result.model正确为stepaudio-3-realtime-preview，cloud_rate=24000/frontend_rate=16000，uploaded_bytes为实际24k字节，uploaded_frontend_bytes为16k源字节；关闭诊断仍计真实wire样本。所有音频/模型/凭据继续在Git外。

联网录音API回放结果在 ~/.local/state/guidebot/experiments/stepfun-ob43l12-replay/（summary.json、逐段自然/forced事件、输入与回复WAV、report.md、adapter-smoke/）。每段独立会话，500ms录得背景+原标记裁剪+12秒真实背景循环，不播放回复、不启动设备。原始7段在server_vad 4999下5/7回复：#2/#3/#4/#6/#7有，#1水煮牛肉与#5第一遍三平台无。原豆包漏答四段中#2/#6这次回复，#1/#5仍未恢复。诊断性关闭VAD、显式input_audio_buffer.commit+response.create后7/7有回复；这是单独实验，绝未应用到正式链路，也不绑定Enter。#1门槛0额外探针也无回复且服务端未回显0，不据此认定所有阈值无效。不可把forced 7/7冒充自动成功率；片段独立上下文、单次采样不能保证现场稳定性。最终ASR未采集到的#4自然/#5 forced已返回正确内容，可能是ASR晚于结束，不能误判听不懂。

新增11项StepFun适配回归（连续重采样、mute不commit、真实ID、server_vad回执、晚ASR不阻断第二轮、默认服务路由、凭据脱敏、wire统计、model/rate、显式知识库确认、带动作构造的lead_ms），全仓600项通过：/tmp/guidebot-stepfun-m260c-600.log。实际新协议API冒烟问候+#6回答通过。README/终端提示/预检/控制说明更新；预检不再对默认StepFun要求旧知识库同步缓存。未自动启动真实麦克风/扬声器/机器人，未推送；待用户手动Enter验收。

---

# 2026-12-06 ob43l12_按发言标记复盘

用户仅要求分析已标记但未单独回复的片段，不分析未标记发言。会话路径 ~/.local/state/guidebot/ros2/foxy-ob43l12_/session。7段标记：#1=17.34–22.02秒“我今天想吃一些水煮牛肉”，#2=35.06–37.72“想找一些入驻企业”，#3=45.80–48.30重复入驻企业，#4=89.88–92.17“香企驿站是什么”，#5=111.80–115.39疑似“一中心一站点三平台指的是什么”，#6=124.82–128.02重复三平台，#7=133.68–137.05再次重复。时间均会话elapsed。#1/#2/#5/#6未单独收到回复，下一次发言前分别等待13.04/8.09/9.44/5.67秒。

采集9680包，序号无缺口，gap_filled_samples=gap_resets=0。5段实际发送上行与原声对应整段逐字节一致，7段标记裁剪也一致；4265包均320样本/20ms。发送相对对应采集包延迟中位24.4/P95 42.8/最大50.3ms，未见几秒级本地排队或漏传。发送完成不等于每包服务端确认，但第一组云端最终转录含前两句，提供实际被云端识别的证据。

第一组到49.15秒才有一条最终转录：“今天想吃一些水煮牛肉，想找一些入驻企业，想找一些入住企业。”49.33秒开始回复企业内容，未答水煮牛肉；#3结束到首回复1.03秒。第二组直到#7后137.89秒最终转录“一中心、一站点、三平台指的是什么？”，138.06秒回复；#7结束到首回复1.01秒。#4成功对照为0.85秒。两个本地模型对#1完整一致；#2 SenseVoice正确/SeACo物资企业；#5两者错词明显；#6 SeACo完整正确/SenseVoice错词；#7 SenseVoice正确。不能将全部漏答归因于听不清。可定位云端未及时为每段发言形成独立轮次，现有日志不含中间ASR/VAD判停/内部应答决策，不能断言其唯一内部原因。

新增健康诊断还捕捉到独立问题：launcher首次health在8.46–13.47秒5秒超时后重试恢复；对应conversation→session ROS往返从8.46秒一直到128.50秒120秒TimeoutError。语音期间仍连续低延迟上传，没有证据将其当漏答原因。该请求慢点已定位到ROS往返，不再仅泛称整个系统CPU繁忙；具体DDS/executor等根因未验证。

本轮仅离线分析，没有更改运行策略、启动设备或上传云端重放。全部裁剪、双模型转录、上传映射、evidence.json及report.md保存在Git外 ~/.local/state/guidebot/experiments/foxy-ob43l12_-audit/。原声与上传轨相同，识别一次后共用结果，未伪称两者独立推理。marked_elapsed用于映射原声；裁剪前250ms后500ms并按16ms包量化，报告有原声WAV时间。能量比较是混音RMS对发言前停顿RMS，不是真实SNR。后续要查云端内部轮次原因，需要补记中间识别与轮次边界事件；不要因reply候选mark_ids含[1,2,3]就把前三条都判为已独立回答。

---

# 2026-12-06 聆听期Enter发言复盘标记（当前终端语义）

用户要求按键只记日志、不控制对话。豆包普通对话和导览聆听期空回车切换发言开始/结束；未手动结束而收到非问候/非续讲过渡的首段云端回复文本或音频时自动结束。标记已开启时，即使ASR-final已关闭聆听进入等待回复，回车仍只结束标记。普通对话空回车不再停止，在非聆听且无开启标记时只记ignored；stop或Ctrl+C退出。导览播放期与没有开启标记的等待回复期，空回车保留原打断/取消语义。初始Enter硬件授权与显式StepFun终端行为不变。

实现：GuideBot/conversation/speech_marks.py为纯诊断状态，独立锁，不操纵上传、mute、VAD、唤醒、播放或对话状态。runtime/app/terminal_input.py独立读stdin、记录monotonic按键时间，并通过资源IPC op=speech_marker调用session.mark_speech；不等待主循环的ROS健康请求。普通stop等控制仍交主循环。标记RPC失败时本次回车不退化为控制。tour未消费的空回车才走原控制入口；晚到但时间位于自动结束之前的结束按键记ignored/auto_ended，防止误打断。

事件在session/events.jsonl：speech_marker.start/end/asr/reply/unanswered/ignored，关联mark_id、listen_id、marked_elapsed、start_elapsed、duration_s、response_id和候选mark_ids。marked_elapsed为读键相对会话启动时间，事件elapsed是写入时间。多段标记对应同一云端回复时只记录候选，不宣称每句话均得到独立回答。取消、换聆听轮次或stop时关闭未完成标记并记录unanswered；reason=cloud_reply只用于真实首段回复，不是ASR-final。按键不能恢复缺失音频，也不自动重传。

17项新回归验证标记开关前后WebSocket事件、PCM与上传字节完全一致，覆盖自动/手动结束、延迟按键、等待回复、多个候选、未回复关闭、session fence、资源RPC只调用诊断方法、终端读键不等待主健康循环及真实events时间字段。全仓589项通过，日志/tmp/guidebot-speech-marks-all.log。本轮没有自动启动真实会话或设备，动作套接字测试沿用上一轮UUID私有隔离。README、控制说明、验收和架构同步；需退出旧会话重启后手动Enter验收。未推送。

---

# 2026-12-06 采集缺口分级与ASR任务保留（当前策略）

用户明确要求同时实现小缺口补静音、大缺口重建窗口，以及保留完整位于缺口前的ASR任务。现SMALL_GAP_SAMPLES=1024：≤64ms（4个16ms采集包）补入等长原始零值输入，沿当前模式DSP和分帧继续；>64ms清DSP与待拼接缓存，向音频队列放有序空AudioFrame标记，识别线程在该位置调用WakeWord/ASRWakeDetector.discontinuity。discontinuity清pending重叠、推进pending_start，但保留完整的在途job；mode epoch不因普通正向缺口改变。模式、播放token变化仍硬reset拒绝旧job；采集序号倒退仍硬重置。Frontend.detect只在识别线程操作ASR状态，capture线程不直接重置ASR。

采集capture.gap新增missing_samples与policy（silence/reset_window/reset_clock），Frontend.stats增加gap_filled_samples和gap_resets。聆听仍原声直传，仅对确认的小缺口补静音，20ms分帧不变；原始麦克风轨不伪造缺失内容，处理/上传轨可含补入静音，审计不能再要求含缺口轨整段逐样本等同原声。64ms为工程初值，未做多场景最优阈值排名。

真实录音回放：foxy-1p30z8n9首次唤醒阶段、相同优化后DPDFNet和SeACo、相同35次真实序号缺口。两版ASR在sample_offset=64000都识别“加个小创嗯”；旧reset_all最终0次有效唤醒，新graded成功1次（原声6.368秒位置，回放约6.64秒，不是原会话elapsed）。35次缺口最大48ms，合计11776样本/736ms，新策略全部补静音无窗口重置。大缺口保留/重复缺口/禁止跨缺口拼接、模式和播放token隔离、原声分帧及真实_capture入口有9项新回归。证据在Git外 ~/.local/state/guidebot/experiments/foxy-1p30z8n9-gaps/（replay.json、日志、脚本与report.md）。

本轮全仓测试首次572项中2项native序列测试失败，定位为旧测试使用固定全局抽象套接字g1_arm_motion_library，本机另有/home/kwx工程真机动作服务占用。测试误连该服务并发出了动作类测试请求，实际关节动作未确认；不能宣称本轮完全未触及硬件。未停止或操作其他工程进程。已将test_motion_server与test_sequence_cli共3项套接字测试改为每次UUID私有--socket-name，服务端/客户端同时指定；隔离3项通过。隔离后全仓572项通过，最终日志/tmp/guidebot-gap-policy-all-isolated.log。语音回放未访问设备或豆包，后续实机会话仍需用户Enter启动。未推送。

---

# 2026-12-06 首次唤醒丢包与ROS健康检查迟滞

用户撤销了对foxy-1p30z8n9的“经AEC上传豆包是否回复”问题，改查首次唤醒时ROS健康检查超时和采集丢包。用户术语偏好：以后在对话场景提到AEC，先确认是否其实指AGC，不擅自按AEC展开。

会话音轨/索引证实：128包采集队列达到上限，11.804–20.988秒35次capture.gap合计丢46包（736ms）。静息降噪完成相对采集延迟从3–6秒段中位18ms升至10–15秒段中位2019ms/最大2111ms。12.493秒旧ASR窗口命中“小创”，但此前连续缺口已重置前端代次/识别窗口，未形成有效唤醒；31.47秒才有效唤醒。不要绕过连续性隔离来接受旧结果，也不要通过放大队列掩盖迟滞。

真实模型离线比较：DPDFNet并行SeACo，12秒音频原2线程10.74秒、1线程9.15秒。16ms定时回放真实128包队列、各1000包，原2线程与候选1线程不空转均0丢包；峰值15→8包、排队最大232→125ms，输出PCM哈希一致。未复现当时46包丢失，不能保证现场负载下无丢包。已把DPDFNet ORT intra_op设1并关闭intra/inter spinning，模型/滤波/2秒窗1秒步长不改；问题聆听仍原声直传。

ROS提示来自launcher首个health RPC超过5秒，重试2秒后恢复；原ros.log/result无节点健康失败，未记录各跳耗时，不能确定当时慢在DDS、ROS executor、IPC还是CPU调度。不得声称已找到ROS唯一根因。新增根目录health-checks.jsonl：launcher第一次/重试、conversation的ROS往返、session逐节点/worker/host心跳耗时；只记阶段/异常类型，不记请求体/凭据。5秒+2秒重试及节点失败退出策略不变。未自动重启进程、硬件、录放音或调用云端。

全仓563测试通过（/tmp/guidebot-wake-health-all.log），ROS节点Python编译通过。数据和脚本在Git外 ~/.local/state/guidebot/experiments/foxy-1p30z8n9-health/，有audit.json、bench.json、replay.json及report.md。待用户手动Enter复测采集队列/丢包与health-checks.jsonl，未推送。

---

# 2026-12-06 豆包所有聆听固定原声直传（覆盖下方旧开关方案）

用户离线试听后确认：普通对话及导览被打断后的提问，均直接上传M260C原始混音。Frontend.listen不执行降噪/AGC/AEC/VAD/SenseVoice；保持16kHz、20ms/640字节分包与豆包云端判停。Frontend不再实例化AGC2；agc2.py保留供离线实验。audio_settings强制listen_denoise=False、listen_agc=False，旧环境变量或旧配置即使设为1也不再生效。audio.json只保留aec_threads。启动提示、README、验收说明和架构计划同步。

静息唤醒仍为DPDFNet→SeACo两秒窗一秒步长；导览有效播放期仍为LocalVQE v1.4→SeACo打断。普通播放不打断，导览回车及动作逻辑不变。实际上传轨microphone-uploaded-16k.wav现在是收听阶段原声拼接，需结合audio-index映射原始麦克风轨，不能按整文件时间直接比较；AGC轨不再产生处理音频。

普通对话/导览与旧开关置1的原声逐字节回归、分帧连续性、唤醒/AEC状态与退出回归通过；全仓559项通过，日志/tmp/guidebot-raw-listen-all.log。未启动硬件/云端，未推送；需退出旧会话后手动Enter验收。离线AGC/AEC试听、双模型转录及音量证据在Git外 ~/.local/state/guidebot/experiments/foxy-jo09ljdw-agc-ab/ 与 foxy-jo09ljdw-aec-ab/。当前AGC2默认参数对未降噪原声未提升音量/识别，VAD漏检弱语音；无独立干净人声/噪声真值，不宣称测得真实SNR增益。

---

# 2026-12-06 jyzm7hkx普通对话第二轮未上传修复

实机音轨审计：本次listen_denoise=False、listen_agc=True，实际发送轨microphone-uploaded-16k.wav为19.02秒/951包，每包320样本；AGC轨66.17秒，静息降噪轨10.72秒，原混音96.144秒。上传只发生在会话19.09–38.13秒；第二次52.99秒提示listen后直到100.08秒采集结束无上传。原因是第一轮ASR完成后awaiting_reply=True，在回复排空后重新进入listen时未清除，而新增上行门控要求not awaiting_reply，导致后续音频被客户端丢弃。

已在普通对话回复排空转listen处清除awaiting_reply和上传时钟；新增同一连接连续两轮ASR/回复/上传回归，先复现第二轮超时、修复后通过。全仓519项通过，日志/tmp/guidebot-consecutive-all.log。未调用云端或重启设备；原会话文件未修改。诊断和测试证据保存在Git外 ~/.local/state/guidebot/experiments/foxy-jyzm7hkx-audit/。该会话另记录31包采集丢失，主要发生于唤醒阶段，不将其误当第二轮整体未上传的原因；采集压力仍待分项分析。

---

# 2026-12-06 vkppmeih串口诊断字段修复

用户第二次实机进入串口读帧后失败：serial.frame事件传kind字段，DoubaoSession._audio_trace再传入_write_log(kind, **details)，发生参数重名。已把串口元数据命名为frame_kind，不改固件解析。新增真实合法协议帧→真实session诊断回调的回归，先复现TypeError再通过；全仓518项通过，日志/tmp/guidebot-serial-trace-all.log。未启动实机/录放音。证据保存在 ~/.local/state/guidebot/experiments/m260c-startup-vkppmeih/。用户需重跑根目录main.py普通对话命令。

---

# 2026-12-06 o33p7tmi启动失败与stop生命周期修复

用户实机日志显示豆包TLS/会话、SeACo与扬声器准备成功，但M260C控制串口识别失败，microphone_packets=0。本机只读检查/dev/serial/by-id与by-path均不存在，无ttyUSB/ttyACM，sysfs USB仅主控制器、Hub和Realtek网卡，没有CH9102/ListenGo，当前需要恢复M260C的USB数据连接或供电，不应凭空指定ttyUSB0。未打开串口、录放音或重启硬件。

排查同时发现本轮整合清理钩子写成DoubaoSession.close，实际VoiceWorker调用stop。已改为stop并调用super().stop，确保前端/ASR线程池释放及结果标识为seeduplex/16kHz/M260C；原o33p7tmi结果的StepFun模型标识是该缺陷导致，不能据此认定用错云端，原始日志未修改。新增两项stop回归先红后绿；串口检测增加缺失/多设备两类明确提示和两项只读回归。全仓517项通过，日志/tmp/guidebot-serial-stop-regression.log；无真实设备操作。新证据保存在 ~/.local/state/guidebot/experiments/m260c-startup-o33p7tmi/。

---

# 2026-12-06 M260C语音模块接入豆包主框架（当前状态）

用户要求立即统一入口，以远端豆包d53ab0f为底座，只替换语音模块与策略。本机原代码先保存为19641a0（codex/local-before-doubao-unification-20261206），完整工作目录备份在Git外 ~/.local/state/guidebot/backups/doubao-unification-20261206/（含私有配置，目录700）。当前工作分支codex/doubao-m260c-unified，正式入口根目录main.py，旧workspace与m260c_adapter不再作为正式入口；原型代码可从保存分支恢复。

最终规则覆盖此前workspace的VAD/SenseVoice与16ms上传方案：普通对话Enter授权后，DPDFNet→SeACo两秒窗一秒步长等待“小创”，无VAD门控/AGC；问候后持续问答。收听问题无本地VAD/SenseVoice，原声→可选DPDFNet→可选AGC→豆包云端判停，16kHz/20ms/640字节，沿用远端上传，无校验大首包。收听降噪默认关闭、AGC默认开启，独立启动开关GUIDEBOT_DOUBAO_LISTEN_DENOISE与GUIDEBOT_DOUBAO_LISTEN_AGC；不影响静息DPDFNet或导览AEC。

普通对话播放期不打断，不运行AEC，空回车或stop退出；旧终端wake打断命令与RPC不再可用。导览选点位并回车启动，实际播放讲解/回答时可说“小创”或空回车打断，AEC仅此时运行LocalVQE v1.4→SeACo，无额外降噪/AGC/VAD。导览被打断后与普通对话使用同一收听路径；云端确认问题、等待回答时前端off，无另一条语音唤醒或AEC，仅回车可取消等待。原导览句首恢复、动作取消与剩余动作裁剪保留。普通首次唤醒与播放打断已解耦。AEC的有效播放token结束不缩短远端is_playing的尾音等待。

硬件代码位于GuideBot/robot/audio/m260c；语音状态、分帧和策略在conversation/processing/frontend.py，SeACo在wake.py、DPDFNet在denoise.py、异步参考与逐轮校准在reference.py，底层LocalVQE兼容本机回调与远端锁/关闭保护。私有workspace/config.json认证字段已无覆盖迁入~/.config/guidebot/conversation.env，保留既有字段和环境变量优先级，未打印密钥。正式配置为GuideBot/conversation/config/frontend/audio.json及远端env体系；不再依赖KWS模型或旧拼音格式。

本机已编译foxy-core-v2/install和motion/build-live-a-core-v2/motion_library_server，离线注册远端11段音频/100动作。修复源机器/home/kwx路径无权限stat时回退仓库确认音源的问题。未修改assets/motions或GuideBot/actions/prompts。远端两组旧测试在未修改d53ab0f中复现11项失败，已补中性姿态夹具并更新到当前0.7秒/核心时长参数；未为迁就旧测试修改生产动作策略。

全仓单元、真实模型离线串联与只读预检已执行，最终数量和日志见Git外 ~/.local/state/guidebot/experiments/doubao-unification-20261206/。真实模型离线输入为iyzifod4原始混音和参考，仅验证加载/分帧/模式运行，不是效果排名。云端、串口、扬声器及机器人均未自动启动；需用户手动Enter验收。已知17/29秒唤醒漏检未宣称修复。验收入口与四种开关组合见 test/docs/doubao-m260c-acceptance.md；架构见 test/docs/plans/doubao-m260c-unification.md。未推送远端。

---

# 2026-12-05 正式实时对话默认豆包

按用户要求，runtime/app/services.py统一默认voice_provider=doubao，conversation与tour均生效，显式stepfun仍保留。launcher帮助、conversation-controls启动命令及tour-versions同步。正式CLI、菜单及未指定供应商的网页子进程沿用同一默认解析；未重启任何运行中会话，未调用云端或真机。路由测试覆盖conversation/tour/空options默认及显式stepfun。conversation145、tour60、runtime28测试通过，diff check通过。后续启动main.py --service conversation --gesture-backend unitree即可使用豆包，仍需Python3.8。此前tokens_lifetime额度问题未在本轮复测，不能声称已恢复。

---

# 2026-12-05 豆包45000292：累计Token额度触顶

用户会话foxy-nt_6lxlt在TLS成功后session.create失败。原_decode只保留code，丢失message。现保留服务端message/msg（单行、最长1500字符），用当前headers及secret脱敏，不记录原始事件。新增2项原因保留/凭证脱敏/无message兼容测试，conversation全145项通过。

使用Python3.8仅构造DoubaoSession.__new__、settings、_connected_dialog做一次独立云端建会话检查，没有构造音频/动作运行时，没有麦克风/扬声器/真机调用。实测TLS成功，服务端明确返回：SeedDuplex 服务错误 45000292: quota exceeded for types: tokens_lifetime。当前凭证对应服务累计Token额度触顶，非本轮终端wake修改造成；未确认是免费试用额度还是其他套餐上限，须控制台核查对应豆包实时语音服务额度/开通状态。未购买、充值、切换凭证或改云配置，业务仍受额度阻塞，不能称已恢复。

---

# 2026-12-05 豆包普通对话关闭语音打断，终端wake打断

用户要求普通实时对话也暂禁用“小创小创”打断，并避免与回车停止冲突。已改DoubaoSession默认voice_interrupt_enabled=False（构造参数True可恢复），普通对话启动后直接listen，不需先喊关键词；tour仍保持wake等待其导览控制，不改变tour回车语义。普通CLI：启动Enter激活；wake+Enter打断；空Enter或stop+Enter停止整个会话。StepFun无终端wake能力，显式提示，未切换默认语音供应商；当前豆包仍用--voice-provider doubao。

launcher通过resources RPC op=conversation_interrupt，VoiceWorker校验session/generation、active、conversation和doubao，再调用线程安全request_wake。原tour专用request_wake已通用化，读线程仍只排队；传输线程负责response.cancel、音频/动作取消及重新listen，source=terminal_command。待模型回复时也可取消；纯收听时wake不重复开轮。普通话音频关键词检测完全跳过，假检测True测试覆盖；普通无固定关键词问候，初始恢复中性姿态。保留所有KWS文件与opt-in接口。

验证：18目标测试、conversation全143、tour全58、runtime28、11段回车导览Mock流通过，无真机/麦克风/API调用。新增test/unit/conversation/test_terminal_interrupt.py，原有关键词正例测试显式启用该能力。使用说明docs/conversation-controls.md；启动提示已区分普通wake与tour回车。本轮不重启用户正在运行的会话，需退出后用原豆包命令重启生效。

---

# 2026-12-05 conversation语速只读诊断

用户反馈实时讲话很慢。最近正式conversation是foxy-8i9cd512（StepFun），当前进程另有tour/doubao运行，本轮没有干预。result.json实际model=stepaudio-3-realtime-preview/voice=jingdiannvsheng，服务端回执无speed；客户端代码虽发speed=1.0，不能称实时已确认生效，已向用户纠正上条过强结论。官方https://platform.stepfun.com/docs/zh/api-reference/realtime/chat的session.update参数没有列speed，instructions可指导音频说话风格但不保证。采样率代码24k→16k，官方cookbook同样24k起点。

两轮回复：35字符/23汉字/5.84秒；336字符/258汉字/63.54秒。云端PCM、提交扬声器PCM与软件估计播放时长分别完全一致（第二轮估计63.541秒），全部提交scheduling_gap_ms=0、RPC最大约25ms；没有发现软件等待动作或供音断续的证据，但软件估计不是独立物理扬声器测量。长回复包含Markdown多段罗列，远超Prompt通常1～3句，可解释体感拖沓的一部分；不能凭不同文本判定音色本身变慢。当前导览中文/秒约4.09～4.41，实时两轮约3.94/4.06（数字英文未展开），差异不等于受控语速对照。

报告 http://100.101.36.77:8778/conversation-speech-pace-20261205/ ，含实际两轮回复音频、提交时间线及evidence.json。四资源GET200/TS地址复核。生成器test/tools/gesture/report_speech_pace.py，只读日志，未改Prompt、语音配置或运行中的会话，未调用语音API/真机。下一步应先短句口语化控制回复长度，并同文验证实时语音指令，而非盲改speed数值。

---

# 2026-12-05 导览暂时仅回车打断

按用户要求，DoubaoTourSession默认voice_interrupt_enabled=False；传入同名布尔构造参数True可恢复，KWS模型/参数、_wake_tour及wake_word接口保留。DoubaoSession普通会话仍默认True。_turns在关闭时完全跳过wake.detect，回车仍独立走request_wake；收听提问和回答后的续讲保留。启动提示及正式文档已更新。测试覆盖强制检测器返回True也不打断（wake/reply两态），随后回车正常进入问题；11项相关测试、tour全套58项通过，diff check通过。需重启run.sh生效，无自动真机调用。

---

# 2026-12-05 积压清理超时模式回归已修复

最新真机会话foxy-8ddyxp2t：最后microphone elapsed32.013，160.227错误timed out；此前播放提交继续正常，参考锁max0.029ms。发现本轮新增_discard_stale_microphone错误假设MSG_DONTWAIT绕开Python timeout socket等待；真实回环UDP timeout=.2复现空队列等待.2秒后TimeoutError。持续来包时清理会不断吃新包直到超时/上限，期间不给AEC及ASR交付输入。现改为单读者socket暂时setblocking(False)，finally恢复原timeout。新增真实timeout UDP排队/空队列及异常恢复测试，相关14项通过，diff check通过。未真机复测；下一次启动原run.sh加载修复。旧测试仅Mock BlockingIOError未覆盖真实timeout socket语义，是此次遗漏。

---

# 2026-12-05 正式实时对话测试页已就绪

用户要测试正式实时对话规划，新增 http://100.101.36.77:8780/conversation 。明确开始按钮启动正式main.py --service conversation --gesture-backend unitree，Python3.8；不强行改voice-provider，正式默认StepFun+当前动作模型。沿用launcher默认original-end策略，真实麦克风/流式时间戳，非录音或离线预对齐。子进程stdin=PIPE，仅在用户点击开始后预送Enter授权，等待正式系统ready后自然消费；停止SIGINT沿正式finally清理。单实例锁与其他测试共用。页面显示会话初始化/active及session/gesture.jsonl的动作/回执时间线，相对首动作，明确截断成功回执不代表完整核心执行。

核对时发现原截止执行分支仍phases(asset)默认0.5，与已约定实时0.7不一致；已向用户说明并修复为phases(asset,realtime=True)，保持截断策略不变，增加700ms断言。25原截止/宽限相关测试、16编辑/测试入口单测、17规划执行器测试通过，均mock不连硬件；JS语法、正式页面/状态API/配置HTTP200通过。语音/动作密钥只检查已配置，未打印值。本轮没有自动开启麦克风、启动真机或调用模型API。

原8780进程157196处于completed，重启前保存API结果到~/.local/share/guidebot/tours/action-editor/last-before-conversation-restart.json，然后仅停止该空闲服务并启动新服务。当前GET /api/execution为idle，conversation_active字段已存在。用户刷新并点击开始后现场说话，结束按钮释放。录音实时页/realtime及离线编辑器保留。

---

# 2026-12-05 本机播放被AEC锁阻塞：修复及未验证范围

用户真机开场反馈语音卡顿而动作继续。证据会话 ~/.local/state/guidebot/ros2/foxy-8is55vsi/session：SDK RPC在elapsed=21.550返回，chunk事件到27.490才完成；AEC max_hop_ms=1928.061。LocalVQEEcho.process原先持参考锁执行全部native推理，播放线程同步add_reference等同一把锁。现场没有逐函数耗时，不能把全部5.94秒严格归为锁等待。

现已拆分process_lock（native/捕获状态/reset/close）与短参考锁，参考快照完成后释放再推理。故意阻塞推理的隔离测试验证add_reference/stop_reference及StreamingSpeaker连续SDK提交不受阻塞。微音UDP消费间隔>500ms时有界清空排队包只留最新包，计数并通过捕获线程reset_timeline调用localvqe_reset，清理局部待发PCM和重采样状态；最多1024包仍不清空则明确失败。500ms为保守初值，尚未现场校准。未更改麦克风上传队列的原2秒溢出失败策略。

新增chunk rpc_ms/reference_callback_ms/post_rpc_ms/scheduling_gap_ms，音频索引echo_reference_ms，诊断写锁/写入最大耗时统计，AEC慢帧/参考锁等待/重置次数。未改动作时钟、导览录音、锚点或正式bundle。

验证：GuideBot-timestamps-gpu Python3.8，conversation 136项、麦克风积压/SDK5项通过，git diff --check通过。现场2秒麦克风录音离线native AEC：125帧，总0.833秒，max_hop=9.24ms，native reset成功；空闲离线结果不代表现场负载下慢帧已解决。没有启动机器人、收音或云端API。原run.sh重启后生效，须真机复测播放卡顿及唤醒；音频异常时动作时钟继续推进的保护另行处理。

---

# 2026-12-05 现有录音实时规划测试入口已就绪

用户明确选择“现有录音边播放边实时规划”。原assets/audio/audio1/2 MP3及全home同名文件均不存在，因此使用已存在正式录音：开场14.52秒、沙盘前定位+区位25.05秒；已告知用户。入口 http://100.101.36.77:8780/realtime ，两个红色按钮点击后直接真机测试，复用现有audio_buttons和play_recorded_stream工具；新增realtime.py包装明确web-start授权，--refresh强制每轮新DeepSeek动作，独立live-runs缓存，不走prepare-only/旧正式动作。字级时间戳播放前由GPU计算，模型选动作在播放时进行，实时过渡0.7秒。开场与短段从校验SHA的源WAV导出到本机用户数据目录，不改Git音频。audio_buttons.load_track新增WAV后备，已有MP3优先逻辑保留。

网页保留输入录音播放器，运行日志、实际gesture.command/跳过/规划/执行回执时间线，复用/api/execution、/api/stop及演示单实例锁。结构化事件只读取本轮ros2/session日志并筛选字段，不暴露密钥。DeepSeek配置仅检查存在，值未打印。14编辑器/实时入口+13录音工具测试通过（mock启动，不连接机器人）；两个dry-run通过，不调用GPU/API/硬件。Tailscale页面、tracks API、2个WAV、execution API均GET200，WAV头验证，JS语法通过。尚未为本轮自动启动真机/调用模型；用户需点击红色按钮。

重启8780时原工具session已退出而已有新进程占端口；确认现存服务已加载新/realtime路由和timeline字段，复用它，未杀其他进程。主程序当前无活动motion server。详细使用见test/tools/tour/editor/README.md。首次模型/GPU准备可能20秒，异常看网页日志。

---

# 2026-12-05 实时固定0.7秒，离线自适应0.5～1秒已发布

用户要求实时先固定0.7，其余按前后姿态自适应，已完成。配置GuideBot/robot/config/motion_timing.json：realtime=.7，offline范围.5～1，初始速度基准1rad/s。adaptive_transition按前一末帧到下一第0帧的最大关节差/速度基准限幅并取整毫秒；不使用LLM选择过渡值，不自动压短建议过渡赶关键词。速度基准尚未真机校准，不代表机器人速度上限。实时scheduler及回中性固定.7；offline plans持久化transition_s，Catalog/compile/strict prepared/resume/cache/ROS delta/native逐层保留。执行器接受.5～1而非硬编码.5；实时泛型路径仍固定.7。浮点边界容差修复，重复tick预约稳定。

编辑器8780显示自动建议/实际采用值，提供手动.5～1秒覆盖，替换/删除/新增会重算相邻连接；非法覆盖及冲突禁止演示。演示首个上下文动作从中性准备姿态重新计算warmup入口。验收8781进入和回中性也按姿态估算，准备中性仍单独.5秒，CLI/native协议可携带500～1000ms进入和返回；UI展示建议进入/返回时间。核心下限、原词锚点和验收状态均保持。续讲第一处姿态未知时用1秒保守重接，准备窗口不足则跳过，不假定已完成被打断动作的末帧；不修改缓存原对象。

正式bundle=3985f917fcfb18f5f172f8294d12d6bf483facadabbd97ce9fecc82d621f896f，旧67dff...已备份到~/.local/share/guidebot/tours/backups/adaptive-transition-20261205。100动作全保留，94个入口大于.5，范围覆盖.5～1；所有词/核心锚点、动作选择及11段音频SHA保持，3点位native序列通过。四份Prompt和动作库三个描述/注册入口已同步实时/离线区分；旧实时缓存签名升级以免继续使用.5。手工旧promote/report入口转向当前工具，历史网页加当前入口说明。

最终验收时8778旧报告服务已退出，已恢复为绑定Tailscale的ThreadingHTTPServer（python -m http.server），随后报告及100音频全部HTTP200复验通过。链接 http://100.101.36.77:8778/adaptive-transition-20261205/ ，保留播放器、时间线及100个独立录音摘录；8780编辑演示、8781验收服务已idle重启。网页、100音频及证据HTTP200，JS语法通过，无浏览器点击自动验收。32个自适应验收native请求、22段演示包native+load_plan、11段回车打断/续讲Mock检查通过。单测：gesture153、tour57、runtime28、motion executor15、验收12、editor10（275次）均通过。无模型API/TTS/ASR/真机调用。本轮所有metadata逐字节比备份相同。已运行的正式/实时会话需重启，网页需刷新。

---

# 2026-12-05 全局正式0.5秒动作规划已发布

本轮用户明确授权把所有动作规划（含实时）从1秒改为0.5秒，并同步动作库描述与模型Prompt，已完成正式升级，覆盖之前“仅候选、正式未改”的结论。core_timing.py现在是全局默认规则，enabled兼容函数始终True，无环境开关或资产标志分流；timing.py、Catalog.execution_timing、confirmed_timing、scheduler、executor共用500ms入口及批准核心下限，库级最低保持0，独立帧锚点默认启用。普通实时、严格导览、宽限顺延、回中性、缓存回放均已同步；回中性额外100ms提交提前与100ms截止余量不算动作过渡。重复tick的短轨迹预约漂移已修复，实时缓存保留独立frame_durations_s而非只存首末帧。

四份GuideBot/actions/prompts Prompt去掉1秒和统一比例约束，实际模型32动作输入均transition_s=0.5/minimum_hold_s=0。minimal_document同步输出每动作execution_timing及帧数；actions/prosody/prompt_descriptions三个注册文件新增共享timing_contract，物理姿态描述、所有metadata及验收回执均逐文件验证与本轮备份相同，未批量清空或伪造验收。默认native路径改为方案A源码构建build-live-a-core-v2，默认ROS安装改为foxy-core-v2/install，Goal数组字段验证通过。生产启动环境应使用GuideBot-timestamps-gpu Python3.8（GuideBot实际是3.10，部分ROS测试在它下面不适用）。

正式发布bundle=67dffbfdd7e8a0b44568b62cb0e714f6f1607cb164ba9ca7d381bfdebe1029c3，原bundle=0f7fead111dbf835310fd4a3d8fb821317763369581ce48c009e842c80de2f55。新包100动作/11段、3点位完整native序列检查通过；全部音频SHA、原文、原prepared段落/词锚点/动作选择逐项一致，不调用TTS/ASR/模型API。只加全局策略版本及刷新当前已验收库快照。release.json已更新，正式load_bundle/load_gestures及11段回车打断续讲Mock流通过。旧会话需要重启加载新Prompt和新包，网页服务已在idle状态重启。

交付：http://100.101.36.77:8778/global-transition-500ms-20261205/ ，含100行前后窗口、100个独立原录音摘录、播放器/时间线、evidence.json/verification.json及11段续讲验证数据。报告及100音频、8780编辑器、8781验收页均HTTP200，TS地址复查，JS语法通过，无浏览器自动点击验收。新规则下所有22段演示包native+runner通过；没有自动启动真机。实际模型API未调用。

回归在Python3.8：gesture 148、tour 57、runtime 28、motion executor/runtime 15、验收UI 12、editor 8，合计268次测试通过；native sequence_library及默认ROS消息检查通过。本轮backup（正式包、配置、Prompt、库）位于~/.local/share/guidebot/tours/backups/global-transition-500ms-20261205。promote_global_timing.py负责离线验证后发布，report_global_transition.py生成网页。用户之前修改的18份metadata未触碰，git diff里仍显示它们，不要误认为本轮改动。

---

# 2026-12-05 新规则统一500ms过渡

用户继续要求0.7改0.5：core_timing常量500ms，验收native中性准备/进入/返回500ms；规划与执行器通过共享常量同步。editor候选execution_policy/core-v2包名500ms，旧700ms包拒绝并要求重准备。网页说明已改。正式旧策略/包不替换，核心/锚点不改，无自动真机调用。57相关测试+8编辑器测试通过，22新包原生/runner检查，JS语法检查通过。验收演示=1秒+核心，含准备轨迹=1.5秒+核心。

---

# 2026-12-05 新规则统一700ms过渡

用户要求把1秒统一改为0.7秒。core_v2验收中性准备、进入、返回均700ms；规划编译、scheduler事件、executor及新验收metadata confirmed_timing同步使用700ms。旧legacy正式策略仍1秒未替换正式包；当前8780编辑与演示明确启用core_v2。核心下限、锚点不改。新演示包execution_policy=core_v2_700ms，路径core-v2-700ms-r*，旧1秒候选包会拒绝，需重准备。核心常量在GuideBot/actions/core_timing.py。动态检查避免与旧元数据入口比例冲突。特殊往返native三步总轨迹=2.1秒+核心（含准备0.7），验收演示=1.4秒+核心。57相关单测+8编辑器测试通过，32往返原生总时长逐一校验，22新演示包native+runner验证通过。报告重生成100动作起始时间改变（到位关键词不变）。无本轮真机调用。8780/8781两服务已在idle状态重启，Tailscale地址及HTTP200、草稿校验通过。

---

# 2026-12-05 验收中性往返（覆盖0.5秒观察保持方案）

用户要求验收为中性→1秒进入目标→最短核心→1秒回中性。已改8781 simple_preview使用专用native“中性往返试播”及motion_ctl --neutral-roundtrip --duration-ms；原生显式三步：准备中性1秒（不计验收演示）、目标入口1秒+等分核心、回中性1秒，无末帧保持。成功后跳过原先返回启动姿态/倒放，直接ramp_down释放；取消/失败保留原清理。核心=0的单帧为入1秒回1秒。profile协议适配hold=0，真实回中性是单独姿态step，不把保持假充返回。UI注明准备与接管释放另计，planned_seconds轨迹包含准备=3+核心，演示=2+核心。32动作原生离线检查通过（逐一核对总时长），单帧全流程离线演练完成并released；20相关单测通过，无本轮真机调用。未改已有库元数据或正式导览。

---

# 2026-12-05 核心时长验收及独立帧锚点候选

用户要求：验收只设最短核心时长；帧间等分；固定入口1秒；试播末帧观察0.5秒，不设库级最低保持；规划各帧可独立选关键词。已实现：GuideBot/actions/core_timing.py新规则；legacy默认保留，env GUIDEBOT_MOTION_TIMING_POLICY=core_v2或metadata timing_policy=core_v2启用。验收UI移除总时长/比例，仅minimum_core_ms；内部timing_profile为兼容原生协议的试播适配，不再作为新规划的帧比例与保持约束。确认后记录新策略和核心下限；库元数据没有被批量改写，旧核心下限等效读取。新增多锚点独立插值，scheduler/executor/native及ROS逐层传递frame_durations_s/core_weights。独立原生构建 ~/.local/share/guidebot/deps/motion/build-live-a-core-v2，独立ROS安装 ~/.local/share/guidebot/ros2/foxy-core-v2/install。编辑器及rehearse入口启用候选；旧包要求重准备。正式release、3点motion_plans、所有metadata比备份验证未变，无TTS/ASR/真机调用。

入口：验收 http://100.101.36.77:8781/ ，导览编辑 http://100.101.36.77:8780/ ，对照 http://100.101.36.77:8778/core-timing-v2/ 。Tailscale IPv4与页面HTTP200检查。32动作新验收请求原生离线检查通过；22候选演示包native+load_plan通过；55相关单测、8编辑器测试、原生sequence_library测试通过。候选ROS两包构建及新Goal数组roundtrip通过。非均匀区间[2,5]从compile到executor与原生解析分别测试，现有100动作新旧开始/核心/保持/结束及帧间时长均一致。无浏览器自动点击或真机验收。首次误调用共享build发现其源指向GuideBot-UniTree后中止，motion_library_server未重链；改用独立方案A构建。

详细使用与规则见test/tools/tour/editor/README.md；报告生成器test/tools/tour/narration/report_core_timing.py。正式导览未发布候选。已新验收的动作会改变metadata版本，现有导览缓存需重新校验/生成，不能直接沿用旧验收签名。

---

# 当前状态与提交验证（2026-12-05）

正式配置：`GuideBot/task/guide/config/`；入口：`bash test/tools/tour/run.sh`。
当前采用豆包音色、100动作、用户确认的46句独立续讲切点。资源恢复与启动说明见
`test/docs/tour-versions.md`；动作编辑器操作和真机停止方式见 `test/tools/tour/editor/README.md`。

本次提交前重新验证：Python3.8（GuideBot-timestamps-gpu）全量461项单元测试通过；
编辑器8项无硬件测试、ROS管理生命周期5项隔离测试通过；正式11片段终端打断/续讲离线流程、46句及重复打断检查通过。
`git diff --check`通过，改动文件的常见凭据模式扫描仅命中测试假密钥。
本轮未启动真机、未做浏览器点击验收，也未重新验证历史网页链接。
下方按时间记录历史过程，涉及候选或旧入口时，以本段及当前正式文档为准。

---

# 2026-12-05 新增动作及锚点

8780编辑器新增“＋新增动作及到位锚点”表单，搜索动作库、选择姿态和原文到位词；新增ID point_N_new_加32位随机hex。原动作仍要求保留身份，新增动作纳入compile/native/rehearsal流程；不修改原文时间戳。现有动作允许添加多个递增姿态/关键词锚点，单姿态或本段末尾时提示无后续锚点。时间线按首锚点排序，未保存不再显示旧校验通过。8测试通过（包括新增动作进入原生演示包、冲突、重复身份、空/重复锚点、原执行流程），JS语法与Tailscale页面/状态200通过。未为验证启动真机；更新服务前确认原演示状态stopped。

---

# 2026-12-05 网页直接真机演示

用户明确要求点击即执行，已以此覆盖本编辑器原终端Enter要求。8780网页增加红色真机启动、停止及日志轮询；显式/api/start重新prepare并校验，独立子进程通过editor/rehearse.py --robot --web-start调用原演示器；普通CLI仍保留Enter。执行中禁止保存/重准备，重复启动拒绝，停止SIGINT走既有finally释放。3个硬件隔离mock测试覆盖重复/停止/完成/失败/预检拒绝；HTTP页面和状态200、过期启动409验证。未触发实际真机。服务已重启。

---

# 2026-12-05 导览动作网页编辑器

用户授权按22段制作动作编辑网页，后续交付必须使用Tailscale。入口 http://100.101.36.77:8780/ ，服务代码 test/tools/tour/editor/server.py，启动使用GuideBot环境；绑定Tailscale地址。已启动，日志在当前工具session。支持43+51动作、逐姿态到位词、库动作替换、删除恢复、本地撤销、带revision并发保护的草稿保存、前后动作窗口校验、相邻分段完整动作演示包和终端命令。保存目录 ~/.local/share/guidebot/tours/action-editor，正式配置未改。22包均过compile_intent/native_validate/既有rehearse.load_plan，删除与非法锚点/动作/陈旧源保护验证通过；HTTP页面、状态接口、单段WAV、演示WAV及准备接口成功；JS语法通过。未做浏览器自动点击验收或真机运行。真机由页面生成命令经editor/rehearse.py校验版本后调用既有rehearse，显式--robot并Enter。网页不启动硬件；人工确认不等于自动执行记录。当前不提供正式发布按钮，已确认草稿需按既有发布流程应用；动作预览链接到8778已有动作库页面。网页没有实时真机执行状态回传。

---

# 2026-12-05 用户确认完整逐句续讲版并正式启用

用户：“这一版没问题了，采用这一版”。已将确认候选sentence-resume-complete-20261205的3个motion_plans导入GuideBot/task/guide/config，全部prepared对象（含46句v2切点）及PCM与用户确认版严格相等；只把plan顶层notes改为正式说明。正式bundle 0f7fead111dbf835310fd4a3d8fb821317763369581ce48c009e842c80de2f55，release.json已更新resume.version=2。原启动 bash test/tools/tour/run.sh 现在默认使用此版；无需--tour-config。语速0、音色和100动作保持。运行时唤醒词仍0.02/gain1.5，终端回车打断有效，离线ASR没有接入唤醒判断。

注册时仅本地裁切/封装既有音频缓存，未调用TTS或启动任何设备。正式57项tour测试通过、11片段完整回车打断/续讲Mock通过、46句逐句和再次打断/PCM/动作/日志检查通过，wrapper --check确认正式ID。此前候选的3点native轨迹检查可复用：正式prepared及原音频完全相同。未真机执行。前版配置保存在Git外migrations/promote-resume-complete-20261205/previous-config；迁移结果result.json。

正式页 http://100.101.36.77:8778/tour-official-20261204/ ，确认试听页 http://100.101.36.77:8778/sentence-resume-complete-20261205/ 已标记正式启用。README、tour-versions.md、tour-service.md更新。历史候选记录以下保留，仅作为历史，不再代表默认运行配置。

---

# 2026-12-05 完整逐句续讲候选，取消缺句跨句回退（正式未替换）

用户要求按诊断方案试做。独立候选 ~/.local/share/guidebot/tours/candidates/sentence-resume-complete-20261205/config，bundle c9e2e77b658abf6b87dbde8056dd3fb5c1d45884fe5d9777cebbe117fa0a1199。46句/46起点，7处原漏检全部补齐；原音频逐样本及100动作/原锚点不变，正式包仍20bedee...，生产文件哈希再验未变。七处企业段整段cut秒：6.535、105.0725、114.5425、130.1525、146.075、172.825、180.09。

新增verify_resume_speech.py：下载官方Sherpa-ONNX Paraformer中文small int8（依赖目录，未改Python环境），35处段内候选分别识别6秒后缀，确认开头六个归一化字符；另8句界为已有独立播放片段起点。先前28个声学点一并交叉检查。明确同音字钛芯=泰新、量引=亮影、华音=华阴、同址=同指、两=二及两位数写法归一化，规则/每次尝试/模型SHA在speech-review.json。该模型无字时间戳，不能声称音素强制对齐或人工听验；未把ASR接入运行时打断。

map_version=2增加sentence_id、源PCM SHA、整数采样位置及选择原因；校验强制每句全覆盖，缺点拒绝，禁止悄悄选择前句。老候选/正式无v2仍兼容原行为。Doubao捕获v2断点记录句ID、采样、源hash、播放进度估算方式及再次打断防后退原因；原估算仍不是硬件DAC反馈。重复打断保护沿用同句cue，不倒退。

57项tour测试通过；11片段回车打断/问答续讲Mock流程通过；新增check_resume_sentences.py全46句实际capture/二次打断/PCM后缀/动作范围和日志检查通过；3点native轨迹校验通过。网页129短片逐样本相等、Tailscale页面与134资源GET200，JS语法与diff --check通过；无真实浏览器点击或机器人验收。

网页 http://100.101.36.77:8778/sentence-resume-complete-20261205/ 。保留播放器、上下文波形/动作时间线、43边界列表、原7漏检黄色筛选、ASR文字/证据、46句日志、独立启动命令。正式未替换，不自动启设备。启动可用 bash test/tools/tour/run.sh --tour-config /home/kwx/.local/share/guidebot/tours/candidates/sentence-resume-complete-20261205/config，末尾CLI配置覆盖wrapper默认，不带该参数仍正式版。

---

# 2026-12-05 修复续讲对照网页长WAV跳转失败

用户反馈对照大多从“各位领导”开头。原页面依赖长WAV currentTime跳转，当前简易HTTP服务器不可靠。已改renderer生成43边界×原/候选4秒独立PCM片段＋43上下文片段，共129个clips。前后对照播放器直接从短文件0秒播放，不再依赖长WAV定位；波形播放指针补回各clip的整段origin。7处fallback仍会有意从前一安全句首开始，页面保留明确标记，不与播放器跳转失败混淆。86个对照短片逐样本核对完全匹配原录音相应位置，43上下文片段有效；重点clip及页面HTTP200、JS语法通过。未做真实浏览器点击自动化。正式导览未改。

链接 http://192.168.1.153:8778/sentence-resume-cuts-20261204/?v=20261205-clips 可避开旧页面缓存。renderer还修复了/tmp测试证据过期时报错：已有网页证据保留，临时文件存在才更新。未改候选切点或音频来源，仅生成网页试听摘录。

---

# 2026-12-04 按实际句间停顿选续讲切点：独立候选（正式未变）

用户先同意“检查不足250ms停顿则补足”的独立候选，随后明确转向按实际停顿调整切点、避免重新生成。本轮最终实现只改切点：无TTS/ASR调用、不改音频、不补静音、100动作与文字锚点时间完全不变。候选根 ~/.local/share/guidebot/tours/candidates/sentence-resume-cuts-20261204，config子目录可独立load；bundle 178bd0ffa3ee3ebf0347469c53c20898293b7d4adca81a12c704b1e41e09d33f。正式仍20bedee368d5effaeede93ec78237df52684a9f5f2b102a0cd1fe989a32db669，JSON及原包全部文件哈希验证未变，当前默认仍原preroll算法。

三段46个分句/43句间边界，保持现有11播放片段；生成39个缓存起点（11片段起点＋28个句间声学候选）。7处企业段没有找到可靠停顿，暂不记录该句新点、自然回退到此前已记录句首，会多复述：香洲创港中心锚定...、服务范围覆盖...、园区会议区...、我们秉持...、围绕三个常态化...、2025年以来...、行政服务上...。低能量区仅自动候选，不等于人工/独立ASR确认；扩展搜索位置需重点听首字。

示例原20.605秒（“比如钛芯动力”）→候选21.1025秒、原26.240秒（“经纬天地”）→26.7525秒，位于观测低能量区中心。波形按5ms帧、RMS<=120 PCM16且peak<=700、连续>=40ms找候选；先找相邻字估计附近，再有限扩展，优先附近停顿而非更远长空隙。小数点数字（8.7等）不当句界。检测不到就回退，不在字中间硬切，不承诺自动检测的所有点已听验。

新增GuideBot/task/guide/resume_points.py分句/metadata验证/缓存点选取；resume.sentence_start仅当显式传resume_points时走新分支，无metadata时原代码行为不变。DoubaoTourSession读取选中prepared的可选缓存点，连续两次打断若落在新点前的静音中，不得退回更早句首（该保护仅作用于候选）。remaining_gestures输出只供执行，剥离原始音频的resume_points，缓存原对象不变。validate_segment验证可选点在静音范围内、opening与文字偏移一致、时间和段内范围。正式prepared均无该字段，正式已知20.605原切点行为再次核对未变。

离线工具test/tools/tour/narration/prepare_resume_cuts.py以正式包为输入，保存正式哈希快照；仅加候选metadata，注册单独包，验证11段PCM和WAV SHA与正式相等，所有原prepared除新增resume_points外深度相等，3点native --check-sequence通过；39起点及重定位后动作范围均验证。test/tools/tour/check_versions_flow.py新增--config选项，对候选11片段实际音频/动作配Mock I/O回车打断/句首恢复PCM/剩余动作检查通过。54项tour回归通过（含尾音复现、短停顿无需250ms、小数点、保守回退、metadata校验、重复打断不后退等）。未启动云端/收音/播放/机器人。

网页 http://192.168.1.153:8778/sentence-resume-cuts-20261204/ ，Tailscale100.101.36.77同路径。具备原/候选4秒试听、完整音频播放器、上下文波形/低能量区/动作窗口/切点标记、43边界列表与7待核听筛选、自由试切和下载本页待复核建议JSON（不写候选/正式文件）。默认重点“比如钛芯动力”，提供“经纬天地”快捷按钮。renderer为test/tools/tour/narration/render_resume_cuts.py。两地址8报告资源GET200及3原音轨HEAD200，JS语法和diff --check通过；无浏览器自动化点击验收。test/docs/tour-versions.md及正式页标明候选未替换。

本轮看到用户/其他工作产生的test/archive大批删除、UPSTREAM修改及artifacts/tour-backups文件；未碰这些无关改动。未提交推送。

---

# 2026-12-04 终端空回车代替唤醒词打断（已接入，未启动真机）

用户要求提供终端回车作为唤醒词打断替代入口。已将激活后的导览空行（含仅空格）映射为wake命令，也支持显式wake；经原resources RPC→session.control→tour线程_handle_control→DoubaoSession.request_wake线程安全Event→transport _turns→_wake_tour→_begin_question进入同一套keyword流程。不依赖麦克风有声或KWS命中。启动前choose_start_point空回车仍从0起播；普通conversation空回车仍停止；导览用stop回车退出。

同一个_wake_tour实现用于wake_word和terminal_enter。播报中回车保存播放器句首cue、取消语音和动作、重建豆包对话后显示“正在听”，之后原问答/衔接/句首续讲保持。回答中回车取消旧回复（含动作）后重新收听；已经listen时回车只提示已在听，不重复开轮或清掉问题。request_wake在未ready/停止/没有transport时拒绝，导览active前不能触发。唤醒词入口与0.02/gain1.5参数都未变；音频包ID仍20bedee368d5effaeede93ec78237df52684a9f5f2b102a0cd1fe989a32db669。

新增test/unit/tour/test_terminal_wake.py覆盖空行映射/起播回车不变、控制路由、无KWS无麦克风帧时手动唤醒、回答音频和动作取消、listen重复请求、不就绪拒绝及两来源共用入口。46项tour回归和7项豆包/普通问答入口测试通过。test/tools/tour/check_versions_flow.py增加--terminal-wake，用当前11片段真实音频动作、Mock设备/网络通过_handle_control→_turns模拟终端请求，实际controller保存句首、恢复PCM及剩余动作逐段验证通过；未开云端/录音/播放/机器人。JS语法及diff --check通过；没有浏览器自动点击验收。

操作：重启导览 bash test/tools/tour/run.sh，运行中在同一个启动终端空回车，等“正在听”后提问。日志source=terminal_enter，事件doubao.terminal_wake；物理唤醒仍是doubao.wake_detected/source=wake_word。主循环会打印“已请求回车唤醒；看到‘正在听’后请提问”。

网页 http://192.168.1.153:8778/terminal-wake-20261204/ ，Tailscale100.101.36.77同路径；含使用说明、离线JSON/测试日志、三个点位播放器和逐片段句首续讲位置跳转/动作时间线链接。两地址页面/3证据资源HTTP200及3音轨HEAD200；正式导览页已加入回车说明/链接。README、test/docs/tour-versions.md、tour-service.md同步。未提交推送。

---

# 2026-12-04 用户确认正式替换并删除原StepFun导览（当前默认）

用户明确ASR方案后续再选，当前将确认的豆包语音和动作替换原StepFun导览，原方案可删除。已把连续开场＋speed0沙盘/企业导入GuideBot/task/guide/config/speech.json和motion_plans三个正式文件，points原文与确认稿一致。清理候选状态notes后注册正式bundle 20bedee368d5effaeede93ec78237df52684a9f5f2b102a0cd1fe989a32db669（3点位/11片段/100动作，14.515917/193.777792/208.547秒）。新正式包逐点PCM及每个prepared动作/锚点对象与此前已确认候选完全相等，改变的仅注册元数据notes；GuideBot/task/guide/config/release.json记录当前状态。

main.py选择tour后默认voice-provider=doubao，conversation仍默认stepfun。StepFun普通问答/素材工具策略从旧共用tour/speech.json拆到GuideBot/conversation/stepfun/config/speech.json，GuideBot/speech.py读取该独立文件，避免新导览原生speed0导致基类/普通问答校验失败。未删除普通StepFun问答或TTS通用客户端。默认导览prepare.py现只注册已导入录音；--gestures验证100已对齐动作，不调TTS/LLM。导览preflight凭据检查使用豆包。

用户启动：cd /home/kwx/GuideBot-live-A && bash test/tools/tour/run.sh。使用GuideBot-timestamps-gpu Python3.8，选择点位Enter后启动。以前run_version.sh new兼容当前正式配置；original分支已退役，返回2并说明原方案已移除，不再读取/恢复备份。--tour-config仍可用于通用独立配置，但不再安装旧版本。prepare_versions.py已简化为当前默认包检查/注册，不创建版本备份。check_versions_flow.py验证当前11片段完整流程。

用户授权清理已执行：6个manifest标记Step模型的旧bundles、68个只被旧包引用的cache、4个旧Step录音源目录、3个明确Step元数据的旧演练目录、original-before-duplex-20261204留档和GuideBot/task/guide/config/variants/duplex-speed0重复配置。共83项约216.3MiB。清理前核对活动包不在删除列表、被保留包引用的cache不删；清理后Step导览bundle为0，剩2个SeedDuplex包（已确认候选＋正式）/22个均被引用的cache。清单与结果在 ~/.local/share/guidebot/tours/migrations/promote-duplex-20261204/。历史实验回放/审阅资料保留，不再是原方案运行入口。未触及其他工作区或动作库。

39项tour测试、30项普通问答/连接/入口/资源生命周期测试通过；新增默认tour bootstrap不读StepFun凭据测试。实际当前11片段Mock I/O全流程（打断/state tool/旧事件隔离/句首PCM和动作/到达/完成/切点/暂停停止）通过，正常prepare --dry-run=to_generate0、--gestures=100、普通问答配置检查通过，git diff --check及shell语法通过。只做默认配置prepare，不启动云端会话/收音/播放/机器人。唤醒仍KWS 0.02/gain1.5，已知误命中调查及ASR选择均未改。

当前网页 http://192.168.1.153:8778/tour-official-20261204/ ，Tailscale100.101.36.77同路径，含正式启动说明、播放器/时间线链接、release/清理/全流程与测试日志；两地址各13资源HTTP200、JS语法通过。旧tour-real-test页面跳转正式页；旧候选审阅页加正式启用提示，历史对照保留。README、test/docs/tour-versions.md已更新；test/docs/tour-service.md标明历史记录与当前正式配置。未提交推送。

---

# 2026-12-04 用户授权唤醒阈值降至0.02、增益1.5（已改，误触发未排除）

用户明确只将导览阈值0.04→0.02，gain保持1.5，并核对漏检/误触发。已仅修改GuideBot/task/guide/doubao.py的wake_options一行；导览类共享参数，新版及原方案导览下次启动均采用0.02/1.5，普通问答参数不变。音频/动作包及两版bundleID均校验未变，未启动真机。

离线逐20ms重放实际AEC+AGC输入37.92秒：新参数复现4候选命中12.96/28.16/33.12/36.80秒，原参数0；未人工标注真实唤醒次数，不能计算漏检率。新增阴性对照：不含唤醒词的现场播放参考37.8秒＋完整开场14.515917＋沙盘193.777792＋企业208.547，总454.640708秒（含重复内容，非独立样本）。直接送同KWS，gain均1.5，原0.04各2/1/3/3合9次误命中；当前0.02各2/1/3/4合10次。需要明确告诉用户：并未排除误触发，原阈值也有播报直输误命中；阴性样本未模拟扬声器→房间→麦克风→AEC链路，不能直接等同于现场误停次数。后续建议短测分纯播报和明确唤醒分别核对，不擅自改keywords_score/增益或阈值。

15项相关唤醒/导览打断回归测试通过，两个版本缓存和bundleID检查通过。仅按用户要求改一项运行参数，保留新旧方案音频动作。未执行真机。网页 http://192.168.1.153:8778/wake-threshold-002-20261204/ ，Tailscale100.101.36.77同路径：现场候选与纯播报误命中对照、5路播放器选择/波形时间线/候选前1秒跳转、JSON和测试日志。两地址5资源HTTP200，4项外链播放音频HEAD200，JS语法通过。复现脚本已复制网页verify-current.py/verify-baseline.py；录音不进Git。旧wake-check页已加“当前改为0.02”链接，历史0.04数据保留。

---

# 2026-12-04 唤醒打断漏检核查（只诊断，未改参数）

用户问新版为何唤醒打断不了、是否接入及参数。已确认DoubaoTourSession接入本地KWS→_begin_question→question_begin保存句首cue/停止播报动作→重连收听→QA→按句续讲；当前导览wake_options threshold=0.04、gain=1.5，WakeWord keywords_score=7.0、max_active_paths=24、num_threads=1，16k mono PCM16/20ms，关键词文件GuideBot/conversation/config/frontend/wake_words.txt为“小创小创”。普通交互默认threshold=0.02/gain=2.0。AEC LocalVQE＋AGC2后送KWS，无mic_gate；vad_energy=4999只属StepFun请求字段，不控制当前豆包KWS。唤醒后初始开口timeout10s。

最新真实会话foxy-31yg_0kq是new profile/start_point2，云端已连成功。37.92s麦克风音频，237包/202非零，wake_detected=0、uploaded_bytes=0，未进入question_begin/停止导览；这次不是识别后打断失效。之前foxy-vvadvien原方案存在6次wake→SDK stop真实记录，证明链路此前工作。此次alignment.error空message和gesture.error在末尾61.8秒另有出现，不把它直接当成此前唤醒零命中的原因。

同一音频用当前原KWS实现离线逐20ms重放：AGC输入 threshold0.04/gain1.5→0；只降threshold到0.02/gain1.5→4次（12.96/28.16/33.12/36.80秒）；只提高gain2.0保留0.04→2次（28.00/32.96）；普通交互0.02/2.0→4次；原始麦克风0.04/1.5→1次（12.96）。有力线索是当前导览参数对本次经前端处理的语音偏严格；命中未逐个核听为真人唤醒，不能宣称准确率/无误触发。建议先仅对照0.02/1.5，未修改真机阈值，也未启动设备或云端。

报告 http://192.168.1.153:8778/wake-check-20261204/ （Tailscale100.101.36.77同路径），含参数表、逐变量对照、实际录音播放器/波形时间线/命中前跳转，raw/AEC/AGC三路可比较。页面和4项数据/音频两地址HTTP200、JS语法通过。复现临时脚本/tmp/guidebot_wake_replay.py及_isolated.py，报告JSON在网页目录；录音不入Git。

---

# 2026-12-04 豆包握手超时定位及每阶段耗时（未重启真机）

用户真机会话foxy-levjvjnd从point_1起播失败：语音会话13.31699秒对齐ready（warmup=1.468795秒），21.337秒WebSocket handshake超时，随后Voice failed to become ready、动作制动/归位/释放；没有开始导览。没有重新生成导览或重新规划100动作。用户追问启动时间，已解释本地前端/对齐工作进程模型加载/CUDA预热与后续8秒网络等待相加，现有日志不能精确拆分此前全部13秒。

诊断确认包大小相关路径问题：默认TCP发往155.102.4.*有1460字节段反复重传、大数据未确认；默认TLS握手停滞。单独TLS1.2的小握手能通过但14KB会话配置仍超时，因此最终没有固定/降级到TLS1.2。仅对SeedDuplex socket在connect前设置TCP_MAXSEG=1200，默认TLS1.3协商、正常证书/主机名校验，即握手和完整会话恢复。未改系统MTU、DNS、路由或其他API连接。

GuideBot/conversation/doubao.py新增async _connection_socket（DNS/TCP受握手总deadline约束、失败地址关闭socket）、_connected_dialog（最多3次临时网络重试，12s含DNS/TCP/TLS/WS＋8s会话配置，1/2s退避，权限类4xx不重试），失败/取消关闭连接、不重播已开始问答。runtime voiceworker按会话类startup_timeout_s调整豆包ready预算75s，其他保持25s；成功不等待上限。已准备好的连接断线仍走原tour恢复逻辑。未改动作/音频或原新旧入口。

新增本地前端、timestamps加载/预热、gestures启动、网络握手、云端session、音频启动的startup阶段日志。只补计时，尚未改成本地/云端并行或常驻模型；不应宣称13秒本地初始化已消除。

真实云端无设备检查：通用配置3次均成功6.658/1.050/0.721秒；按用户同一duplex-speed0 profile和start_point=1工具/上下文配置再测2次，0.748/0.657秒成功，全部TLS1.3。脚本 test/diagnostics/audio/probe_doubao_connection.py（可--tour-config... --start-point1 --count2），从不启收音/播放/ROS/动作，只创建并关闭cloudsession。没有替用户重启真机。

30项连接/入口/资源生命周期测试、38项tour回归通过，版本缓存检查和diff --check通过。test/integration/runtime/test_ros_managed_lifecycle.py原fixture缺ipc目录而产生一次FileNotFoundError，已仅补fixture目录，与实际runtime目录一致后通过。新连接tests覆盖MSSsocket范围、证书校验、有限重试、权限不重试、setup关闭、取消和不重播active turn。

解释/证据网页 http://192.168.1.153:8778/startup-handshake-20261204/ ，Tailscale100.101.36.77同路径，两地址各6资源HTTP200。probeJSON与测试日志已复制网页目录。重试真机入口仍 bash test/tools/tour/run_version.sh new；用户选择起播点位并回车后启动。

---

# 2026-12-04 双版本导览真机测试入口已准备（未启动硬件）

用户确认连续开场候选，授权提供整套导览＋打断问答真机测试，同时保留原方案。已将连续开场14.515917秒与此前speed0沙盘193.777792秒、企业208.547秒导入独立profile GuideBot/task/guide/config/variants/duplex-speed0，共1/7/3片段、6/43/51动作。新bundle 656c458889c5ffc11c14b3fdd3781de29604246fce173dbf6c960b03316bc419；注册后的各点位PCM与已确认候选逐字节一致，源语音未重生成。

原默认GuideBot/task/guide/config/speech.json、points.json、motion_plans及动作资源全部未改（候选前保存的原文件哈希再次通过）；原bundle a1f6b5ecc8d61107b5f99c56a8a062ae0a590d95a972fab7686b9de6f2e39676未删。额外留档 ~/.local/share/guidebot/tours/versions/original-before-duplex-20261204/config，与原默认加载同一bundle。保持普通main.py入口原默认；新脚本默认new，便于整套测试与切回。

启动新版：cd /home/kwx/GuideBot-live-A && bash test/tools/tour/run_version.sh new。退出当前会话后切回：bash test/tools/tour/run_version.sh original。均固定GuideBot-timestamps-gpu Python3.8，选择点位并Enter启动，未自动启动真机；status/pause/resume/stop、0/1/2和arrived命令沿用现有入口。--check仅检查，不启硬件。

代码增加--tour-config路由至launcher和worker准备，注册识别seeduplex-1.2.6.1（speed原生-50..100且必须全部为导入的已对齐音频）。manual speech_settings校验改为所选profile，避免误用全局StepFun配置。新profile实时问答绑定bundle的voice/speed，_open_dialog显式传speed=0；原会话未设置speed时保持原请求。未改唤醒、问答或续讲状态机。

38项导览单元测试（含版本路由/独立音频配置与协议参数新测试）及7项豆包/入口测试通过。test/tools/tour/check_versions_flow.py对新版11段、原版15段的实际音频/动作数据使用Mock I/O逐段测试打断、状态tool、旧音频隔离、句首续讲PCM及动作、人工到达/完成、问答中切点和暂停/继续/停止，全部通过。两个profile完整startup prepare（仅准备不建会话）通过，缓存校验、shell/JS语法和git diff --check通过。未做本轮实际收音/云端问答/机器人执行。

网页 http://192.168.1.153:8778/tour-real-test-20261204/ （Tailscale 100.101.36.77同路径），含启动/切回命令、三段播放器、动作时间线链接、bundle与离线流程结果；两地址各9HTTP资源200验证通过。详细 test/docs/tour-versions.md。音频、凭据、原方案留档在Git外；重建导入工具 test/tools/tour/prepare_versions.py，不调TTS不播放。

---

# 2026-12-04 开场五句连续生成、跨句动作准备（候选待确认）

用户要求解决逐句开场停顿：五句连续生成、整体对齐动作，利用上句尾部提前准备，仅不足时补少量停顿。最新独立开场候选 ~/.local/share/guidebot/tours/candidates/opening-continuous-speed0-20261204，SeedDuplex 1.2.6.1 / zh_female_vv_uranus_bigtts / speed=0，一次提交完整五句原文生成00.wav（14.204917秒）。原6动作、frame、hold、文字锚点均保留，旧句内unit索引转换到全文unit；整体为1个候选播放片段，不改正式导览分段。

全段重新GPU对齐，只有B_Open_Hold→R_Draw_In_Hold准备窗口缺0.191秒；在第2/3句之间已有静音4.83–5.01秒内，选4.921291667秒近零样本处（10ms窗口RMS2.56 PCM16）增加0.211秒缓冲，满足含20ms余量的deadline_guard。其余句间不新增静音，末尾0.1秒收尾。最终14.515917秒，上一版逐句16.769秒；按字级边界估计4处句间隔由1.034/1.725/1.267/0.289秒变为0.540/0.391/0.540/0.340秒。完全保留生成语音样本，逆向移除记录的静音后与原始PCM逐字节一致，无音频变速或截断。

validate_segment、6动作全局无重叠/越界、native完整轨迹检查和累计时间<4ms检查均通过。formal-input-hashes.json覆盖配置和动作文件哈希均未改；正式导览和bundle未替换，未启硬件/播放。时间戳仍为给定文字的模型估计。point_1/point_2沿用此前duplex-speed0候选，后续切换时应组合本次连续开场与那两段，待用户确认。

审阅页 http://192.168.1.153:8778/opening-continuous-speed0-20261204/ ，Tailscale http://100.101.36.77:8778/opening-continuous-speed0-20261204/ 。含新/旧开场播放器、动作文字时间线、四处停顿对比、下载及离线检查；两地址7资源HTTP200、JS语法检查通过；无浏览器自动化点击验收。生成/对齐/最小静音修复/最终校验/网页脚本保存在候选根目录，复现主流程为generate→align→refit_continuous→finalize→render。

---

# 2026-12-04 用户改选豆包交互音色语速0（新候选，待确认）

最新选择覆盖上次-10：同款SeedDuplex zh_female_vv_uranus_bigtts / model 1.2.6.1，audio.output.speed=0。已重新合成全部15段并对齐三点位100动作，候选目录 ~/.local/share/guidebot/tours/candidates/duplex-speed0-20261204。保留原文本、所有action/frame/unit/hold；时长16.769 / 193.777792 / 208.547秒。0重叠/越界，3组native连续轨迹检查通过，native累计时间与计划结束差<4ms。

point_2第1片段L_Side_Present在“量”字原估计发声窗口内后移120ms，清除前动作deadline_guard冲突；同字同帧，调整未超出字结束时间，详见timeline.json的anchor_window_adjustments。没有为此插入语音中间静音或变速。首次该片段保存在point_2/first-attempt，最终用第二次生成。每段原始语音PCM完整验证，仅片段首尾补动作静音。时间戳仍为给定文本对齐的估计，需用户试听/实机确认。GPU frontend/encoder沿用上次限定离线进程方案。

用户明确要求确认后才替换，因此正式speech.json、motion_plans、bundle未发布/替换；formal-input-hashes.json覆盖的原配置和动作输入哈希全部未变。未启硬件或播放音频。

审阅网页 http://192.168.1.153:8778/duplex-tour-speed0-20261204/ ，Tailscale http://100.101.36.77:8778/duplex-tour-speed0-20261204/ 。播放器/动作文字时间线/原正式音频对照齐全；两地址各14资源HTTP200通过，网页JS通过node --check；无浏览器自动化，未做真实浏览器点击验收。-10旧候选仍保留作历史比较，后续采用0候选，待用户确认再正式切换。

---

# 2026-12-04 豆包交互音色导览候选（待用户确认，未发布）

用户选择当前导览打断问答同款音色 zh_female_vv_uranus_bigtts、语速 -10，明确先不要替换原正式导览。本次使用 SeedDuplex 原实时端点、模型 1.2.6.1、audio.output.speed=-10 和 speech_text_buffer.commit 生成15个原人工计划片段；未使用独立TTS2.0，未后期变速。独立候选根目录 ~/.local/share/guidebot/tours/candidates/duplex-minus10-20261204，保存原计划快照、原始PCM、合成参数/哈希、时间戳、候选计划和复现脚本。

保留三点位原文、6/43/51共100动作和全部关键帧unit/hold，不重新选择动作。候选时长17.936875/214.510708/228.250625秒，0时间冲突；只在片段前后补动作准备/收尾静音，逐段验证原始语音PCM完整且未在句中增删样本。validate_segment、全局时序范围、三点位native完整连续轨迹离线检查通过；native累计结束时间与候选动作时间差均<4ms。未启动硬件/扬声器。时间戳是基于给定文本的FunASR估计，不代表独立ASR已核对读音。

该NVIDIA Torch CPU fbank/encoder发现非有限值，候选脚本将frontend/encoder均放CUDA，限定离线候选进程，未修改业务后端或环境依赖。正式GuideBot/task/guide/config/speech.json、motion_plans及bundle未修改；原计划与候选输入快照逐字节一致。用户确认后才可发布。

网页 /home/kwx/guidebot-reports/duplex-tour-candidate-20261204/index.html，播放器、可点击文字/动作时间线、当前动作高亮、原版音频对照、下载及原生检查。局域网 http://192.168.1.153:8778/duplex-tour-candidate-20261204/ 与Tailscale http://100.101.36.77:8778/duplex-tour-candidate-20261204/ 的页面及14项资源HTTP200已验证。无可用浏览器自动化，本次未做真实浏览器点击验收。

---

# 2026-12-02 live-A 成果提交与 main 整合

用户授权将当前 live-A 成果提交到 kzthecreator/GuideBot-UniTree 并合入 main。起点为 cf5b227，与执行前 GitHub main 一致。排除 assets/motions/.recording.lock 与 .recording-session.lock；未启动硬件。暂存文件常见密钥格式扫描与大文件检查通过。

Python 3.8 GuideBot-timestamps-gpu 环境执行 `python -m unittest discover -s test -t .`：462 tests，6 failures、4 errors，未全绿。失败涉及旧动作数量/名称/时长预期、动作清单以及 motion timing feedback accepted 字段；完整本机日志 /tmp/guidebot-live-a-merge-tests.log。本次保存现有成果，不为通过测试而批量改写断言。导览音频和运行缓存仍在 Git 外，其他机器需另行准备。

---

# 2026-12-02 用户验收实时截断策略并转正式默认

用户刚刚实测通过，授权替换旧实时策略。runtime/app/launcher.py在conversation+gestures入口默认设置GUIDEBOT_GESTURE_EXPERIMENT=original-end，ROS与SDK子进程继承；原结束时刻截断/过期跳过、排除B_Lateral_Beat均沿用已测试实现。无需测试脚本；旧脚本兼容保留。正式tour预编排不改。29项相关测试通过，新增正式入口无硬件启动检查覆盖默认策略、ROS环境传递和动作排除。未启动机器人。

---

# 2026-12-02 独立原结束时间测试模式

用户要求暂测迟到截短/过期跳过、禁用B_Lateral_Beat，不完全替换。新增GUIDEBOT_GESTURE_EXPERIMENT=original-end，仅test/tools/gesture/realtime_original_end.sh启用；默认保留句内宽限。首次完整锚点冻结end_s，未过期则保留原速度截短，到原end_s由motion_node发stop，5ms轮询+IPC+原生制动存在物理延迟。模型表和调度双层排除B_Lateral_Beat，未改全局动作库。4实验测试/原宽限回归通过；旧执行器数量断言32!=29失败需另处理。未启动实机/音频。详细见test/tools/gesture/realtime_original_end.md。

---

# 2026-12-02 实时规划启动环境修复

GuideBot环境实际为Python3.10.22；GuideBot-timestamps-gpu为3.8.20且依赖预检通过。foxy-9jn30gr_自动停止根因为安装Anchor消息缺end/has_end，源码已增加。使用3.8运行test/tools/ros2/build.py重编译成功；当前预检全部通过，ROS模拟通信验收foxy-x8sg8jiw通过。launcher增加Python3.8入口检查，preflight增加所有msg字段与源码一致性检查。未启动机器人/音频。网页/realtime-startup-20261202/。

---

# 2026-12-02 用户确认第二段接入正式导览

已新增GuideBot/task/guide/config/motion_plans/point_1.json并发布bundle a1f6b5ecc8d61107b5f99c56a8a062ae0a590d95a972fab7686b9de6f2e39676。采用用户确认的43动作193.12秒版本，B_Lifecycle_Sweep版本6。因11个审阅边界跨动作准备，18单元合并为7正式片段，连续音频逐字节及43动作起止与独立演练完全一致，无新增静音；正式插话续讲按7片段恢复。publish_point1.py可重建人工计划，然后prepare.py发布。网页point1-review同步标明正式状态。points.json未改。未启动硬件。

---

# 2026-12-02 point_2 正式接入

用户确认接入51动作/206.16秒演练版。新增GuideBot/task/guide/config/motion_plans/point_2.json，按不跨动作窗口的边界分3段，音频无增删静音，正式bundle重发8b4794b1b9807005e753bacef49de974900c5e07b12eef5913e0026a21b97c50。默认CONFIG正式bundle及load_gestures通过；51动作、拼接PCM与演练音频逐字节一致；10项manual/registration单元测试通过。网页point2-review已更新。未启动机器人或播放。

---

# 2026-12-02 第二段横扫重录后重新编译

B_Lifecycle_Sweep由版本3改为已验收版本6，两个关键帧语义未变，核心下限现为0.5秒。point_1.review.json三个调用快照更新；compile_point1_rehearsal重编译通过，43动作/193.12秒，音频SHA保持；native完整轨迹、rehearse只读校验和网页时间冲突检查通过。演练目录仍为~/.local/share/guidebot/tours/rehearsals/point-1-review-v1，旧稿在其before-replan-*；网页point1-review已更新HTTP200。未接入正式point_1、未启动硬件。

---

# 2026-12-02 修复开场句内静音

用户实机听到断音，原因是rebuild_opening按字级锚点在句中插入准备静音。现改为整句前置静音，分别0、0.590042、1.401、0.91、0秒；五句原始PCM逐字节确认完整连续，仅句首尾补零，原五句六动作不变。正式bundle重发5407ee7904d1fd7995995e6ff43b12e20a0575d4d182ad38549cbea35050c460；独立演练opening-unified-female-v1同路径更新，17.401秒，rehearse.py离线与native校验通过；6项人工计划/缓存回归通过。网页opening-unified已刷新HTTP200。旧音频与稿保存在sources/opening-unified-female-v1/before-continuity-fix-*；未启动硬件。

---

# 2026-12-02 统一女声与导览审阅

全入口从GuideBot/task/guide/config/speech.json统一读取jingdiannvsheng、1.0；移除STEP_VOICE覆盖，显式冲突参数拒绝。实时session.update实测接受voice与speed，但server只回显voice、无speed；未发送麦克风/response.create、未启动硬件。开场重生为opening-unified-female-v1，17.321秒，五句六动作保留、字级时间戳重算、必要准备静音。point_0人工稿更新并重新发布bundle 09116128132b7d1071d44ee81dd925bd5b472196808640303f536c834f35324a。

原用户point_1请求继续完成：原文未变，18段、193.12秒同音色语音、时间戳和43次动作审阅提案；删减密集调用、单锚点全周期横扫后当前完整轨迹无冲突，尚未接入正式point_1。网页http://127.0.0.1:8778/opening-unified/、point1-review/，文件列表speech-changes.html。30项相关回归通过，最终bundle/手势缓存加载验证通过，无机器人或扬声器运行。音频与备份在~/.local/share/guidebot/tours/sources/，不入Git。详情GuideBot/task/guide/config/review/README.md。

---

# 2026-11-29 当前整合成果归入main并记录feature合并关系

用户要求当前仓库提交main，并将节点视作其他分支的合并。已fetch核对origin/main仍为57d288e，来源origin/feature/streaming-gesture-narration为27a3863。在codex/merge-streaming-gesture-narration保存当前整合快照，随后使用ours策略记录来源分支祖先，保留已人工迁移/验证的当前目录和文件，不重新覆盖旧结构；main快进到该合并节点后普通推送（无force）。合并关系表示该feature截至27a3863已完成本次选择性整合，不代表逐文件原样采用；以后Git将其视为已合并。

GuideBot Python3.8下389项单元通过，日志/tmp/guidebot-main-merge-tests.log；暂存diff检查和常见凭据模式检查通过。未启动实机/音频。按AGENTS要求，本地assets/audio/*.mp3增加忽略，不提交录音/运行缓存/凭据；audio1/audio2文本和工具代码提交，其他电脑需自行放置MP3，缓存仍在本机state目录。无依赖改动，requirements.txt保持单一固定版本。具体提交与远端推送结果以Git记录及本次对话最终报告为准。

---

# 2026-11-27 用户指定audio1摊手与audio2开头新增手势

已离线更新两缓存，无API/GPU/音频/机器人启动。audio1首个实际动作由R_Single_Arm_Beat换B_Open_Hold双手摊开，引用“我做不了别的”：0.13秒开始，1.13秒到位，保持0.5秒，deadline1.73；末动作保留原2.64秒开始。audio2开头新增L_Short_Nudge，引用“拍视频”：0.079秒开始、frame1在1.53秒到位、deadline1.63；原三个动作全部原时序保留，含“我”3.81秒对齐。两段结束回静息与共享会话不变。脚本/原缓存备份/验证 ~/.local/state/guidebot/experiments/audio-buttons-opening-update/；read_cache、完整串行窗口/音频边界与两缓存dry-run通过。仅缓存数据更新，无生产代码改动，physical_execution_verified=false，用户重启原工具后Enter验收。未提交推送。

---

# 2026-11-27 audio2首个自指动作锚点修正

用户明确第二段第一动作相对“我”滞后。foxy-c03wfxji等实机日志命令按缓存执行，非第二段原点复用；旧候选R_Draw_In_Hold/frame1引用“实时生成”5.09秒，而第一个“我”3.81秒，语义锚点晚1.28秒。已人工改为“我的动作”occurrence1，复用原真实时间戳离线全量编排，首动作start从3.639改为2.359秒，重点帧3.81秒；后两个命令完全不变。原缓存备份及复现/修复/验证脚本位于 ~/.local/state/guidebot/experiments/audio2-sync-fix/，check.py先失败(error1.28秒)后通过(error0)。新缓存通过read_cache、串行完整轨迹、音频边界与工具dry-run校验。未调用API/GPU/扬声器/机器人，physical_execution_verified=false，仍需用户重新启动工具Enter验收。

可见GuideBot/actions/prompts/{prompt,preplan_prompt}.md补充正向规则：自指重点帧对齐所指对象；只在语义同样贴合时选择准备充足的位置。提示词指导不能保证所有未来模型选择；此次缓存是人工语义修正，保留溯源。未修改调度/原生轨迹/静息策略，未提交推送。

---

# 2026-11-27 用户要求每段结束回静息，保留共享设备

已恢复每段playback.drained_estimated都提交recorded_playback_drained取消，GestureService去掉prepared中间段standby保持末姿态特例，统一_listen→B_Neutral_Rest。两段仍共用同一ROS/SDK/动作服务，不重新初始化。说明与回归改为每段结束静息；20专项通过 /tmp/guidebot-playlist-rest-tests.log，diff检查和实际两缓存dry-run通过。缓存不用重算、无新API/真实音频/机器人动作。

用户明确说不必检查立即播放第二段时静息过渡是否挤占开头手势，现场不会这样用。因此没有增加静息抢占、等待或调度改动，也未做该场景验证；无需继续此方向。用户需退出旧进程重跑原命令生效。未提交推送。

---

# 2026-11-27 两段缓存共用设备与ROS会话，第二段不再重新初始化

用户要求第二次Enter无需重新初始化。audio_buttons发现全部缓存有效时改为单次run，提前加载两份prepared；录制runner支持cached_prepared映射和operator_enter包边界。ROS/动作服务/SDK扬声器仅启动和关闭各一次。第一段实际drained后直接等待第二Enter，重置本段播放原点，不重开会话。普通实时/无缓存路径保持原逻辑。

为避免片段间2秒neutral占用下一段开头，共享缓存的非末段drained发送cached_segment_drained：GestureService仅在该rid确为prepared时取消全部旧工作并进入standby保持末姿态，不发neutral；下一次播放正常转speaking。普通conversation cancel与末段结束仍正常listening/neutral，安全停止不省略。工具说明同步。

389完整单元通过 /tmp/guidebot-shared-playback-all-tests.log；新回归验证两次Enter分别触发音频、两缓存预加载、资源仅start/stop一次、片段结束取消与standby保持、普通停止仍neutral。初次专项有观察neutral事件的竞态，改为等待对应事件后完整通过。无密钥真实ROS单会话两缓存→audio1→standby→audio2模拟接线成功，未启动扬声器/原生动作，证据 ~/.local/state/guidebot/ros2/foxy-pjdag4_g/session/shared-cache-acceptance.json（隔离测试domain197；先前默认domain52一次motion节点拒绝start，原因未进一步认定，未改默认domain）。现有两缓存音源指纹仍有效，diff检查通过。用户需退出旧工具进程、重跑原命令生效。无新API/真实音频/机器人动作，未提交推送。

---

# 2026-11-27 更新音源与文本后的后台动作缓存

用户替换assets/audio的MP3与同名md，已执行audio_buttons.py --prepare-only --refresh，无音频/机器人启动。当前audio1 4.94秒、2个动作；audio2 9.82秒、3个动作。两份缓存源指纹/动作资产校验及完整deadline不超音频通过，默认--dry-run确认两段均为零API/无GPU缓存回放。文件 ~/.local/state/guidebot/audio-buttons/audio{1,2}.json已原子替换，后台已就绪；用户继续原命令，设备就绪后Enter播放。未修改生产代码、未提交推送。

---

# 2026-11-27 缓存小工具改为设备就绪后Enter只触发播放

用户要求Enter后无需准备。audio_buttons缓存模式传warm_before_enter=True，recorded_stream.run只在单段prepared缓存时支持预热待机：先启动ROS、原生动作服务接管保持当前姿态、初始化扬声器、提交prepared并等gesture.prepared确认，然后才显示“已就绪。按 Enter 立即播放 audio1/audio2”。Enter前无PCM输入/无playbackorigin，故不执行讲稿手势。Enter后仅提交音频与播放起点，不重复提交prepared、不初始化模型/API/设备。设备冷启动耗时移到提示前，并非消除冷启动；第二段同样先准备后提示Enter。首跑无缓存和录制StepFun实验默认仍保留Enter前不初始化的原路径。此为用户此次要求授权的缓存预备方式；尚未替用户启动实机。

新增暖待机回归同时覆盖正常Enter及EOF退出：Enter时所有设备和缓存已就绪，此前无音频/播放时钟，Enter后才feed，取消时全部清理。17专项与386完整单元通过，/tmp/guidebot-warm-standby-{tests,all-tests}.log；diff检查和两份真实缓存dry-run通过。缓存各3动作不变，无新API/音频/真机命令。说明 test/tools/gesture/audio_buttons.md。未提交推送。

---

# 2026-11-27 修复未知句末饥饿；两段本地动作缓存已实际生成

用户授权修改准入，并要求代为推理audio_buttons两段后本地按Enter直接回放。已修改timing.grace_timing/scheduler：已知句末仍严格；未知句末不再把最新字end误作截止。同句最新证据落后播放头≤1秒时，允许播放头后250ms内近期启动（100ms提交提前量保留）；远期排队槽等新证据，旧证据超1秒anchor_grace_alignment_stale拒绝。1秒是证据新鲜度，不是动作最大迟到或整句宽限上限。下一句任意已知锚点可关闭旧句尾缺失的范围。scope_complete=false/scope_rule=recent_sentence_evidence明确标注未知句末容错；完整轨迹/多锚点统一平移/未来窗口保护/取消/严格prepared不变。

3个回归先红后绿，覆盖无未来音频仍准入、证据过旧拒绝、下句锚点关闭旧句；另覆盖远期未知边界不盲排。原foxy-4vkviesx候选/音频和时间戳到达时刻不变虚拟回放0→3命令，脚本与证据 ~/.local/state/guidebot/experiments/audio-buttons-fix/replay-stream.{py,json}，无API/设备/硬件。383项完整单元通过 /tmp/guidebot-unknown-sentence-all-tests.log；最后新增2项后30专项通过 /tmp/guidebot-unknown-sentence-tests.log。README同步语义。

新增audio_buttons.py --prepare-only：GPU完整录音对齐+每段一次DeepSeek当前stream Prompt，虚拟Scheduler编排，无ROS/扬声器/麦克风/动作执行器。已实际执行，~/.local/state/guidebot/audio-buttons/audio1.json和audio2.json各3动作，read_cache/dry-run通过；生成明确physical_execution_verified=false，非实测执行结果。API耗时1.657/0.971秒；原始解析结果/对齐事件在同目录prepare-*下。audio1启动约0.10/1.66/3.14秒，audio2约3.08/5.94/7.49秒，全部完整deadline在录音内。缓存已就绪，用户直接python test/tools/gesture/audio_buttons.py，依次Enter播放，零API/零GPU模型；仍需要设备初始化和用户Enter授权，未代播放或运动。真实ROS无密钥载入两份实际缓存各3动作通过，证据 ~/.local/state/guidebot/ros2/foxy-23y9mo3w/session/cache-acceptance.json，无playback/无物理命令。未提交推送。

---

# 2026-11-27 修复audio_buttons第一段无动作便退出与本地录音预对齐

用户实机foxy-4vkviesx：audio1完整播完6.06秒，3候选但0讲稿命令，非缓存漏取回执。L_Short_Nudge超原句；R_Single_Arm_Beat/B_Parallel_Drop等anchor_grace_boundary_pending至播放结束取消。只有结束neutral命令。原因本地文件仍模拟实时音频对齐，已知句域通常落后于当前播放，无法为迟到动作提供前向证据。cache_from_session无成功动作抛ValueError，被main顶层捕获退出，因此audio2未到Enter。

已先用无动作缓存回归复现红，再修main单段缓存异常转警告并继续第二段；不伪造空动作缓存，该段后续仍需实时规划。仅audio_buttons入口新增local_alignment：Enter后GPU worker完整文件预对齐（window300/punctuation=False/final_repair=True），确认字数完整后才初始化扬声器/上肢。之后API仍与音频同时实时开始，不等待API；时间戳一次提交，不重复喂音频给已完成worker。真实conversation与recorded StepFun流默认路径未变。缓存仍prepared-only零API无GPU。

真实GPU无API/无音频/无运动验证：audio1 32/32字0.522秒、audio2 42/42字0.978秒（均模型加载后）；用原候选及到达时序、完整新锚点虚拟调度audio1命令由0变3，不能当实测动作。脚本/证据 ~/.local/state/guidebot/experiments/audio-buttons-fix/{verify.py,verification.json}。15专项通过 /tmp/guidebot-audio-buttons-fix-tests.log，381单元通过 /tmp/guidebot-audio-buttons-fix-all-tests.log，diff检查通过。HTML ~/.answer-me-with-html/pages/page-20261127-212328.html。仍需用户原命令Enter实机重试；未提交推送。

---

# 2026-11-27 两段MP3按Enter实时动作与持久缓存工具

新增 `python test/tools/gesture/audio_buttons.py`（默认unitree真实上肢），依次Enter播放assets/audio/audio1.mp3+audio1.md（6.06秒）、audio2.mp3+audio2.md（9.22秒）。使用已安装soundfile解码/audioop转mono16k，无新依赖；默认文本完整提交、200ms音频实时输入，首次复用recorded_stream.run→ROS DeepSeek SSE/GPU标点窗/当前顺延调度，不等待规划再播。每段均独立Enter授权，初始化阶段有进度。不开麦克风/StepFun/TTS。

首次播放完成后提取成功execution_result对应的语义命令相对播放时序，保存Git外 ~/.local/state/guidebot/audio-buttons/audio{1,2}.json，含原文/候选/拒绝/来源/指纹；失败或取消未完成命令不回放，无成功动作不保存空缓存。缓存将动作首末物理帧编成已有prepared协议的合成时间锚点（非真实文字对齐），保留入口/核心/hold，复用ROS动作执行和播放结束取消/neutral。LocalRuntime新增显式prepared_only，GestureNode用PreparedOnlyPlanner拒绝任何实时规划，无密钥校验、无API客户端、无GPU启动；标准会话默认不变。缓存音频/文本/资产指纹失效则报错，不自动联网；--refresh显式重做，--only audio1可单段，--dry-run无副作用。说明 test/tools/gesture/audio_buttons.md。

379项单元测试通过 /tmp/guidebot-audio-buttons-tests.log；最后时序校验/溯源微调后13项专项通过 /tmp/guidebot-audio-buttons-focused.log。真实非offline ROS prepared-only无密钥会话加载成功、无音频/无playback/无动作，证据 ~/.local/state/guidebot/ros2/foxy-zjip25pf/session/prepared-only-acceptance.json。两对源文件dry-run通过。尚未代用户Enter或调用DeepSeek，因此真实两段缓存将在用户首次运行后生成。未提交推送。

---

# 2026-11-27 在线动作冲突总是先尝试顺延

用户要求解决semantic_window_conflict，始终先尝试顺延。Scheduler._tick_semantic新增统一defer_timing：完整轨迹保留入口/核心/hold/余量，多锚点统一平移；遇后继原本可准时窗口先移到其后，按时间扫描多个保留窗口。同批候选排序后的占用冲突也再次用最新committed_end重排，不直接semantic_window_conflict。原句启动范围仍有效；超句域anchor_grace_scope_exceeded，句末未知anchor_grace_boundary_pending等待。严格prepared/anchor_grace=False保留冲突拒绝，不抢占已提交动作，音频不阻塞。在线不再生成anchor_grace_future_conflict，README同步。

test_anchor_grace新增同批三候选串行顺延、轨迹不压缩、重复tick不漂移、排队超句域拒绝；旧未来保护测试改为保留准时动作、迟到动作排其后。GuideBot Python3.8执行 unittest discover -s test/unit -t . -q：373通过，日志 /tmp/guidebot-defer-conflicts-tests.log（最初未指定-t导致测试runtime包遮蔽业务包，已纠正命令）。未调用API、未启动音频或机器人；需重启conversation现场验证。未提交推送。

---

# 2026-11-27 conversation 实机第二轮与漏回复诊断（只读分析）

会话 ~/.local/state/guidebot/ros2/foxy-qw4frhgj/session。第二条完整可听回复9101dc9b（“我可以帮您介绍入驻企业…”）：3候选，2静态L/R_Side_Present下发完成，B_Guiding_Swing被semantic_window_conflict拒绝。以音频起点为零窗口0.822–2.422、2.448–4.048秒，整段9.62秒，后半无新动作；末尾问句9有效字未达10字门槛。仅一次规划，首候选0.921秒、整批1.292秒。原生完成为估计，不代表实测运动。

未回复U4：43.406秒候选人声，比旧播放drained43.473早67ms；49.143云端speech_backchannel并clear，无正式speech_stopped/committed/response.created；增量ASR事件没有保存文字，不能从日志还原首次原话。重复U5在55.585 committed，最终转写“我想了解周边的配套。”，56.024播放回复。无心跳超时。声学误判原因尚未确定，不能凭此归咎AEC或音量。

已导出同采样区间约41.5–57.5秒raw/AEC/AGC三份WAV，无归一化：~/.local/state/guidebot/experiments/qw4frhgj-analysis/，audio-clips.json记录采样映射和统计。完整48.64秒录音仍在原session。HTML ~/.answer-me-with-html/pages/page-20261127-204708.html。未改生产逻辑、未调用API、未启动硬件、未提交推送。

---

# 2026-11-27 改为整句启动宽限，支持多锚点与跨句保持

用户要求取消“保持必须原句结束”、多锚点启用宽限、若不冲突给整句宽限。已落实为首锚点所属句子未结束即可启动并完整执行，核心/hold均可跨句，取消固定1.5秒平移上限；多锚点采用同一平移量，批准轨迹时长/统一核心比例不变。音频不等待，播放结束/确认插话仍取消；离线prepared和旧fixed_deadline仍严格。先收集全部可编译窗口，宽限若挤占后续原本按时的候选则anchor_grace_future_conflict拒绝迟到动作，不挤走后继。提前提交遇前一个动作尚未结束、但本动作可准时开始时，改为等待释放，不立即拒绝。

GPU原有end现在保留在alignment.starts，经Anchor.has_end/end与anchor_to_wire转到ROS；末字仍播时不再只用末字start提前结束句域。旧start-only fixture继续用保守下界。Anchor接口两包已本机重建，实际已安装消息start/end/has_end往返通过。正式在线Prompt同步整句宽限、多锚点；离线保留严格。未改变10字分段或加入增量重选/跨批预算。

411项全套测试通过 /tmp/guidebot-sentence-grace-final-tests.log；ROS→IPC→原生offline关键帧/延长核心/prepared验收通过 ~/.local/state/guidebot/ros2/foxy-iz2703u_/keyframe-acceptance.json。无API/音频/机器人运行。当前实机foxy-pkou7q4h候选按原到达时间、历史start-only锚点、新deadline估计回执重放：原下发0/2/1/8，新模拟1/3/2/8；R3多锚点现在因将占用后续节拍而被保护规则拒绝，不是缺容错。证据 ~/.local/state/guidebot/experiments/wo5jq702-stream/sentence-grace-pkou7q4h/{result,events}.json及replay.py。已通过旧fixture strict历史5下发/7拒绝断言。尚待用户重启会话后Enter真机验收，未提交推送。

---

# 2026-11-27 实机四轮：round1零动作、round3一短节拍

用户反馈round2/4不错、1/3似无动作。只读分析foxy-pkou7q4h：19候选，逐轮下发0/2/1/8，总11（recorded-result的15包含4个调度器中性姿态）。round1三候选全部拒绝：L_Greeting_Wave/R_Center_Present所需全轨迹平移约2.04/2.33秒超过1.5；B_Neutral_Rest超句域；末句“有什么可以帮你的吗？”9有效字未达10，未送模型。round3 B_Open_Hold含0.5秒保持导致重排结束2.88>句域下界2.38；两锚点B_Guiding_Swing晚79ms，50ms严格分支拒绝；R_Single_Arm_Beat在播放约4.89秒入口、5.89秒核心，核心.351秒，收到native_idle_end_pose_held成功回执（estimated=true），不能声称有实测关节运动。

当前容错仍保守：hold也算必须同句结束、ROS仅start无end、多锚点没宽限、无增量重选。建议区分表达与静态保持、多锚点有界平移、未来锚点重选；末尾不足10字未经用户新决定不更改。本轮未改生产代码/阈值/Prompt，没有API/音频/运动。报告test/experiments/reports/recorded-rounds-gesture-20261127.md，HTML ~/.answer-me-with-html/pages/1-3-20261127-164617.html。

---

# 2026-11-27 修复录制流回放启动静默与缺资源端点

用户反馈无音频/动作。实际foxy-q1t6u21c、jskexeqx均在GPU模型初始化前被Ctrl+C中断，recorded-playback空且没有speaker/motion阶段。实测独立StreamingTimestamps启动20.446秒，CUDA warmup2.124秒；未启动音频/ROS/机器人。新增每阶段开始/完成和每2秒进度、异常/中断状态及phase；新回归先红后绿，旧errors空不再被误解为成功。

继续真实非offline ROS图测试发现入口漏resources.sock，proxy.start会ROS session rejected ENOENT；这是原mock流程测试遗漏的接线错误。已新增RecordedResources endpoint，匹配session/generation并实现activate/deactivate/health/heartbeat；创建在代理start之前，停止置回放stop。ROS仍是生命周期权威；不另开VoiceWorker/麦克风。修后真实非offline ROS图proxy start成功，证据 ~/.local/state/guidebot/ros2/foxy-pfkpu2h9；只初始化规划代理，未提供文本/音频，无API/硬件命令。16项相关测试通过，含资源IPC与错误会话拒绝、慢启动中断、Enter gate等。用户仍需重跑原命令按Enter现场验收，尚未代启动扬声器/真动作。无提交推送。

---

# 2026-11-27 补录制流实机播放入口

用户要求用已存本地录音模拟StepFun流，当前DeepSeek+GPU规划并真机播放/动作。新增 test/experiments/gesture/play_recorded_stream.py：默认四轮fixture，--round 4可选长回复，--gesture-backend unitree真动作；simulated仍真播音。--dry-run仅检查哈希/分片。所有ROS/GPU/DDS/音频/运动在用户Enter后启动，未代按或运行真机；不打开麦克风，不调用StepFun，只调用DeepSeek。复用LocalRuntime/ROSGestureService/MotionRuntime，真实播放回调提供起点与取消，忽略历史计划/锚点/完成。GPU当前标点窗实时重算。原录音为已增益16k扬声器参考，StreamingSpeaker新增feed_pcm16免重复增益/重采样；原feed保持不变。后台读conversation.env并明确DeepSeek provider。

默认fixture ~/.local/state/guidebot/experiments/wo5jq702-stream，已dry-run验证4轮137文本delta/300音频包；第4轮71/155。14项录制流适配/无设备流程/扬声器测试通过，diff检查通过；实机尚待用户Enter验收。日志输出到新ROS会话session的recorded-playback.jsonl/provenance/result，退出关闭扬声器/对齐/ROS代理并释放运动资源。没有提交推送。

---

# 2026-11-27 实现在线单锚点容错与正向Prompt

用户授权加入容错，并要求Prompt用正向规则、每短句1～2动作、保持姿态才倾向空列表。timing.py添加1.5秒全轨迹平移上限与100ms提交提前量；scheduler在线单锚点错过入口（含负起点）时在同句已知后文界限内整体后移，入口/核心/hold不压缩。句域硬标点近似、逗号软边界；start-only ROS锚点用同句已知后文start作保守句末下界，证据不足暂等但最大平移会超时。多锚点和_prepared离线保持严格；冲突不抢占。command标alignment_mode/anchor_shift_s；scheduled含原始开始和scope。没有改音频播放路径。

正式在线/离线Prompt重写为正向表达，保留quote/frame/hold JSON；每有信息短句目标1～2动作、普通优先1个，在线每批上限3保持接口一致。后台动作表加execution_timing真实入口/核心/保持下限，所有规则仍在可见Prompt；没有向模型传时钟/锚点。每句数量仅模型指引，不保证落地数量；跨批预算与增量重选仍未实现。

新增test_anchor_grace.py覆盖负起点完整执行、过期、句域、待补锚点、取消、冲突、多锚点与离线严格模式等。实验replay默认明确关闭宽限以保留历史断言；--anchor-grace启用新逻辑并按新deadline模拟完成，输出独立anchor-grace子目录。四轮12候选：6下发（2容错）、6拒绝（宽限1、句域2、冲突3），比基线5下发净增1。新Prompt尚未调用模型验收，无API/音频/机器人运行，无提交推送。完整验证结果见 /tmp/guidebot-anchor-grace-final-tests.log。

---

# 2026-11-27 正式Prompt改用feature表达思路

用户要求普通事实也应考虑韵律，而非Main示例默认空动作。已修改 GuideBot/actions/prompts/prompt.md 与 preplan_prompt.md：按语义段组织、语义与韵律分工、无贴切语义动作时主动考虑紧凑节拍；事实/否定示例改用已注册R_Single_Arm_Beat frame1，纯连接词保留空动作例子；每批3个明确为候选上限。保留quote/frame协议及现有严格执行契约，未把尚未实现的宽限/共享预算写成已具备能力。14项keyframe/streaming测试通过，diff检查通过；未调用模型、音频或机器人，无提交推送。Prompt只在planner创建时加载，需要重启会话。更早自然手势容错/密度方案仍待实施与实验。

---

# 2026-11-27 可编辑HTML四轨时间轴

用户确认按每轮独立、播放起点为0的四轨绘图。新增 test/experiments/gesture/html_timeline.py 与 session_timeline.html，直接生成自包含HTML及data.json，不依赖图片、外部脚本或fetch。默认输出 ~/.local/state/guidebot/experiments/wo5jq702-stream/html-timeline；交付副本在 /home/fk/.codex/visualizations/2026/11/25/01a210d5-757a-71e2-95df-328d314b5d62/conversation-timeline。页面含四轮切换、缩放、条目解释、精确表、JSON/CSV下载、原始路径与时间换算。7项测试、四轮JS冒烟和Firefox真实渲染通过。原始日志仍在 ~/.local/state/guidebot/ros2/foxy-wo5jq702/session；gesture.jsonl存在并发写坏行，优先events/alignment/gesture-summary交叉核对。拒绝窗口重建和已下发完成估计均明确标注。没有修改生产逻辑、调用API或启动音频/机器人；未提交推送。

---

# 2026-11-27 建立实机回复流式实验源与四轮时间轴

新增test/experiments/gesture/replay_session.py：prepare严格导出wo5jq702四轮/137文本delta/300音频delta到 ~/.local/state/guidebot/experiments/wo5jq702-stream；replay默认虚拟时钟重放真实Scheduler并断言5下发/7跳过及三类原因；--wall-clock按原始节奏但不播放。align已经实际运行当前GPU标点窗，25/25、40/40、26/26、108/108，0告警，没有API/设备。原PCM为16kHz固定增益扬声器参考，原24kHz网络包未保存；按原始包长和连续重采样游标恢复PCM分片，文本delta逐字原样。录音/fixture/生成物仍在Git外。

显式plan子命令可调用新DeepSeek动作规划，仍不调用StepFun、只模拟运动，并使用录制锚点；本轮没有联网运行，仅用假模型验证接线。6项流式数据/校验/规划器接线测试通过。stream_inputs提供PCM与text/done事件供后续策略实验，不要用仅复用历史候选的replay去声称新Prompt效果。

session_timeline.py使用已有系统Python3.8/matplotlib生成4张标准时轴图，无新依赖；业务/GPU实验仍GuideBot3.8。session_report.py生成answer-me-with-html草稿。最终页面 ~/.answer-me-with-html/pages/page-20261127-115933.html，847KB，已验证4嵌入PNG解码有效。每轮包含完整文本、请求开始/首动作/整批收到、计划窗口/实际下发/冲突时间。第四轮冲突11.49–12.32和11.81–12.32秒。两时钟映射跨度.248ms；无调度记录的拒绝窗口按最终锚点与导出资产重建，不是实测轨迹。

解释GuideBot/actions/prompts四份Prompt：正式stream prompt.md、正式preplan_prompt.md；reference_*仅来源旧结构化协议实验，不同时拼接、不用于日常会话。本轮未移动Prompt或修改生产策略。完整命令与限制见docs/recorded-conversation-experiments.md。无推送/提交。

---

# 2026-11-27 实机会话动作密度诊断（仅分析）

用户提供foxy-wo5jq702。4轮/13规划请求/12候选/5业务动作成功回执（estimated）/7跳过；逐轮0、2、0、3。原始与离线真实Scheduler重放均为负起点3、迟到2、冲突2。迟到分别约653ms和377ms；没有业务动作原生拒绝。DeepSeek平均.973秒，GPU对齐平均134ms/p95 184ms，最终25/40/26/108单元完整。主要差异是feature规划未来可用锚点/占用排除/新锚点再规划，而当前纯文本批次选词不含可执行区域约束、每段一次拒绝后不重选；不应把问题全归为取消3秒等待。整体晚播也无法修复音频相对负起点。另5批空动作，第一轮9有效字尾句按10字规则未送。

详细报告test/experiments/reports/conversation-gesture-density-20261127.md；离线复现 ~/.local/state/guidebot/gesture-analysis-wo5jq702/replay.py（PYTHONPATH=. GuideBot python运行），无API/音频/机器人调用。发现service与ROSGestureService共写gesture.jsonl有2坏行，summary.text因缺gesture.text为空，使用events/summary/native交叉核对。本轮没有修改生产策略或日志写入，建议下轮在本地过滤可执行原文/占用区域、有限重选，再强化语义韵律Prompt；保持纯文本协议、标点窗、非阻塞音频和批准轨迹下限。中途口头曾误报4负起点/1迟到，已明确纠正为3/2，所有最终报告均为正确计数。

---

# 2026-11-27 修复失效StepFun知识库绑定

用户更新知识文件后同步失败，POST /vector_stores/432015706187599872/files明确HTTP400 vector_store_id不存在。新增knowledge同步显式 --new-store：持锁备份manifest（0600），清空旧file/pending/retired绑定，新建并同步当前文档，不删除旧云端资料。--dry-run不改绑定/不联网；失败用普通sync续传。23项知识库测试通过，覆盖失效旧ID、备份与不误删旧关联。

已按用户当前同步意图实际执行 --new-store成功，新的知识库437449089969520640，Q&A.md上传并关联成功；再只读检查云端关联1文件、本地0待同步变更。旧manifest备份在 ~/.local/state/guidebot/conversation/knowledge/ab413ff89a13f516/manifest.backup-*.json，原状态保留含中断上传IDs。没有音频/运动启动、未重测实时503；需用户重新运行main按Enter检验。日志 /tmp/guidebot-knowledge-recovery-live.log；test/docs/setup.md增加恢复命令。仍在整合分支，无提交/推送。下方“本轮无云请求”指之前动作整合轮次。

---

# 2026-11-27 选择性接入 streaming-gesture-narration（尚未推送）

当前分支 `codex/merge-streaming-gesture-narration`，基于main `57d288e`，来源feature `27a3863`。用户授权按非阻塞音频/GPU标点窗/GuideBot Python3.8方案接入。实现已留在独立分支工作区，未提交、合并或推送。requirements未变化；不需要安装依赖。本轮没有启动真实麦克风、扬声器、DDS控制或云API。继续保持Enter手动启动，不代替用户操作现有浏览器导航服务。

已迁入24个可选动作及批准元数据、录制/描述注册工具、原生共享控制锁与关键帧分相执行。生产LLM输入为原文+完整可见Prompt+后台动作表，输出action/keyframes(frame,quote)/hold_s；DeepSeek SSE按完整对象校验入队。模型不接收unit、时间戳或播放进度。本地绑定原文和时间戳，入口固定1秒，完整核心不压缩，迟到/预算不足跳过。音频不等待3秒或规划；缺乏自然提前量可能没有动作。沿用feature同轮串行不抢占，冲突候选跳过；用户确认打断仍取消。历史固定期限抢占只保留兼容路径。倾听姿态B_Neutral_Rest，原生偏差阈值仍0.3rad。

正式在线Prompt GuideBot/actions/prompts/prompt.md；离线全文 GuideBot/actions/prompts/preplan_prompt.md。reference_*仅供 test/experiments/gesture_from_audio 原协议对照，生产不导入test。导览采用现有bundle的逐可恢复片段预编排，GuideBot/task/guide/gestures.py负责生成/签名/校验。prepare.py --gestures显式调用TTS和DeepSeek、本地GPU完整对齐；运行时只加载，不后台生成、不延迟讲解。缓存缺失/无效有提示且仅播放离线语音；插话回复仍在线动作链路。签名覆盖音频、离线Prompt、metadata及points，读取时验证锚点/时间/顺序/轨迹边界。启动入口已解除tour手势禁用，并避免手势host.sock与voice-only端点重复绑定。原分支整点连续9动作演练的成功音频/artifacts未迁入本机，不声称复现。

GPU时间戳沿用主线CUDA实现/预热，仅切标点窗并迁入队列合并。音频不丢，冷启动积压每4秒推进；标点前末字end作为切点，无标点可增长，不限12秒。最终仅当前标点窗使用已知剩余字数，补齐原先count估计漏末字，不做全文repair。45.48秒真实历史音频实际工作进程回放：197/197单元、62次更新、0乱序/告警、0前缀重同步、取消旧回复不回流。证据 ~/.local/state/guidebot/streaming-merge-20261127/punctuation-worker-final/{summary,events}.json*。回放文本是历史最终文本到达时刻，不是逐delta真值；时间戳完整覆盖不代表声学精度合格。此前参考p95 160ms/max480ms偏差仍是已知限制。

验证：378项Python全套通过 /tmp/guidebot-merge-final2-tests.log；随后host端点独占回归18项通过 /tmp/guidebot-final-activation-tests.log（新增1项）。原生构建与6项CTest通过；ROS两个接口包已重建。实际本机ROS→IPC→原生offline Player关键帧执行、延长核心和prepared输入通道通过：~/.local/state/guidebot/ros2/foxy-7vgmcgwn/keyframe-acceptance.json。无硬件/音频/云。main --help、tour --dry-run、来源CLI help和diff --check通过。

人工入口（均conda activate GuideBot）：
- 对话模拟：python main.py --service conversation --gestures
- 对话真机：python main.py --service conversation --gesture-backend unitree
- 导览准备：python test/tools/tour/prepare.py --gestures （联网预生成，不播音）
- 导览模拟：python main.py --service tour --gestures
- 导览真机：python main.py --service tour --gesture-backend unitree

所有运行仍等用户Enter；--gestures只模拟动作，语音仍真实。真机新资产、现场打断/AEC和云模型动作质量尚未验收。详细操作见docs/tour-service.md，方案与来源映射见docs/plans/streaming-gesture-narration-merge.md，下方均为历史记录。

---

# 2026-11-26 增加浏览器内原生参数面板并说明选目标流程

用户问蓝色膨胀区如何可视化调节、如何选目标规划行走。新增browser_rviz.py parameters动作，通过私有请求文件让桌面worker启动本机已装rqt_reconfigure1.0.8，GuideBot Python+隔离ROS182+当前私有X显示，未新增依赖。参数窗口属于可选进程，关闭或启动失败不结束桌面；status含parameters_open/parameter_error。补sys.path根目录供独立worker导入runtime，实际验证窗口打开、节点可见，关闭/再打开不影响桌面。4项browser单测和diff --check通过，未改任何实际参数，未按Enter、启动live源/音频/运动。

原桌面因terminal exited已结束，已重开--navigation live预览桌面desktop-m5233_pf（PID97030，具体用status确认），6080、motion=false、awaiting_enter=true，并打开参数窗口。不要替人Enter。rqt窗口已通过X11 resize放大（不发送键鼠事件）；未来小窗用户可拖大。Mac需重新open读取current/url。test/docs/browser-rviz.md新增操作说明。

当前预览robot_radius=.70、inflation_radius=1.05、cost_scaling_factor=3；RViz Alpha只是视觉，实际参数在rqt的/global_costmap/global_costmap和/local_costmap/local_costmap。rqt修改仅当前会话，不自动保存；独立近障环不随这些参数动态改变。上轮最后ready=false、Obstacle inside stop ring、goals=0，选目标前需要处理准入。目标工具2D Goal Pose点击拖动指定终点/朝向，起点来自实际定位；当前不驱动机器人，机身外参/占地标定仍未完成，不应教用户仅arm就能行走。

# 2026-11-26 修复导航Enter后RViz黑屏与浏览器断线

用户按Enter启动雷达后黑屏断线。原会话desktop-h2dd5_8u日志明确RViz Cannot create GL vertex buffer退出，定位当时lost=false、TF新鲜；desktop worker随后关闭VNC/web导致断线。使用test/integration/navigation/graphical_acceptance.py重放4/12秒均复现，间歇性短跑也有通过。原生gdb抓到SIGABRT Thread17：PolygonDisplay::processMessage -> Ogre::ManualObject::end -> GLHardwareVertexBuffer，来自TF MessageFilter transformReadyCallback/TransformListener后台线程，无GL上下文。不是地图sampler启动警告；未改系统shader、驱动或GL版本。

runtime/ros2/adapters/navigation_visuals.py将实际local/global costmap PolygonStamped保留header/坐标转为闭合LINE_STRIP Marker，MarkerDisplay在GUI队列处理。rviz_config.py两种轮廓均不再加载PolygonDisplay，仍显示轮廓；后端规划/碰撞不改。navigation_control.py挂接转发并记录footprint_messages。browser_rviz.py在会话失败/结束时保持桌面，status新增session_state/session_error；不自动重启源或运动。rviz.py finally忽略二次SIGINT/SIGTERM避免桌面stop中断清理；重放探针完善stopped错误提示。临时gdb包装已删除。

335项Python回归通过；轮廓配置测试先红后绿。完整53秒原生图形+Nav2+RFB通过，25帧采集、153odom/scan、89AMCL，local/global各159次实际轮廓，完成后浏览器仍连通。再跑12秒（各34轮廓）通过且已实际检查navigation-rendered.png显示地图/scan/代价地图。主动终止RViz验证浏览器/终端保留；两种退出owned_children_after_stop=[]。合成机器人Nav2闭环通过，另核对Marker几何/时间戳不变。证据test/experiments/reports/rviz-black-screen-20261126/。没有live采集/音频/硬件运动、依赖或requirements更改、提交推送。

已恢复browser_rviz.py start --navigation的live预览桌面（6080），具体current目录/PID用status查询，不要继续用下方旧PID。保留服务运行并等待用户Enter，motion_enabled=false；Mac需要重新执行open通过SSH读取current/url，密码未输出。不要替人按Enter或开启运动。旧会话的近障/协方差准入和未确认机身几何问题仍在，不因图形修复而放行。操作见docs/browser-rviz.md和docs/autonomous-navigation.md。

# 2026-11-26 RViz完整Nav2软件链路已接入，真机速度因缺标定未启用

用户要求一次接入选目标、自动规划避障和行走。已实现全套软件，不能声称真机自主导航已完成：用户确认Mid360原厂未改，但没有外参文件；GuideBot/navigation/config/hardware.yaml保持confirmed=false、数值null。官方URDF blob49aeacd82072a6cb9847fac05ba59d9c35b0664e的mid360相对torso并非校平雷达到行走坐标，本机还含YZ翻转、活动腰，未猜测/伪造TF。新docs/autonomous-navigation.md为权威操作及准入说明。

rviz.py/browser_rviz.py新增--navigation（NavFn A*/RPP/3D点云ObstacleLayer/1Hz重规划/目标relay）和独立--motion --hardware，后者只允许live且缺标定在子进程/Enter前拒绝。runtime/ros2/adapters/navigation_control.py负责goal_pose->NavigateToPose、arm/新目标/stop/取消/过期/近障/协方差/TF/地图/单速度writer检查。GuideBot/robot/navigation.py为独立SDK出口，GetFsmId只接受500，不切步态，lowstate腰12/13/14新鲜且离参考<=.03rad；SetVelocity只用duration=.20s，不用Move默认1s或无限时长。GuideBot/navigation/velocity.py共享限速/坐标杠杆臂换算/序号令牌短租约，规划.10m/s，独立最大.15m/s/.25rad/s。SDK父进程消失、租约过期/非法归零；被强杀时仍依赖未实测的机器人端短持续行为。单账户锁不能排除其他账户/原生DDS/遥控器写入。

导航预览半径.70m仅占位；硬件包络按body_radius+偏移+.05生成。近障环为包络外.20m，3D高度.08–1.90m，点云/TF>.8s停止，AMCL协方差>.25拒绝。真实录制确有近障/协方差拒绝，未绕过。当前不得启用真机运动，需先核对外参、全身轮廓/姿态、自回波和定位。没有台阶/跌落检测。main.py导览仍默认人工导航，此次入口是RViz实验工具，没有悄悄改生产tour。

真实Nav2合成机器人闭环通过：294点绕墙路径、短目标成功、未arm/旧目标拒绝、12cm障碍停止约141ms、点云中断约911ms、恢复不自动arm、人工stop、initialpose撤销许可；无SDK/硬件速度。假RPC测试运行真实SDK看门狗循环验证停发/退出归零和.20s时长。真实53.38s录制在完整Nav2图回放通过，533cloud/10678imu/43388odom桥接完整，153前端odom/scan、90AMCL、1启动缺yaw、lost=false，中位197ms/p95 283ms。不是独立定位精度/实际避障验收。证据test/experiments/reports/nav2-full-stack-20261126/。最终333项Python全套回归通过，diff --check通过。

Foxy完整图需要进程私有Cyclone MaxAutoParticipantIndex40；不改系统/SDK配置。前端朝向订阅改depth1避免820Hz深队列在ICP期间积压，录制桥不丢；等待配对yaw不算ICP几何失败，2s陈旧/几何/跳变限制保留。新增lidar-poses.csv供后续标定。Foxy RPP最终距离硬编码.25m附近，goal_checker采用.25m避免停在更严容差外。

本任务原浏览器桌面已正常停止并重开--navigation；当前desktop-h2dd5_8u，PID75131（用status重新确认），ROS182，HTTP127.0.0.1:6080，nativeRViz已显示地图，awaiting_enter=true，motion_enabled=false。不要替人按Enter。Mac重跑open读取current/url（含新密码，不能工具输出）；现有SSH转发仍可用。RFB认证/1600x1000帧已检验，不发输入。保留服务运行。未启动新live源、音频或SDK运动，未安装依赖/改requirements/提交推送。保留其他任务全部未提交修改。

# 2026-11-26 按用户要求归档旧锚点Prompt与规划器

用户确认GuideBot/actions/prompts只保留一个正式prompt.md。旧anchor_prompt.md、few-shot、Planner.plan与消息组装已归档test/archive/anchor_planner；对应测试与开发工具更新为显式导入。GuideBot/actions/planner.py移除，catalog不再组装旧Prompt。共用ActionStream与客户端初始化独立为GuideBot/actions/streaming.py，SemanticPlanner继承PlannerClient，不依赖归档代码。正式服务的凭据检查使用共用客户端类型；ROS公共模块移除无用旧Planner导入。日常只编辑GuideBot/actions/prompts/prompt.md。旧报告下方的双Prompt说明是历史状态。本轮未操作现有browser-rviz服务。

验证：全套326项Python回归通过；客户端拆分后相关手势与规划回归通过。历史Prompt预览与main.py --help通过，正式包静态导入检查无test/archive依赖。知识库已被工作区其他编辑改为Q&A.md，因此配置测试改为验证知识库非空，不再固定三份文件；未改写知识库。未启动音频、运动或云请求。

# 2026-11-26 原生RViz已映射浏览器，等待用户Enter

用户放弃NoMachine与XQuartz安装，明确要求原生RViz通过浏览器桌面。已部署用户私有Xvfb/Fluxbox/x11vnc/noVNC/websockify，入口test/tools/navigation/browser_rviz.py setup|start|status|stop，指南docs/browser-rviz.md。Mac仅系统SSH转发6080和open读取私有current/url即可，无客户端安装。依赖rootless Ubuntu包提取到~/.local/share/guidebot/deps/browser-rviz，不改系统包/桌面/SSH、无requirements变化；版本SHA证据test/experiments/reports/browser-rviz-20261126/。

服务当前将以live模式留在后台，桌面等待用户Enter；不要自动按键或重复启动真实源。状态命令可查rviz_ready/awaiting_enter。当前连接URL含随机VNC密码在~/.local/state/guidebot/navigation/browser-rviz/current/url（0600），不要在工具输出/报告/Git披露；Mac open用ssh读取，fragment传密码。HTTP仅127.0.0.1:6080，VNC随机本机端口且强制口令，私有Xauthority/-nolisten tcp。current指向新会话，stop/start会更新密码，Mac重新读URL。stop先SIGINT私有rviz runner让其清理独立ROS进程，再停桌面组件，不操作其他容器/用户桌面。

原生RViz OpenGL3.1窗口已实际查看地图；browser配置5FPS/TopDownOrtho适合软件渲染，Foxy缺失DepthCloud需从适配配置删除（仅禁用也会加载），未改上游原件/系统shader。初次图形回放有lost，已限制LP_NUM_THREADS=2、ROS独立域182避免混入其他实验；GUI replay等待地图绘制后才放数据。前端现pending槽等待一帧对应odom最多0.5s，latest槽继续替换新云，50ms检查/仍最多3Hz计算；不再因回调顺序立即拒绝连续缺odom，原质量/跳变/2s陈旧限制未放宽。

最终全53s图形回放desktop-gblb8wt3通过，120odom/scan、71AMCLposes、仅1启动缺早期odom拒绝，无lost、TF新鲜、零速度publisher，前端接收至发布中位298ms/p95 465ms。协议探针test/tools/navigation/probe_browser_rviz.py通过WebSocket+VNC认证并收到1600×1000实际帧；错误密码拒绝，不发键盘事件。30项导航相关单测通过。尚未在真实Mac浏览器操作或实机移动验收，未启动本任务真实DDS/音频/运动。原生RViz indexed shader启动会记单次link警告但地图实际正确显示，记录在报告。没有提交推送，保留重构前后全部现有改动。

# 2026-11-26 已完成用户确认的 G1 目录重规划迁移

用户已批准并要求落地。当前唯一结构规范是 test/docs/repository-layout.md；日常编辑改为 developer/conversation、GuideBot/actions/prompts、GuideBot/task/guide/config，对应任务A接待、共用手势、任务B导览。GuideBot/speech已并入GuideBot/conversation；G1封装在GuideBot/robot；启动与ROS移到根runtime，拆app/orchestrator/ros2/ipc/interfaces/telemetry。main.py仍为唯一生产入口，Enter开始/结束不变。旧tools/tests/drivers/config/user_config/archive以及GuideBot/runtime、ros2、speech、diagnostics目录均已移除，不要按历史命令重新创建。

所有主动诊断、测试、开发工具、实验报告与历史实现归test。安装构建入口test/tools/deployment/setup.py和test/tools/ros2/build.py；语音准备test/tools/tour/prepare.py；RViz入口test/tools/navigation/rviz.py；旧docs/experiments证据在test/experiments/reports。被动在线记录保留runtime/telemetry，正式代码不导入test。现有锚点规划器模板改GuideBot/actions/prompts/anchor_prompt.md，正式语义手势仍使用actions/prompt.md。

模型实体已移出仓库：~/.local/share/guidebot/deps/LocalVQE/models与deps/funasr-fa-zh，替换原先指回drivers的链接；无重新下载。原生构建新路径deps/motion/build-guidebot-layout，ROS构建ros2/foxy/build-layout，安装仍ros2/foxy/install；两个包均重建。requirements/environment不变，Python3.8命名GuideBot环境不变。知识状态读取兼容旧user_config和原GuideBot/agent路径，本账户实际旧状态读取成功且不上传。导览bundle不变，四段缓存全部命中；41份任务/动作文件逐字节未变。recordings保持人工恢复位置且Git忽略。

证据test/experiments/reports/layout-migration-20261126/{README.md,validation.json,moves.json}。迁移前281项基线通过；迁移后324项Python、4项C++、JS编辑器回归通过；ROS通信/原生模拟/对齐/四种生命周期/导览/语义/截止时间、Nav2假服务器均通过。2秒真实录制离线回放20cloud/402imu/1623odom发布=接收、无覆盖/错误。预检依赖/模型/动作/关节限制通过。未采音、播放、连接真实机器人DDS或运动，未调用云服务、未安装依赖、未提交推送。真机效果仍待用户Enter验收，不代表导航避障完成。

保留了迁移前所有未提交修改；源码tar、原有diff/状态、旧build与映射在Git外~/.local/state/guidebot/layout-migrations/20261126-143743。后续参考本节新路径；下方历史记录仅作追溯。

# 2026-11-26 已按用户要求直接复用上游RViz＋标准AMCL

操作指南docs/rviz-navigation.md；主入口tools/navigation/rviz.py live|replay --map-directory ~/.local/state/guidebot/navigation/maps/lab-lv280ttd，replay另加--capture ~/.local/state/guidebot/navigation/lab-lv280ttd。默认需要桌面DISPLAY并启动RViz，--headless仅后端验证。live先启动地图/AMCL，再等用户Enter才建SDK真实传感器源；没有运行live源。不要再扩展网页作为主导航UI。

GuideBot/navigation/config/upstream保存固定SHA ace298393ec6cadc1f4a66e70a3311e1d2c4d7ff 的g1_navigation.rviz/localization.yaml原件与BSD许可；rviz_config.py生成会话专用Foxy适配（omnidirectional模型，PoseArray /particlecloud，实验室地图，禁用不存在的模型/相机/代价地图）；保留上游2D Pose Estimate/目标工具，但没有控制器，目标不驱动机器人。原生map_server、AMCL、pointcloud_to_laserscan、lifecycle_manager均直接运行，无新增依赖。

未知雷达到机身外参，lidar_odometry.py＋ros_lidar.py提供测得的地面校平与相对点云里程计，仅原厂相对yaw初值。AMCL负责地图定位；TF为map -> guidebot_lidar_odom -> guidebot_lidar_ground，最后是地面投影雷达参考点，不是robot_center/base_link，无伪造identity外参。SDK source/ROS分进程、原域0/本机隔离142，现有传感器桥复用。ROS图监测速度publisher，2s数据/TF新鲜度、跳变/时间倒退/连续失败置lost并停止本次进程，自动导航未接通。

证据docs/experiments/upstream-rviz-20261126/：全53s原速真实ROS回放rviz-a2sknc7l，533cloud/10678imu/43388odom全部桥接无错；3Hz前端157odom/157scan、4次缺对应odom拒绝、91AMCLposes、lifecycle均active，零速度publisher，lost=false。前端回调至发布中位175ms/p95 253ms；同录制轨迹位置差中位13.7cm/p95 33.2cm，非独立真值。后续加TF诊断后8s rviz-2ui6ylhq验证last_active_localization map_to_lidar_fresh/odometry_fresh=true，末次清理日志TF变旧正常。28项相关单测及diff --check通过。当前无DISPLAY，RViz窗口尚需用户桌面验收；没有运动、音频或导航控制器、没有改requirements，未提交推送。

# 2026-11-26 实时定位只读原型回放通过；用户询问为何未优先用上游RViz

新增localization.py/localization_runtime.py/localization_web.py、test/tools/navigation/localize.py、web/localization.html及test_localization.py。live需Enter后启动只读SDK source独立进程，不建ROS节点或运动API；固定3D点图ICP，latest-only点云、5000条odom缓冲、相对yaw初值、2s过期/时间倒退/跳变/连续3次失败置lost需重启，网页只读loopback白名单。真实53s CDR按原速完整回放localization-t7ovabew：533cloud/10678imu/43388odom全收，159accepted、1启动缺odom rejected，373cloud按3Hz主动跳过，接收至结果中位213ms/p95 269ms；不代表源采样端到端或独立场景精度。未启动live。测试fixture的mock时钟调用数已修复。

用户最新问“原仓库没有提供rviz完成这些功能吗？”已重新通过GitHub API核对固定SHA：g1_navigation/config/g1_navigation.rviz含map/scan/particles/plan/costmaps/TF/SetInitialPose(/initialpose)/SetGoal(/goal_pose)，README明确SLAMToolbox/AMCL/Nav2用于unitree_mujoco路线；nav_stack本身不启动RViz/模拟器，nav_sim附带模拟器+RViz，g1_bringup支持rviz:=true。应优先复用原生RViz与标准导航后端，网页仅备用验证工具，不继续无必要地扩展替代导航UI。用户尚未明确要求切换代码，但问题是当前任务的重要方向提示。真实TF/外参/定位ROS输出仍未完成，不可整套上游bringup/nav2直接启动。

# 2026-11-26 用户确认地图基本符合，完成离线固定地图定位一致性检查

新增tools/navigation/check_localization.py，证据docs/experiments/lab-localization-20261126/。lab-lv280ttd偶数帧建固定三维点图26653点、奇数帧连续跟踪89/89通过；首帧起点扰动0.15/-0.15m/5°，后续上次定位+odom相对yaw初值，无每帧真值初始化。最低overlap86.64%，内点RMS中位5.11cm，ICP中位106.70ms/p95 141.09ms，不含解码/地面拟合。相对原建图轨迹位置差p95 12.53cm、最大12.90cm，角差p95 1.88°。同次录制且地图帧位姿来源于完整建图，不是独立采集验收或物理精度，也非全局初始化。结果Git外地图目录localization.csv/localization-report.json。未启动任何实时雷达/ROS/DDS/音频/运动，未改依赖。下一步应接实时雷达位姿展示，初始近地图起点，仍不接运动；没有校准robot_center外参。

# 2026-11-26 已将用户闭环录制建成离线地图初稿

用户要求用lab-lv280ttd开始建图，已完成。证据docs/experiments/lab-offline-map-20261126/{README.md,report.json}；地图Git外/home/fk/.local/state/guidebot/navigation/maps/lab-lv280ttd/{preview.png,map.pgm,map.yaml,trajectory.csv,report.json}。533cloud/10678imu/43388odom、53.38秒；每三帧一帧178帧，轨迹13.20m，5cm栅格349×419。原厂odom端点7.51cm、点云累计端点9.87cm；独立首末点云匹配81.35%重合/6.94cm内点RMS，累计与独立闭环差12.42cm/1.48°。未强制拉回原点或图优化，报告offline_draft_consistent、navigation_ready=false。

实测MID360坐标Z朝下且随步态倾斜；每帧地面RANSAC校平，地面高度中位1.237m。保留0.3–1.7m高度、0.5–12m范围点，三维对应点做平面ICP、前8帧局部地图，odom仅提供相对转角初值（0.3s最大转身36.7°，此前二维/无角度先验三维匹配虽局部重合高但8–9m闭环漂移失败）。不假造robot_center外参，地图原点为首帧校平雷达。缺逐点去畸变/已标定外参/实时定位/实时低障碍与三维避障/运动桥；不能直接导航。先让用户对照现场核对地图，再做外参、实时定位与受控导航。

新增GuideBot/navigation/offline_mapping.py、test/tools/navigation/build_map.py；test/docs/lab-mapping.md含精确复现命令，--output需不存在，输出默认Git外，SDK IDL解码在sdk_environment独立进程且不建立DDS participant。最终工具完整从CDR重跑lab-lv280ttd-verified，地图/预览/轨迹/报告逐字节一致；17项相关单测及diff --check通过。未安装依赖、未启动音频/真实DDS或移动，未提交推送，保留既有工作区改动。

# 2026-11-26 用户已录78秒实验室，修复无效回放路径的报错

用户真实采集~/.local/state/guidebot/navigation/lab-auwlng7g，78.36s，782cloud/15670imu/63756odom，接收与发布相同、无覆盖/错误。用户原样复制了文档/采集目录占位符导致FileNotFoundError；应给精确可粘贴命令python test/tools/navigation/lab.py replay --capture "$HOME/.local/state/guidebot/navigation/lab-auwlng7g" --web。工具现先校验capture目录和必需文件再启动ROS/web，路径错误直接清楚退出；sensor_ros在主动关闭listener时不再把预期OSError记为Bad file descriptor。test/docs/lab-mapping.md补具体命令。6项sensor单测通过（新增路径错误不启动进程回归）；真实用户记录前2秒回放20cloud/402imu/1630odom全部接收=发布无错。未重新采音/采雷达或移动，未提交推送。累计建图尚未做，后续应分析这份数据的TF/外参和odom质量。

# 2026-11-26 已接通真实雷达/IMU/odom，浏览器预览与实验室采集

用户要求继续接通并教学，可自行采集实验室。eth0原生SDK CycloneDDS domain0成功发现并实际接收rt/utlidar/cloud_livox_mid360（livox_frame，10Hz约2万点）、rt/utlidar/imu_livox_mid360（原frame空，200Hz）、rt/dog_odom（odom->robot_center，实测约800Hz）。发现global_map/SLAM相关端点但6秒未收到map；不能称已有有效地图。先前仅本机ROS回环无topic的结论不足以代表机器人侧没有数据。原生DDS发现/读数只建DataReader，不请求移动/模式/语音。ROS直接eth0混库探测SIGSEGV，故严格SDK/ROS分进程。

新增drivers/unitree_sensors/runtime.py只读订阅（SDK缺Imu时按标准IDL补Imu_）；runtime/ipc/sensor_wire.py限制私有socket帧8MB；sensor_ros.py用标准ROS反序列化发布本机三路话题，cloud/IMU/odom队列有界且统计丢弃。机器人源时钟比PC2约慢484秒，ROS副本统一使用首样本共享偏移，原始CDR+JSONL索引仍保留原时间和本机接收时间；这不是硬件时钟同步。IMU/odom不为展示而降采样，预览最多4000点只影响预览。没有伪造雷达与robot_center的TF、没有累计建图/Nav2或高层速度桥。

test/tools/navigation/lab.py live --record --web按Enter启动只读采集，Ctrl+C收尾；默认Git外~/.local/state/guidebot/navigation/lab-*，同时原始samples.cdr+samples.jsonl和标准ROS2SQLitebag。独立ROS域140+UID%40（fk=142）回环，私有socket，单账户flock防混流，独立进程清理、末尾排空后收bag。--web只监听127.0.0.1:8765，浏览器单帧点云拖动/缩放，HTTP严格只开放页面/点云preview/status，不暴露原始文件；SSH可-L转发。--rviz需实际DISPLAY，本轮无桌面未人工验收RViz窗口。GuideBot/navigation/config/lab.rviz已准备。lab.py replay --capture PATH --web只读原始CDR离线按原节奏重放，无robot DDS；info --capture看结果。指南docs/lab-mapping.md。

真实8s采集lab-49teqzz3为80cloud/1601imu/6482odom，三路接收=发布=SQLite bag计数，零队列丢帧/错误；修复初版仅latest导致IMU丢帧后重新验证。带web/preview的8s采集lab-uektnxkd为80/1598/6371，同样计数一致；随后完整8秒离线回放replay-6sk4c176相同计数。切到最终按UID隔离的142域后2秒回放replay-uv7e7n2v为20/401/1619，零错。证据仅result统计在docs/experiments/lab-sensor-capture-20261126/，所有原始点云/录制在Git外。实际HTTP返回200和有效3344个float32 XYZ点，JS node --check通过；画布交互和RViz窗口待用户实际打开。265项全套unittest通过，diff --check通过。无新依赖/requirements/系统ROS变更、没有音频/运动/控制API，未提交推送。

下一步用户按指南采2–5min缓慢闭环；确认雷达到robot_center外参、腰部活动TF、odom来源/漂移和扫描高度，之后再搭累计建图/定位和受控高层速度桥。不许仅为跑SLAM塞identity TF或把当前单帧点云称为地图。用户若想直接操作，给python test/tools/navigation/lab.py live --record --web，按Enter；机器人桌面浏览器127.0.0.1:8765，异机SSH -N -L 8765:127.0.0.1:8765 fk@机器人IP，再浏览器打开本机8765。当前没有留任何采集/回放进程后台运行。

# 2026-11-26 g1-ros2导航避障第一阶段接入与本机检查

用户要求尝试只接maxwellrobotics/g1-ros2导航+避障，确认G1 EDU带雷达，地图定位不确定并要求先查本机。研究技能授权独立研究代理，报告docs/experiments/g1-ros2-navigation-sources-20261126.md，固定上游ace298393ec6cadc1f4a66e70a3311e1d2c4d7ff。main为Jazzy learned全身lowcmd，不能整套启动；导航原始3D点云避障，扫描用于定位，nav2.launch额外启动第二速度writer的base_approach，参数是仿真学习步态调参。Foxy/Jazzy可隔离共存，用户已纠正不能把不同发行版当障碍；上游ROS实际FastDDS，SDK独立Cyclone。无需强行升级/降级环境，当前只借现有Foxy验证接口。

新增GuideBot/navigation/{nav2,ros_nav2}.py，纯目标/结果适配与独立ROS侧action transport，成功才到点，失败不前进，去重/取消/旧结果隔离；TourSession支持navigator_factory注入并将回调入单消费者队列，默认ManualNavigator和CLI不变。controller导航阶段pause取消目标，resume重发。没有生产IPC sidecar或高层速度桥，没有接真Nav2、地图、雷达/定位，不能称真机导航避障完成。计划与明确边界docs/plans/navigation-integration.md。

test/integration/navigation/nav2_acceptance.py经GuideBot清理后的ROS子环境，在本机隔离域182、私有action名用真实ROS假服务器验证成功/拒绝/失败；无SDK、速度或运动，证据docs/experiments/g1-navigation-integration-20261126/action-acceptance.json。直接系统Python实验SIGBUS/SIGSEGV，GuideBot环境通过，不要再用混合系统Python/DDS环境。test/diagnostics/navigation/nav2_preflight.py默认只查包、--discover仅本机回环图元数据（不订阅数据、不发goal）。本机Nav2/AMCL/map_server/RPP0.4.7、SLAM2.4.1、pointcloud2scan2.0.0、/usr/local Livox SDK已装；ROS索引无livox_ros_driver2/fast_lio/RotationShim；domain0回环无所查点云/odom/map/tf。地图YAML内容筛查仅见/opt/ros/foxy/share/nav2_bringup/maps/turtlebot3_world.yaml示例地图。不能排除机器人PC1/其他ROS域/话题/路径上已有传感器或定位，雷达具体型号仍未知。

全部260项单元测试通过、diff --check通过。未安装依赖、替换ROS/requirements、采音播放、真实SDK/底盘或运动，未提交推送，保留现有工作区。下一步先核实真实雷达/IMU及odom/TF来源和机器人侧现存程序；有源则复用，无源再部署驱动/里程计/建图；生产Nav2 sidecar与唯一厂商高层速度桥后续实现。

# 2026-11-26 对话退化一致性审计（只读）

用户表示换女声仍差、conversation也失去以前效果，要求查历史一致性。报告docs/experiments/voice-regression-audit-20261126/README.md及evidence.json。选取历史realtime-1794918705004044576（6次client.VAD-interrupt）与最新foxy-anti0p7s（5候选、2backchannel、0确认）比较：preview模型名、经典女声、VAD4999/padding500/silence300、v1.2/ref0、AGC speed3/noise-50/margin24/ceiling-1、gate关闭、volume100均一致。当前localvqe/agc2 runtime与5816421字节相同；更早9ca92f6 LocalVQE仅路径/导入改动，参考和process算法相同。历史/当前模型路径文件sha256相同4856ecf5f522b23fb2bc5caeac81f323c0ef1c4c156a9c7d40a6adbe092ba9ce。当前AGC重放历史和本次AEC录音，各自与保存AGC轨逐样本一致。prompt与5816421 soul字节一致。没有历史动态库哈希或云端preview版本证据，不能声称环境绝对相同。

最新录音文件14–15秒raw -31.50dBFS/AEC -93.52/AGC -91.01，显著抑制在LocalVQE内，但未人工确定是否用户人声；历史11/17已有人工确认的误抑制，未彻底解决，不能把本轮归因导览改动。foxy-anti0p7s结果有ROS heartbeat/worker stop超时，ros.log同时记用户Ctrl+C，不能直接称运行期故障；1.16s callback_slow用observed_at回推为启动约1.85s，不是结尾写日志时发生，不能解释整轮漏打断。未修改阈值、增益、确认逻辑；全程离线无真音频/云/运动。下一步应先试听原始/AEC相同片段确认目标人声，再做单变量声学对照。

# 2026-11-26 导览离线音色对齐对话

用户要求尝试对话同款音色。确认StreamingSpeaker成功PlayStream后将实际16k PCM通过_speaker_reference送echo.add_reference；导览本地音频共用此路径，foxy-de02v6_r有3807个reference_frames。最近conversation实录foxy-egk39_cy session.voice=jingdiannvsheng；导览此前cixingnansheng。将user_config/tour/speech.json改为jingdiannvsheng，其余TTS设置不变；实际4次云TTS完成，新的bundle为87d1544fd0b3846720cfa714b908e13ac981dd70702e883622b6a56bc6b65acc，Git外保存。load_bundle完整摘要/WAV验证及再次dry-run缓存检查。未播放音频/启动机器人或修改确认逻辑。tour在线问答默认跟随bundle音色，除非显式--voice覆盖。不能称仅剩音色差异：播放分块和云端输出状态仍不同，打断改善需用户按Enter实机比较。

# 2026-11-26 导览改为云端确认后打断

用户明确要求与conversation一致。tour speech_started只登记候选轮次，保留当前output/answer和播放；speech_interrupted才清空旧输出、触发speaker.interrupt及旧云回复取消。session按item轮次校验、确认去重，忽略旧轮次/重复确认。候选不再清除当前回答超时。未经确认的response.created被discard，音频不下发；候选timeout/backchannel不停止或重播当前讲解。保留确认后的回答排空恢复和超时暂停。

新增真实适配器事件回归，先验证候选仍触发interrupt的失败，再修复通过；覆盖候选保持播放、确认停止、未确认commit/回答/timeout不影响讲解和正常推进。已有插话fixture增加确认事件。GuideBot环境unittest discover全部252项通过，git diff --check通过。未启动音频/运动/云调用，未提交推送。test/docs/tour-service.md已更新。离线讲解能否收到云端speech_interrupted尚需实机验收；按用户要求不以候选事件兜底。

# 2026-11-26 修复tour开始播放后首次ROS巡检立即退出

用户foxy-dm67cs8k在播放后0.13s被清理，result.errors=[]、tour.turn=0、无speech_started。根因是导览未创建管理器每次check_health必查的ipc/host.sock；原conversation通过ROSGestureService创建，但tour有意不启用手势而漏掉了生命周期端点。manager关闭会话，CLI再stop遇到锁忙，最终Session transition in progress覆盖原原因；server_vad只是speaker.interrupt默认清理标签，不是真插话。

修复新增runtime/host_lifecycle.py独立HostLifecycleEndpoint，带session/generation校验，接受heartbeat/event/无运动stop确认，拒绝execute/motion_status。VoiceWorker在tour session.start之前启动，正常/失败退出释放，不创建动作规划、MotionExecutor或SDK。现有worker watchdog和ROS检查保持。SessionManager按stage记录health异常，已retired fence的stop幂等；launcher只对stop的transition-in-progress有界重试，清理异常不覆盖primary错误。StreamingSpeaker.interrupt新增可选reason保持旧默认，tour显式tour_speech_started/tour_stop等原因。

先用tools/ros2/tour_lifecycle_acceptance.py真实本机ROS管理图＋FakeTourSession复现worker stopped/ROS stopping（无机器人音频/云/机器人DDS）；修复后独立内部域通过6次心跳、status和双stop，证据foxy-3b7qlm_7。--fail-host故意关闭端点仍正确fault并清理，7次先前心跳，foxy-9ddk01wu，日志host_heartbeat/ConnectionResetError明确。汇总docs/experiments/tour-voice-20261126/host-lifecycle-fix.json，test/docs/tour-service.md补说明与验收命令。

新增6项单测覆盖socket/fence/拒绝动作、端点先于语音启动/清理、启动失败清理、stop重试边界、主错误保留、退出非VAD原因；全250项测试通过、diff --check通过。未云调用、麦克风、扬声器、机器人DDS或运动；仅真实ROS内部回环DDS。未提交推送，保留用户其它工作区改动。请用户重跑python main.py --service tour并Enter实机验收。

# 2026-11-26 修复跨账户/tmp/cdds.LOG阻断音频SDK启动

用户tour启动日志foxy-in8tu9ry显示/tmp/cdds.LOG cannot open for writing，随后channel factory init error、Voice failed to become ready。已实证该文件kwx:kwx、0664，当前fk uid1002不可写；os.open(O_WRONLY|O_APPEND)复现PermissionError。共享SDK/opt/unitree_robotics/unitree_sdk2_python/unitree_sdk2py/core/channel_config.py的ChannelConfigHasInterface固定OutputFile=/tmp/cdds.LOG，channel.py直接将其交给Domain。当前环境无CYCLONEDDS_URI覆盖。

修复drivers/unitree_audio/runtime.py：load_audio_sdk导入channel后，仅在进程内将HasInterface和AutoDetermine中已有Tracing/OutputFile重定向至当前XDG_STATE_HOME或~/.local/state/guidebot/dds/cdds-UID-PID.log，独立目录mode0700；保留网卡占位符、域、日志级别与所有非日志配置。没有修改共享SDK磁盘文件、其他用户/tmp日志或全局权限；未真实DDS初始化、麦克风/扬声器/运动。

新增tests/test_audio_dds_logging.py两项。真实SDK调用路径以替身Domain/Participant隔离网络：修复前实际ChannelFactoryInitialize重现channel factory init error，修复后验证私有日志可写（含带&空格的XDG路径及UID/PID）；另测只改OutputFile、无Tracing自动配置不变、重复调用幂等。全244项离线测试通过，diff --check通过。test/docs/setup.md记录路径和原因。需用户重跑python main.py --service tour并自行Enter进行硬件验收；没有要求sudo/chmod/rm，未提交推送。

# 2026-11-26 双服务入口与导览语音版已实现

实现说明docs/tour-service.md，证据docs/experiments/tour-voice-20261126/validation.json。main.py新增--service conversation|tour；省略先选1/2，仍需Enter才授权音频，空行Enter停止。service与ROS原mode分离。runtime/services.py选择业务，VoiceWorker统一生命周期且新增受session/generation约束的tour控制RPC。tour拒绝gestures/backend/timestamps/sync-knowledge，不启动动作LLM/上肢/底盘；原conversation仍独立prompt/知识库。

GuideBot/task/guide/controller.py纯事件状态机，session.py单消费者队列适配现有Realtime，navigation.py人工到达，context.py可见上下文/精确口头暂停继续。讲解和问答同StreamingSpeaker/AEC参考。speech_started立即停止本地讲解，不依赖仅适用于云回复的speech_interrupted；忽略迟到确认避免停掉新回答。提交/回答轮次、响应ID、播放ID、导航task隔离旧事件并幂等。回答必须completed且真实有音频、播放排空后才能从未完成片段句首重播；生成完成不能当播放完成。长句切到max180字符，非字级。用户暂停保留暂停，未知输入/回答失败等待人工resume；断线沿用会话清理，需重启。当前点COMPLETED后仍可问答。问答中人工到达先记录，答完再讲新点。

GuideBot/task/guide/config新增prompt.md/context_template.md/speech.json，全部提示指令可见，原points.json用户point_0内容未改。后台当前上下文含当前点全文/已播片段/未完成片段与其它点名称，不含其他点全文或自由对话云知识库，跨点资料不足须如实回应。可见prompt与模板组成初始会话instructions及后续更新，后端不藏额外指令。新speech模块轻量复用现有Realtime（仅子类取消必需知识库约束）/共享输出，没复制采集/AEC线程。

test/tools/tour/prepare.py --dry-run不密钥/不联网/不写；实际命令按StepFun官方POST /v1/audio/speech合成，支持1000字符，默认stepaudio-3-tts/cixingnansheng/24000Hz单声道PCM16WAV。assets/registration按原文/模型/音色/参数/切分版本缓存，失败重试复用，完整成功且配置未变才原子发布；加载校验manifest/WAV摘要，改稿拒绝旧音频。资产Git外~/.local/share/guidebot/tours/{cache,bundles}/，无新依赖。SDK仍只有drained_estimated，无设备结束回执；ManualNavigator仅人工arrived POINT_ID [TASK_ID]，不自动假到达。终端status/pause/resume同样可用，空Enter退出。日志沿用ROS session目录，新增tour-events.jsonl/tour-checkpoint.json，检查点暂不跨进程自动恢复。

实际生成当前1点4片段，共30.48秒，缓存bundle81702dfe12eecc7389ecb727183815c2c7f3cbee8722eeda5c8734516bfff50e（Git外）。4次真实TTS请求，WAV验证成功；再次dry-run缓存4/to_generate0。另真实Realtime只发配置、不发音频，收到session.updated确认stepaudio-3-realtime-preview/cixingnansheng/server_vad，无retrieval。test/tools/guidebot_preflight.py新增--service tour并实测全通过（只导入ROS/SDK，初始化AEC/AGC，不DDS/音频）。官方资料链接docs/tour-service.md。未真机听感/ASR/插话/回声/排空时延/导航验收，不能把settings烟测称为完整交互验收。

全部242项离线测试通过（新增24项），git diff --check通过。未麦克风/扬声器/运动/依赖改动/提交推送，保留工作区此前改动。可直接conda activate GuideBot；python main.py --service tour，然后用户Enter测试。新环境先python test/tools/tour/prepare.py；语音交互用--service conversation。

# 2026-11-26 语音交互/导览双服务规划（尚未实现）

用户要求先规划目录和方案：入口选conversation或tour，各自读对应prompt；离线注册讲解点，用StepFun TTS提前生成音频；播放完导航下一点，讲解期间持续监听插话，回答完续讲。方案见docs/plans/voice-and-tour-services.md。只新增规划文档，未修改运行代码/user_config内容，尤其保留用户已修改的tour/points.json point_0讲解词；未API/TTS/音频/硬件/依赖/提交推送。

提议main --service两类业务，保留Enter授权与原资源mode；tour新增可见prompt/context_template/speech配置。GuideBot/task/guide状态机与注册/资产/导航适配，speech共享监听/TTS/播放仲裁。生成资产Git外版本缓存。主流程READY/NARRATING/NAVIGATING等与LISTENING/INTERRUPT_PENDING/ANSWERING交互状态分离。首版ManualNavigator只人工确认到达，不运动、不定时伪造到达。句子为恢复粒度，候选人声暂停，正式插话问答，最新回答排空后从未完句首续讲；明确暂停不自动恢复。旧事件generation隔离。

关键现状：stepfun当前speech_interrupted处理绑定云回复，不能假定本地音频也有同样确认事件，需要云事件/转写验证与候选暂停回退；所有播放必须同通道提供AEC参考。SDK只有drained_estimated，无可靠物理排空回执，response.done不能当播完；真实导航接入前需验证排空或人工放行。StepFun TTS官方端点/型号/音色/限制此次未查证，实施前核实。离线仅指预生成讲解音频，Realtime插话问答仍需联网。文档规划不运行测试。

# 2026-11-26 动作prompt全部可见，后台仅追加动作库

用户纠正：除文末动作库外，模型prompt全部必须可见。GuideBot/actions/prompts/prompt.md现在包含JSON根/动作/引用字段、上限与类型、空输出、非空结构示例、全部选择与引用规则、语义示例，文末为注册动作库标题。semantic.instructions仅read_prompt + 换行 + 注册动作语义JSON，不再有隐藏协议。local_instructions改为同一构造函数；原本地隐藏few-shot分支删除，其额外接待/引用检查原则移到可见文件，例子统一使用现有公开语义示例。DeepSeek与本地Qwen现在共享可见prompt，未做模型效果或时延评估。SDK response_format/schema仍为传输解码参数，输出校验代码保留。

README说明已更新。test_user_config新增精确断言：最终system内容除最后一行可解析的注册表外，逐字等于用户prompt；local与DeepSeek一致，自定义prompt也无隐藏追加指令。全部218项离线测试通过，更新断言后3项配置测试通过，diff --check通过。没有API/硬件/音频/依赖/提交推送。重启后生效。

# 2026-11-26 用户配置按三类子目录分组；动作prompt增加示例

最新入口：developer/conversation/prompt.md与knowledge/（对话）；GuideBot/actions/prompts/prompt.md（动作选择）；GuideBot/task/guide/config/points.json（仅导览架构）。所有运行加载、CLI默认知识路径、README/setup和测试均更新。知识manifest读取优先新目录，再兼容此前user_config/knowledge，最后GuideBot/agent/knowledge，保留原云store与文件状态。无云端调用或个人状态写入。

用户动作prompt新增6例：欢迎、左侧展示、邀请跟随、第二次重复引用、普通事实不选、否定不选。正例以语义名称+begin/finish_by引用说明，不公开注册动作ID/动作库，最终ID由模型依据后台追加的注册表选择；无需新示例替换机制。后台JSON契约和注册动作自动拼接保持不变。导览仍无运行逻辑。全部218项离线测试通过，无硬件/音频/依赖/提交推送。

# 2026-11-26 用户配置统一到 developer/

按用户要求移除GuideBot/agent，把原soul.md原样迁移为根目录user_config/conversation_prompt.md，三份知识文档原样移至user_config/knowledge/。新增action_prompt.md（只含语义选择与文本对齐原则，不含具体动作ID/清单）；后台semantic.instructions读取文件，再追加内部JSON协议及实时Catalog注册动作语义表。SemanticPlanner创建时读入，DeepSeek SSE与local_qwen两路径均使用；旧时间戳、队列、安全执行逻辑不改。新增GuideBot/user_config.py统一绝对路径，conversation/session/stepfun/knowledge加载入口改新目录与read_conversation_prompt名称。修改后重启生效。

知识库同步状态原以目录hash索引。_read_manifest仅对默认新知识目录兼容读取旧目录manifest，保留vector store/files/pending/retired状态；load不写不上传，显式sync在新目录状态下保存，已存在新manifest优先。个人凭据/状态未修改，无云端同步。知识库仍显式python -m GuideBot.conversation.knowledge同步，Enter手动音频边界不改。

GuideBot/task/guide/config.json仅预留schema_version与points[{id,name,script}]，示例明确标识，未增加任何导览解析/导航/播放逻辑，文件不在知识目录不会上传。developer/README.md提供编辑/同步/生效说明，README与setup更新新路径。archive与历史实验文档保持历史。

新增test_user_config验证用户prompt实际加载、动态注册表后台拼接、公开文件不含注册动作ID、迁移状态复用与新状态优先。原知识库/启动失败mock随函数改名。全部218项离线测试通过，git diff --check通过；四份迁移原文件字节与HEAD一致。未模型API/音频/机器人/安装/提交推送，保留原工作区其他改动。

# 2026-11-26 DeepSeek SSE逐动作解析入队

用户要求改成流式回复、流式解析入队。SemanticPlanner DeepSeek请求stream=true，持久Session不变；按SSE事件边界解析delta.content，复用ActionStream提取完整对象，每个对象validate_output通过后回调。流最终必须stop、[DONE]与完整严格JSON均有效；取消、字节131072/文本32768上限、异常结束与总超时仍检查。local_qwen保留原完整JSON路径。

GestureService新增semantic_action事件，原文引用bind、配额/去重后立即pending_intents，按原时间戳/播放起点与绝对S/E执行；in_flight直到semantic_result才清除，串行HTTP不变。最终streamed结果不重复入队；失败撤销同request_id尚未执行的pending与waiting/scheduled jobs，已开始动作仍按原截止结束，不承诺撤回已执行动作。过期/取消事件不能复活动作。新增first_action_seconds为客户端完整首对象到达并校验耗时（非首token）。

新增tests/test_semantic_streaming.py覆盖字节拆分/UTF8/半对象不投递、完整首对象在下一网络片段前回调、异常终止/模式校验、取消、service入队/去重/请求失败清理、worker事件顺序。原云端mock改SSE，local测试未改。历史benchmark_deepseek_latency.py仅支持旧非SSE分段归因，已明确停用并指向probe_deepseek_sse_latency.py，避免流式计时误报。旧报告数字为历史非流式证据，不当本次新时延。

未真实API/效果测试、音频/硬件/依赖变更/提交推送。手动Enter启动约束不变。重启应用后使用新协议。

# 2026-11-26 默认恢复DeepSeek API；持久连接；仅测时延与解码链路

用户要求回DeepSeek、仅平均时延不测效果，并解释流式/下游。已恢复provider.py默认deepseek，config示例/README/setup同步；本账户配置未显式覆盖provider，加载后实际deepseek且key存在，无个人文件/凭据修改。SemanticPlanner默认两provider均拥有持久requests.Session，新增close仅关自有会话；GestureService.close收尾。外注Session不擅自关闭。语音仍StepFun，时间戳GPU不改，默认DeepSeek不会启动Qwen。手动Enter边界不变，未音频/真机/依赖变更/提交推送。

报告docs/experiments/deepseek-latency-and-decoding-20261126/README.md、metrics.json、production-system.txt、source-manifest.json；原始~/.local/state/guidebot/deepseek-latency-20261126。72次成功收费时延调用：旧方式24、新持久24+追加默认验证8、SSE诊断16，无金标/效果评分。请求deepseek-chat，响应实际deepseek-flash。旧默认每次requests模块post会新会话，mean1.184s；持久24mean0.907，追加默认8mean0.999；合并采用路径32mean0.930s，28复用mean0.868，4新连接mean1.366。非空24mean0.976，空8mean0.791，平均30.56输出token。新连接均轮首文本输出39token vs复用29.36，冷暖差不能当纯握手成本，顺序/服务波动也非严格因果。

32次均值分段ms：DNS42.300、TCP建立与socket配置3.872、TLS/证书5.309、其余准备发送等完整响应头175.496、响应头至body完702.449、外封套JSON0.194、动作JSON0.057、契约校验0.039、UTF8等剩余0.102=929.818。56非流式响应无Server-Timing，不能分离纯推理/排队/网络传输；不能把702ms叫纯推理。DNS/TCP/TLS仅建连不等于全部网络时间。SSE16诊断首非空内容delta均880.160ms、首到末237.665、完成1118.710，均含传输/等待；未改生产为SSE，也不能用非同期数据断言SSE必慢。

当前生产：StepFun transcript.delta流式→至少10字母/数字/汉字最早标点分段→串行一实际LLM请求(system+本段，无时钟/units/history)→API请求stream=false，但requests传输stream=True/iter_content4096→完整body UTF8→strict_json外封套→finish_reason stop→content第二次strict_json+validate_output→semantic_result队列→原文引用occurrence本地bind→pending_intents等播放起点和时间戳→S/E为两引用首字start，finish_by首字前已完成→Scheduler原E不可延后/新动作制动抢占→ROS ExecuteGesture→MotionExecutor/原生轨迹。旧Planner.plan/ActionStream虽有SSE，当前SemanticPlanner不走旧路径。短于10尾段不单发，未完整校验JSON不下游。用户可重启main，必要时命令前GUIDEBOT_PLANNER_PROVIDER=deepseek覆盖旧终端变量。

新增benchmark_deepseek_latency.py scoped hooks实际requests/urllib3 DNS/create_connection/TLS/发送/JSON/校验；current模式显式注requests模块重现旧路径、keepalive注Session、production测新默认；不记录key/请求头/服务错误正文。新增probe_deepseek_sse_latency.py只诊断不下发。4新回归+全部210项代码测试通过，diff --check通过；模型没有效果测试。

注：红测试首次修正provider后，旧模块路径曾用测试专用无效key发出1个HTTP请求，被401拒绝（不在72次成功调用中）。已把单测改成先断言Session工厂并硬阻断requests.post，之后无此网络泄漏。没有真实key/用户对话泄露。后续软件测试应坚持mock网络。

# 2026-11-26 Qwen3-0.6B+保守解码对照完成：更快但不替换生产

用户要求试保守方案换成Qwen3-0.6B效果。官方Q8_0下载至~/.local/share/guidebot/models/qwen3-0.6b，固定Modelscope Qwen/Qwen3-0.6B-GGUF revision32d6327dd2a5b42f7ce0fe5e6b6f25346b0ee8f9，SHA9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031，许可证也验证。沿用原生CUDA llama.cpp，未变依赖/唯一requirements.txt/生产模型/个人配置，未音频/机器人/API/提交推送。报告docs/experiments/qwen06-conservative-20261126/README.md，metrics.json、within-qwen06.json、failure-examples.json、源码/模型来源hash同目录；原始证据~/.local/state/guidebot/qwen06-20261126。共466计分请求，另预热/固定128token探针。

实际生产32文本：1.7B保守42.69token/s、非空1.018s、24/32、正例空8/16；0.6B保守68.98token/s、0.730s、20/32、正例空12/16。负例均0/16非空。双方正确4条同文本实际中位0.904→0.730s（-19.2%），不能拿不同非空集合的1.018→0.730直接当公平收益。新增漏选seed006跟随、013/014右展示、018中央展示；另2条引用变化。0.6B关闭推测同20/32、12空，70.30token/s、0.717s，32条输出逐条相同。保守生产日志累计#gen drafts=0/#acc drafts=0，所以此生产负载没有推测加速，不可把小模型收益归于保守方案。

冻结full12假动作96文本：1.7B保守82/96、48.51token/s、1.077s、正例空3/48、负例非空11/48；0.6B保守46/96、91.42token/s、0.664s、正例空0、负例非空43/48、6/91非空引用不可绑定。共同正确38正例中快38.9%，40新增机械失败/4修好；机械分数非独立锚点质量。0.6B关闭推测同46/96、43负非空，67.69token/s、0.860s；开启后动作集合/通过判定不变，8引用改变。此长实验提示可从simple获益，但原模型语义差才是主要限制，不能推广所有0.6B任务。

固定128-token探针0.6B保守183.99token/s、1.7B58.21；该探针忽略EOS/无schema、重复内容大量接受，困难首例仅104.51，不能当生产速度（生产68.98）。困难16条1.7B10/16、0.6B8/16；重复引用仍错。最终无下载9次烟测1.7B1.085s/9通过，0.6B0.684s/6通过，不可把6/9说成验收通过。负例非空是模型误选，不是真机动作次数。

新增实验configs qwen06/qwen06-ngram；生产测速运行器CaptureSession复制原有流式transport片段，在analyze返回后解析usage/timings，不改生产SemanticPlanner。汇总器新增--baseline参考组。顺便修正旧提速报告计时文字：SemanticPlanner.total_seconds含HTTP封套解析，不含之后动作JSON校验。20项相关/全部206测试通过，diff --check通过，所有自有服务退出。0.6B CUDA模型buffer604.15MiB vs1.7B1743.77，4K f16 KV均448MiB。下载时跑1.7参考，结束后烟测控制漂移；未并发GPU时间戳或现场音频，不承诺动作截止命中。建议保留1.7B，当前默认推测仍off，用户未要求永久启用。

# 2026-11-26 本地Qwen提速实验完成；可选推测解码，默认off

用户要求尝试各种方法加快本地Qwen。已比较19种配置（含基线），完成1146次计分文本请求，另有预热/固定128token吞吐/2次实际启动检查。报告docs/experiments/qwen-speed-20261126/README.md、metrics.json、model-sources.json；原始证据~/.local/state/guidebot/qwen-speed-20261126。没有云API/音频/机器人/个人配置修改/依赖变更/提交推送。requirements.txt保持唯一且不变。

实际SemanticPlanner生产32文本：原配置非空中位1.138s，ngram-simple(8/16)1.037s（-8.9%），ngram-map-k(4/16/min_hits1)0.787s（-30.9%），三者动作和引用逐条相同，均24/32、正例空8/16、负例误触发0/16，未修复语义漏选。只有8条非空，不是线上p95。首次请求1.926/1.642/1.469s，均不含模型加载。

冻结12假动作/full提示96条：Q8 baseline82/96、simple82/96、map82/96，正例空均3、负误触发均11；非空1.507/1.079/0.833s，固定128token吞吐33.89/57.09/70.25token/s。双方正确45正例中提速28.2%/44.5%。注意mechanical只动作集合+现有bind，不是语义锚点质量：map四条引用变化，其中probe002 finish变“以后”、probe005变“到此告一段落”，均提前至目标前；因此最快方案不默认启用。simple两条引用变化，一条既有负例误触发、另一条目标短语扩展，未见新增正例引用退化但非独立盲评。困难16条三者均10/16，原有seed049历史引用/seed050错误前导仍存在，不能称重复次数通过。

其他方法：FA默认auto已on，显式on无收益，off更慢；线程1/2/8、ctx2304、去schema、max128均无收益；q8KV因当前编译缺q8-q8 FA kernel转f16而慢，不代表完整内核必慢。Q4完整79/96，正例空14（原3），同非空仅快8.6%；Q5/Q6筛查都21/24且慢于Q8。紧凑五元素数组保留双引用/次数，输出50→21tokens、约0.666s，但77/96，未改生产协议。第三方bartowski Q4/Q5/Q6固定revision+公开SHA验证存Git外，未从Q8二次量化。原生quantize工具已编译，未执行量化。

新增GUIDEBOT_QWEN_SPECULATION=off|ngram-simple|ngram-map-k，PlannerServer固定参数、拒绝未知值，默认off，config示例/test/docs/setup说明回退与已有服务不会自动重启。未替用户启用。真实owned server两模式启动/非空输出/清理通过。新增5项开关测试、全部206项测试通过，diff --check通过。初始9次烟测1.522s/目标1.1检查exit2；最终simple9/9、中位1.094s/exit0，单次最大1.142，不是每次<1.1承诺。

系统原为MAXN，未动全局功耗/时钟/驱动，无法声称锁频。部分测量时模型下载约4MB/s，完成后24条复测baseline1.510/simple1.008/map0.787、均22/24，收益复现。未并发GPU时间戳或现场播放，不能声称动作截止成功率。所有服务自有进程已清理；SDK/模型在Git外，运行依然手动Enter。当前用户可按报告选择模式，默认生产与prompt保持原样。

# 2026-11-26 生产/实验prompt与输入输出已导出索引

用户询问全部prompt、输入、期待输出和文件对应。已按当前代码生成docs/experiments/planner-input-reference-20261126/README.md及两个生产完整system/HTTP body示例、对比full system、全部112实际user消息、合法生产输出例子、hash manifest。没有推理/API/音频/机器人调用或生产代码修改。输入文件source_case_id只是审计索引未发送。客户端system初始化拼好，但每次HTTP仍发system+当前机器人播报片段；无历史/时钟/时间戳/unit_id。当前Qwen生产10例，DeepSeek生产基础无附加例，实验full12类24例未替换生产。旧gesture/prompt.md与assets/motion/conversation-few-shots.json不被SemanticPlanner.analyze读取。完整源码行号在README。生产允许非空单字、范围重叠但起点先后，实验full另要求2字符/不重叠。输出示例已真实bind验证，diff --check通过。

# 2026-11-26 请求计时口径澄清：本地主要慢在生成

用户询问请求耗时和本地为何慢于API。已核对两个实验运行器：monotonic在POST前开始，完整响应解析+本地评分/bind后结束，因此之前“请求耗时”准确应叫客户端端到端（含评测）；不含服务启动/模型加载/日志写盘/语音时序。仅分析现有日志，无新增API/推理或线上变更。详见docs/experiments/qwen-vs-deepseek-20261126/timing-explanation.md，README已补口径链接。

代表probe_013总1521.970ms=prompt46.918+predicted1454.201+其余未单独归因20.851ms；约95.5%在输出生成，50token，服务端33.695token/s。非空本地生成中位约34token/s；日志29/29层GPU/Orin，模型buffer1743.77MiB/KV448MiB。API非空输出也中位50token、端到端0.769s，有效输出速率中位64.34token/s（含网络，不能当纯解码速度）。双方均前缀缓存；不能将其余21ms全部称HTTP，不能虚构API网络/排队/GPU分解。没有做GPU内核profile，解释限于已测生成阶段耗时。

# 2026-11-26 同文本DeepSeek API对照完成，线上仍local_qwen

用户要求比较Qwen最佳表现与DeepSeek API。结果docs/experiments/qwen-vs-deepseek-20261126/README.md，metrics.json及paired-failures.md同目录；原始证据~/.local/state/guidebot/qwen-vs-deepseek-20261126。已新增112次API调用（原主48+新48+挑战16），96次本地JSON object对照及96次最佳schema配置同阶段重跑，共304次。API请求deepseek-chat，112次返回model均为deepseek-flash，不能称固定旧版V3。云端默认推理模式未显式设thinking，保持既有接口用法。

共同12假动作/full固定提示/temperature0/max384/同96文本：DeepSeek动作集合+现有bind通过94/96，Qwen82/96；正例动作召回48/48 vs45/48，正例空0 vs3；负例误触发1/48 vs11/48；非空请求中位0.769 vs1.521秒，全部请求p95 1.134 vs1.679秒。两边非空请求引用均可绑定，差距主要在动作语义。共同JSON object模式Qwen仍82/96，不能用schema差异解释全部差距。配对13条仅DS过、1条仅Qwen过、1条都失败、81条都过；仍合成开发集/单助手标签/非独立锚点复核，不当作真机成功率。

同此前12难例：DS11/12、中位0.630秒；Qwen thinking历史10/12、中位14.172秒；Qwen非thinking同批重跑7/12、中位1.431秒。thinking未重测，预算1024相对API384，不作纯思考因果比较。DS主集两错：seed018多加接待、seed047无明确重说仍选重听（Qwen亦错）。DS挑战14/16，seed056无前导仍排同起点、seed060返4动作且欢迎引用同起点，数量/绑定校验仍需保留。

新增云端运行器evaluate_deepseek_semantics.py与compare_deepseek_qwen.py；本地实验CLI新增--response-format json_object对照开关，默认schema未变；评分修复未知ID不能当空（9测试通过）。未改生产provider/prompt/协议或依赖，未音频/机器人/提交推送。API密钥只读取Git外配置，不记录头和错误正文；本轮API计费调用属于用户明确比较授权。若后续要切换线上，需用真实catalog和生产链路验证，不能把假动作共同提示的97.9%直接宣传为生产质量。

# 2026-11-26 Qwen语义首轮开发实验已完成，线上未改

用户接受实验方案后，已用12种虚构动作、112条不同合成开发/挑战文本完成1534次本机调用。结果docs/experiments/qwen-eval-results-20261125/README.md，全部指标/失败/挑战同目录；原始证据~/.local/state/guidebot/qwen-eval-20261125，统一评分analysis子目录。是假动作文本实验，没有录放音/真机/依赖变更/提交推送，未修改线上提示或协议。

主48条24正24负：按动作集合+现有semantic.bind，平铺无例28/48；结构化/短键无例全部空24/48；6类正反例37/48；全12类正反例43/48，召回91.7%但负例误触发3/24；强化边界41/48，误触发1/24但召回75%。新48条full39/48、误触发8/24；guarded38/48、召回66.7%。官方非thinking采样3seed未改善选择。两阶段实际串行最终绑定36/48，无可靠优势。当前生产提示参考32条共享语义，正例仅8/16非空正确，负例0/16误触发，确认保守漏选但不等于现场新故障复现。

thinking在选定12困难开发文本上（额外1024token、0.6/0.95/20/0）从同12条非thinking7/12提升到10/12，仍2/6负例误触发，中位14.17秒/最大28.79秒，全部正常结束无截断，不可当实时方案或全量质量保证。所有分数是动作集合+引用绑定的机械上限，未独立复核语义锚点自然性；没有完成480正式样本/验证/封存、grammar三臂、分段质量或时序回放。标签仅同一助手复核，不能声称独立盲测。8个评分回归测试通过。

重要：早期进度/原日志mechanical_pass使用更严格“至少2字符/引用不重叠”规则；最终另加production_binding_pass采用现有bind，允许单字/范围重叠但起点严格先后。两阶段原值曾额外惩罚中间错误，最终用允许第二步纠正的统一重评分。不要混用25/35/40等严格分数与28/37/41现有绑定分数。新增tools/experiments运行器/评分/报告脚本和tests/test_qwen_experiment_scoring.py；假catalog只在评分只读对象里，绝不接入资产。

# 2026-11-25 Qwen能力实验仅完成设计，尚未运行

用户要求“更多回复文本+假动作，找让Qwen符合要求的方式，先设计实验”。已写docs/experiments/qwen-eval-design-20261125/plan.md，准备12项离线虚构动作（8熟悉语义+4新规则）、3套不透明ID映射、64条可见开发种子及samples.md预览；JSON/引用存在/顺序检查通过，但语义金标仍是待复核草案。正式建议120家族×4变体=480条，开发/验证/封存按72/24/24家族分，封存未生成；旧线上和调提示样本只做开发回归。

实验先拆“只选动作/给定正确动作只定位/联合输出”，再分因素比较提示组织、平衡正反例、短字段JSON、两阶段，之后才比较grammar、官方采样起点、thinking诊断。必须分别报正例召回、负例误触发、精确引用及联合通过，杜绝全空/格式正确刷分；全回复与现行10字标点分段单独对照。假动作不注册真实资产、不编轨迹预算。候选筛选门槛均为提议，不是已达成结果。

research技能要求的资料代理已完成docs/experiments/qwen-eval-design-sources-20261125.md，核对固定llama.cpp与官方模型卡，确认非thinking0.7/0.8/20/0、thinking0.6/0.95/20/0只是候选，官方不建议thinking greedy；cache可能有非确定性。当前生产仍temp0/no-thinking。此轮无模型调用、服务/音频/机器人启动、生产修改、依赖变更或推送。下一步根据用户对设计的反馈开展文本实验，不能把64草案或门槛写成模型测量结果。

# 2026-11-25 Qwen现场无动作已定位并修复邀请帮助漏选

最新robot会话foxy-egk39_cy两回复7请求全actions=[]，并非时间戳/预算拒绝；neutral原生执行成功。原样真实模型重放7段仍全空，最小“请问有什么可以帮您的？”在新增--require-action greet_open验收下先红。local_instructions补明确接待/主动邀请帮助→greet_open规则及2固定例子后转绿；未改DeepSeek、分段、时间戳、截止或运动安全预算。

原7段重放现在第一回复末段得到greet_open（请问→帮您），其余6段仍空，不强制每段动作。用原播放起点/逐次时间戳+新实测模型耗时保守串行回放，生成窗口3.45–5.07s，MotionExecutor模拟预算accepted=true。不是新真机动作验收。额外邀请帮助/左展示/事实/假设4类×3轮符合预期且12/12引用合法；192主Python测试通过。证据~/.local/state/guidebot/qwen-no-actions-20261125；详见docs/experiments/qwen-no-actions-20261125.md。必须重启main再由用户Enter，本轮无录放音/真机/依赖变更/提交推送。

注意原gesture.jsonl多进程混写/重复，诊断请求计数应使用完整events.jsonl；日志缺陷尚未改，不是这次全空的原因。Qwen仍可能对其他文本漏选/误选，不能把本次12例扩大成质量保证。

# 2026-11-25 Qwen3-1.7B已部署切换；普通完整前缀保持，模型语义质量仍有缺陷

用户授权切换本地Qwen3-1.7B。现默认GUIDEBOT_PLANNER_PROVIDER=local_qwen，原生llama.cpp固定5bd90fa/Q8_0官方SHA校验；CUDA11.4/sm87实构成功，mmq-few.cu:560 constexpr lambda需一行等价条件补丁，随tools/deployment/setup_qwen.py保存。实际29/29层GPU、KV448MiB。SDK/模型/构建工具都在用户数据目录外置；没有PyTorch/Transformers规划推理，也没改Python依赖或唯一requirements.txt。时间戳仍普通window120完整前缀，不启用滑窗/标点窗。

SemanticPlanner增加本地JSON Schema/no-thinking/cache_prompt/无云key与代理；小模型需固定正反例instruct，原DeepSeek instruct保持。原提示仅3/18精确引用合法，固定例子后18/18及额外8/8格式/引用合法，但不能说语义全过：欢迎/等待/请求重说会漏选、元指令误选request_repeat、历史叙述额外emphasize_once。非空输出中位1.069秒、最大2.090秒；空输出0.212秒。仅有限文本样本，不是质量/线上p95保证。

PlannerServer会在动作模式Enter前准备服务，退出只清理自有进程，复用别名匹配服务不擅自停止。无CPU/付费云自动回退。所有DeepSeek key旧gate（包括conversation.prepare）已按provider改。真实thinking模板/取消丢弃/下一请求/清理通过；取消仍等非SSE请求返回，实测1.735秒，不能声称立即中断GPU。GPU时间戳45.48s完整前缀在Qwen空闲/生成时1.672/1.880s；本次两模型驻留后可用内存约3.26GiB。保留现有动作期限/物理预算，未承诺都能及时动作。

192主测试、ROS原生offline fixture回归、main模拟待机EOF拒绝激活和清理、安装脚本复跑通过。没有手动Enter、云端语音、采音/播放/实际运动，没有提交推送。详见docs/experiments/qwen3-local-deployment-20261125.md；证据~/.local/state/guidebot/qwen3-20261125、~/.cache/guidebot/qwen3，待机foxy-rl6h5yu3，ROS fixture foxy-uzx11olq。人工仍用python main.py --gesture-backend simulated/unitree，用户Enter才启动。下一步看用户实际效果，不要把26次合法JSON/引用当作26次正确动作。

# 2026-11-25 标点窗实验：一条通过、一条未过，生产仍完整前缀

用户提出从上一个标点前末字end开始后续对齐。新增默认关闭的punctuation_window实验选项，使用已完成区间的标点边界、保留历史、无后文等待、忽略小数点，局部final不冒充全段修复。生产ALIGNMENT_OPTIONS未切换，仍从头重算。

两样本真实GPU匹配逻辑时钟实验：45.48秒197单元，标点窗计算中位0.148秒，起点差p95/最大160/480ms，未过100/300ms标准；本次精确delta102单元，中位0.142秒，p95/最大80/190ms，通过。均无告警。另真实spawn本次回放102/102、零告警、中位0.155秒；与捕获模型意图组合检查present_center通过，invite_follow仍预算拒绝。185主测试通过，未API/录放音/真机/依赖变更/推送。详见docs/experiments/punctuation-window-20261125.md，证据~/.local/state/guidebot/punctuation-window-20261125。

用户上条询问0.9秒、入场过渡与余量的定义，精确源码位置也已写入本报告：metadata/invite_follow.json keyframe_times[0,300,600,900]/nominal900；catalog.py统一minimum_transition0.5和overhead0.65；motion_executor.py扣650ms；sequence_library.hpp:224到首帧（非回neutral），:186可能插入500ms实测/指令协调。当前只做时间戳实验，未擅自改变运动入口策略。

# 2026-11-25 5/10/15/20秒对照均未通过，已按用户要求恢复完整前缀

真实GPU离线匹配对照两条录音（45.48秒197单元、foxy-ssafsaib本次102单元精确delta），滑窗5/10/15/20秒全部未达预先设定p95<=100ms/max<=300ms等门槛。长录音p95差分别2.916/1.895/2.432/1.852秒；本次0.940/0.620/0.240/0.270秒，参考为同模型完整音频final而非真人标注。实验为历史到达+实测推理耗时的逻辑时钟合并回放，不含IPC。完整数表/方法/限制见docs/experiments/window-comparison-20261125.md，复现tools/timestamps/compare_sliding_windows.py。

动作生产ALIGNMENT_OPTIONS已恢复window120/step0.5/tail0.1/resync0/final_repair=true，strict_window/cursor_from_starts不启用；每次从头重算已收到前缀、final全段修复。保留GPU预热和对齐修订后本地意图重排（E不延后）及0.5上层准入。183测试通过，恢复后真实spawn精确回放102/102、无告警，新时间戳+捕获语义意图模拟执行present_center通过。证据~/.local/state/guidebot/window-comparison-20261125/{comparison.json,restored-worker,restored-actions.json}。

向用户明确：0.5只改了上层准入，执行层invite_follow仍0.9录制核心+0.5最低切换+0.65协调/IPC预留=2.05秒。0.65是保守软件余量，不可笼统称物理极限；但0.64～0.66秒窗口连0.9核心都容不下，未擅自删安全检查/压缩核心/延长截止。未云API/录放音/真机/依赖变更，未提交推送，人工仍重启后Enter。下方“当前启用5秒”的叙述是上一轮历史，已被本节替代。

# 2026-11-25 对齐修订丢动作已修复；按用户确认启用最新5秒滑窗（精度有明显代价）

foxy-ssafsaib第二条长回复present_center窗口2.36秒/API0.785秒，但起点4.23→4.35时旧逻辑永久取消job。现将未下发job恢复成本地意图重排，E只保持/收紧、不延后，撤回等待/过期丢弃、committed不改。现场模式回归先红后绿；真实ROS原生offline修订/原截止/完成通过foxy-w7672qfu，183主测试通过。

用户明确5秒指最新音频向前回看5秒。动作生产配置window5+strict_window+cursor_from_starts，step0.5、tail0.1，无全段回退。final也只尾窗，full_repair=false/provisional=true，历史时间戳保留；无可用窗口内文字锚点时cursor_lost不猜测。45.48秒197单元/本次精确delta102单元回放，推理窗口均<=5秒、普通更新约0.15～0.27/0.11～0.24秒，4/1次区间合并冲突警告；均完成全覆盖。

重要：5秒滑窗相对同模型全段参考明显漂移，中位差历史1.072秒/本次0.530秒，最大3.34/1.37秒，不是人工真值但不可声称精确。已向用户明确这一代价，不得用首次及时/全覆盖掩盖。捕获模型意图+新滑窗组合回放present_center通过轨迹预算；invite_follow约0.66秒仍被真实预算拒绝。详见docs/experiments/rolling-five-and-replan-20261125.md，证据~/.local/state/guidebot/rolling-five-20261125。未云API/录放音/真机，未改播放策略，未提交推送。下方完整前缀的当前描述均为此前历史。

# 2026-11-25 窗口准入统一0.5秒与流式时效审计

Catalog对所有动作minimum_remaining_s统一0.5秒，语义本地准入允许>=0.5秒窗口；新增minimum_execution_s保留真实核心+最低切换+0.65秒余量，MotionExecutor安全复核不放松。这不是承诺所有动作能0.5秒完成，未强行缩短录制核心/原生安全过渡。179主测试和真实ROS原生offline截止/抢占回归通过（foxy-xjteofdc）。当前未提交推送。

当前时间戳为每新增0.5秒音频/文本更新触发的完整前缀重算，120秒window、0.1秒尾部、count_offset=-1，起点与完整区间分开发，final修复可修订。热态现场后三条63/63单元发音前可用、56/63提前>=0.5秒。当前生产配置GPU预热离线回放45.48秒：195/197发音前可用、191/197提前>=0.5秒；但仅170/197首次起点与final差<=100ms。旧长录音缺逐字delta，按完整文本日志时刻回放，不能作为当前逐字流精确验收。长前缀普通更新从0.133增到1.793秒，不能承诺固定0.5秒结果更新。依据是估计播放和模型final而非人工声学真值；未云端/录放音/真机。

详见docs/experiments/action-window-and-stream-timing-20261125.md；审计tools/timestamps/audit_publication_timing.py，回放增加--production，证据~/.local/state/guidebot/timestamp-window-audit-20261125。多数单元初始及时有样本支持，提前0.5秒且准确稳定的普遍保证无证据；未擅改播放缓冲。

# 2026-11-25 时间戳首次流式调用GPU冷启动已修复

现场CUDA首段0.591秒计算2.272秒，离线同输入复现1.727秒→后续0.096秒；独立CUDA同步探针定位预测器cif_conv1d首次1.229秒（后续0.0013秒）及BLSTM初始化。旧整段报告是预热后计时，不能与首段冷启动直接比。新增CUDA合成预热（流式估计+final）并等待完成，worker成功后才发alignment.ready，失败不就绪。约1.4秒开销移到会话启动准备；不录放音、不改依赖/音频缓冲/对齐策略/LLM。

真实spawn worker首段计算0.0976秒、入队至结果0.1001秒；177主测试通过。五组长音频边界与旧GPU报告全同，45.48秒本轮热态1.112秒。实施、复现与限制见docs/experiments/timestamp-stream-start-20261125.md，原始证据~/.local/state/guidebot/timestamp-stream-start-20261125。尚未提交推送；实际现场需重启并手动Enter。DeepSeek晚到和动作窗口过短仍是独立问题，未承诺本修复必然产生动作。

# 2026-11-25 新语义协议已实施，继续使用 DeepSeek API

生产 GestureNode/GestureService 已使用 SemanticPlanner：固定 instruct + 原文段，最早标点且至少10字，单个实际请求串行、不重发累计原文；LLM只返回动作和精确引用，本地映射时间戳并生成固定S/E。自动启用动作所需GPU时间戳，保留原截止时间、最低预算、制动抢占、0.3rad、倾听neutral和手动Enter。没有部署Qwen或改依赖。实现、人工命令、行为差异与证据见 test/experiments/reports/semantic-action-implementation-20261125.md。

175项主Python测试、38项运动测试、真实ROS→原生offline新协议验收与原截止/抢占验收通过；未调用API、音频或真机。实际模型质量和延迟待用户手动验收。当前修改未提交推送；下方“仅草案、未实现”是此前历史状态，已被本节替代。

# 2026-11-25 语义LLM与本地时序规划分离：协议草案

用户确认：LLM仅选择动作并引用原文，本地映射时间戳再交规划器；不把playback_elapsed_s传模型。已按用户“标点+至少10字、单请求串行、新段不重发累计全文”写docs/experiments/semantic-action-protocol-plan-20261125.md及semantic-action-output-v1.schema.json。建议LLM输入固定system+原文字符串，输出action/begin/finish_by原文引用（occurrence从1开始），finish_by定义为所引首字开始发音前整轨迹完成。原有Anchor.start可复用；新模式须自动启动GPU时间戳。全部ID/fence/单元表/配额/时钟/预算留本地；time join后规划固定S/E，迟到丢弃、制动后按原E复核。详细尾部/修订/失败策略与迁移验收见方案。

本轮仅方案与schema，未实现分段、新LLM协议或本地时间窗口生成，未改ROS/原生门限、未调用API或硬件。此前“LLM填start_s/end_s”和“user还要发播放进度”的候选被本方案替代。Qwen部署仍未执行，后续先落实新协议再推进；所有本轮规划文件未提交推送。

# 2026-11-25 新候选Qwen3-1.7B / 原生llama.cpp与token计数纠正（仅规划）

用户随后明确先解决“为什么逐字JSON、LLM到底收到什么”。已核对生产路径11个user字段及system注册表，解释/候选契约见docs/experiments/planner-input-redesign-20261125.md。新增纯正文计数候选：同一1111字符Qwen3 user由29175降为881、完整请求由35845降为7551，原system未改。该方案需要输出原文引用锚点、本地唯一匹配回旧unit ID，不能单删units；尚未修改生产输入/输出契约或调用API。后续优先处理该输入设计，再继续模型部署。

用户改选Qwen3-1.7B，明确不使用PyTorch/Transformers规划推理，允许llama.cpp原生CUDA；现有GPU Torch时间戳不变。完成一手资料与计划docs/experiments/qwen3-17b-llamacpp-{sources,plan}-20261125.md；官方已核实GGUF为Q8_0约1.708GiB、Apache2.0，不能称官方有Q4/Q5；8K F16 KV理论896MiB。CUDA11.4整树构建仍需独立工具链探针，未安装构建/下载权重/启动服务或切换DeepSeek。本轮文件未提交推送。

用户质疑1111字→35841tokens，复算确认原文独立仅808tokens；1111含1010汉字+101句号。35841=system6653+user JSON29175+模板13，是完整请求而非正文；Qwen3无thinking同请求35845（模板17）。现有逐字对象与eligible ID数组造成膨胀，固定期限生产请求2条消息，无fewshot。仅计数紧凑索引数组、保留完整正文与原system可降到8774，未实现新契约。复现工具tools/gesture/audit_planner_tokens.py仅tokenizers/Jinja，无Torch/Transformers；结果docs/experiments/planner-token-audit-20261125.json含官方分词器SHA256。下一步从兼容性探针开始，暂不替换线上后端。

# 2026-11-25 GPU环境发布整理与唯一依赖清单

按用户要求将本轮GPU时间戳代码、离线benchmark及Qwen调研文档纳入main发布。已删除兼容拼写requirement.txt，安装仅用requirements.txt，按正式GuideBot环境重建79项依赖：NVIDIA Torch官方URL及公共torchaudio wheel均固定SHA256，公共wheel在/var/tmp/guidebot-python-jetson511，所有本机账户可读，没有私有home依赖。安装步骤见docs/setup.md，清单限定本机JetPack5.1.1/CUDA11.4/aarch64/Python3.8。下方旧“CPU基线”“双文件”均为历史快照，已由本节替代。发布提交与推送结果以Git记录为准。

发布验证：166项主Python测试、38项运动Python测试、正式环境pip check均通过；requirements dry-run及隔离克隆环境实际tools/deployment/setup.py python（含CycloneDDS源码重装）通过。并非空白新账户全量安装验收；运行音频/机器人仍需用户Enter。录音、试听页、模型、wheel和密钥不上传Git。

# 2026-11-25 时间戳GPU Torch已安装与离线验证

用户授权试用匹配CUDA的GPU Torch。正式GuideBot现为Python3.8.20 / NVIDIA Torch2.0.0+nv23.05 / torchaudio2.0.1，CUDA11.4可用；原CPU2.4.1环境完整备份GuideBot-cpu-backup-20261125。时间戳默认auto选择CUDA，显式GUIDEBOT_TIMESTAMP_DEVICE可覆盖；正常机器人模式仍默认不加载时间戳。FP32五组相同录音CPU/GPU边界一致，4秒输入1.0295→0.1995秒，8秒1.3786→0.3136秒，45.48秒6.3957→1.0715秒；仅此离线负载，不保证真机或Qwen并发时延。pip check、166测试及正式spawn CUDA worker197单元对齐通过。未采音/播放/真机/云调用。

重要：NVIDIA wheel强制CPU对照4秒出现NaN，不能当可靠CPU回退；用原CPU备份。requirements已在发布整理时切到GPU版本，见开头。系统JetPack/CUDA不变，torchaudio源码/构建/wheel均仓库外。详见docs/experiments/timestamp-gpu-20261125.md。下方Qwen调研的“当前Torch为CPU”是调研时快照，已被本次更换。

# 2026-11-25 Qwen2.5-3B本地部署调研与规划（未部署）

用户要求查资料后规划，将DeepSeek动作规划尝试改为机器人本地Qwen2.5-3B。完成官方资料核对、本机只读检测及官方分词器计数；没有下载权重、安装构建或切换后端，现有main基线仍2c2ce58。方案与实施门槛docs/experiments/qwen25-3b-local-deployment-plan-20261125.md，一手证据qwen25-3b-local-sources-20261125.md。

本机Orin NX约16GB、L4T35.3.1/Ubuntu20.04/CUDA11.4.315，nvcc支持sm_87；CMake3.16.3不足当前llama CUDA子项目3.18，GuideBot Torch2.4.1为CPU版。首选独立llama-server + 官方Q4_K_M（1.960GiB），Q5作质量对照；现有CUDA11.4兼容commit需实编确认，不自动升级JetPack。3B为Qwen Research License，研究评估与正式商用授权需区分。

关键输入瓶颈：当前系统6653tokens，合成正文6/231/1111字的完整输入分别6890/12521/35841，最后一组超过模型32768上限。必须先压缩Catalog与units、设token预算，不能原样替换后预设更快。计划按工具链探针→单服务→中立provider→影子质量/时延→ROS原生offline→用户Enter真机验收推进；候选性能尚未实测。所有SDK/模型/构建物仍放仓库外，StepFun语音仍为云端。本轮仅新增调研文档，未提交推送。

# 2026-11-25 main发布范围

用户要求将当前代码推送main。本次发布包含0.3rad起步偏差阈值、WebSocket心跳诊断、固定动作截止期限与制动抢占、最低时间预算及执行失败反馈。验证为166项主Python、38项运动Python、4项C++及真实ROS→原生offline截止/抢占/结构化拒绝验收（foxy-r3f4lmip/deadline-acceptance.json），旧对齐与四组生命周期亦通过。未运行真机或云端，真实模型与关节效果仍待用户Enter验收。录音、密钥和运行产物不在提交范围。下方“未提交推送”是各实现轮次当时的历史状态；发布提交与远端状态以Git记录为准。

# 2026-11-25 长回复无动作：最低预算与失败反馈已补齐

现场foxy-sv1jkoxf的20.92秒长回复b699766f只规划1个please_wait（0.5～2.5秒），下发剩余1.294592秒，小于当前1.4秒最低预算；本地原样重放确定不能通过。原生未启动该动作，执行结果仅RuntimeError（IPC隐藏细节），后续两次规划为空。不能把整轮会话说成无动作：其他短回复有greet_open。errors为空，Pong RTT约38.34ms，本轮非心跳超时。

修复给模型提供与Runtime共用的execution_timing/minimum_remaining_s，提示提前2秒规划未来语义窗口并另留0.3秒抖动余量；existing_actions带status/reason，失败不冒充表达成功。Runtime以固定原因码和数字预算结构化返回MotionTimingRejected，Motion发布timing_rejected及具体日志，通用异常仍脱敏。166项主测试通过；新离线ROS验收覆盖不足窗口原因码经IPC完整返回。截止/最低切换/录制核心/0.3rad均未放宽。未启动真机DDS、音频或云端，真实模型效果待用户Enter；未提交推送。证据与复算见docs/experiments/long-reply-no-motion-20261125.md。

# 2026-11-25 固定动作截止期限与制动抢占已实现

用户已明确接受固定截止时间、制动后切换、来不及就丢弃，不要求实测关节严格准时到位或运动中无缝接续。正式LLM契约改为播放起点相对start_s/end_s，start_unit/arrival_unit仅绑定语义；请求含playback_elapsed_s。动态核心使用录制时长，不再追加模型duration_s。过期、剩余时间不足、被新窗口取代的旧计划均丢弃；抢占取消旧动作、等待回执和原生idle，再按B原截止时间复核，旧动作不恢复。pose期限指到位轨迹完成，可静态保持至后续动作或倾听复位。

ExecuteGesture新增end_monotonic，ROS接口及原生服务已重建；Runtime预留500ms协调与150msIPC余量，原生启动前按完整轨迹再预留50ms复核。固定期限原生拒绝带job_id及时返回Motion；Scheduler由对应执行结果释放槽位，迟到旧回执不影响新动作。既有制动/保护优先于强制跳变，等待idle超过3秒放弃新动作；不是端到端硬实时或实测到位保证。0.3rad、资产/关节限位、Enter授权保持。旧immediate/aligned只保留维护/离线测试兼容，生产Planner强制固定窗口。

164主Python、38运动Python、4C++通过；固定期限10项回归覆盖SSE契约、晚到/过期、制动后重检、录制核心、积压/旧窗口/旧回执。真实ROS→原生offline抢占验收foxy-1zxrrrt4/deadline-acceptance.json通过：A运行中取消，确认idle后B按原期限完成，原生最终拒绝无法按期完成请求；常规foxy-twdhnttr、旧对齐foxy-dxmy7e2o通过，四组生命周期one4qisq/fjovv1us/exrxya6_/szq1lma8通过。详见docs/experiments/fixed-action-deadlines-20261125.md。未启动真机DDS、音频或云端；现场仍需用户重启main.py --gesture-backend unitree并手动Enter。未提交推送。下方旧“动作回执问题未改”为历史记录。

# 2026-11-25 WebSocket 心跳观测补充

用户要求优先检查接收阻塞，不调整10秒超时。核对websocket-client1.8.0：库独立线程发Ping，接收线程处理Pong及音频回调；音频事件不会更新Pong时间。原现场foxy-3f6f9eft在50.865869秒超时后关闭会话、停止播放；最后约11秒77个音频事件最大间隔923.41ms，不支持连续10秒回调阻塞，真实根因仍未确定。

新增有界内存WebSocketDiagnostics，记录用户要求的六项字段、Ping写入耗时及各同步阶段最大耗时；event_loop_lag_ms明确为接收回调占用代理指标。错误/关闭/stop落events.jsonl，result.json含快照；热路径不打印或写盘。20秒Ping/10秒超时及原退出策略保持，未自动重连。154项主测试通过，最终8项定向测试通过。真实WebSocket库+本地socketpair复现对端Pong已发但回调阻塞仍超时，对照及时处理成功；详情docs/experiments/websocket-heartbeat-diagnostics-20261125.md。未调用云、音频或真机DDS；下次用户Enter复现后读新字段。动作完成回执不同步问题尚未修改，未提交推送。

# 2026-11-25 序列起步偏差阈值放宽至 0.3 rad

按用户明确要求，将sequence_library.hpp中14个手臂关节最大实测／指令差拒绝阈值从0.03改为0.3 rad；等于0.3允许，大于0.3拒绝，日志limit_rad同步更新。此前现场0.035737rad偏差现可通过此检查。其余门禁不变；原生异步拒绝后ROS等待超时的问题仍未修复，不能据此宣称真机动作问题全部解决。

边界回归先红后绿，覆盖0.035737、0.04、0.299999、0.3允许及0.300001拒绝与诊断字段；4项C++测试通过。原生motion_library_server重新构建。未启动真机DDS、音频或云；现场效果待用户重启程序并手动Enter验收。本轮未提交推送。下方0.03阈值记载为历史证据。

# 2026-11-25 本机多账户部署与依赖发布

用户已要求推送当前仓库并准备新环境requirements。当前提供environment.yml（GuideBot / Python3.8.20）、requirements.txt（79项固定Python依赖）及requirement.txt兼容引用；完整步骤docs/setup.md。test/tools/deployment/setup.py install从本机公共/var/tmp/guidebot-runtime校验并复制14个资源文件，构建各账户自己的ROS与运动程序。包仅含模型/音频原生库/许可证，无密钥、录音、日志或知识库ID；/var/tmp可能被清理，维护者可按文档重新导出。

安装器为CycloneDDS源码构建建立本账户include/lib/bin视图（共享/opt前缀缺bin），强制不使用缓存轮子以避免编码其他账户路径。AGC2桥接使用$ORIGIN，不依赖fk私有目录。SDK环境默认使用/opt共享DDS；内部localhost ROS domain默认50+UID%40，可用GUIDEBOT_ROS_DOMAIN_ID覆盖。test/tools/ros2/build.py遵守GUIDEBOT_ROS_INSTALL。各账户需自己的API密钥和显式知识同步，Enter启动约定保持。

全新Conda3.8环境、独立checkout和独立数据/ROS目录完成安装与依赖预检（未切换Linux UID），146主测试、4项C++通过；正式环境146主测试及38运动Python通过；新环境真实ROS→原生offline-server验收及正式环境四组生命周期通过。原始证据~/.local/state/guidebot/experiments/multi-user-install-20261125，离线链路foxy-ynid568m/acceptance.json。首轮无缓存Cyclone源码构建失败及domain42拥挤已分别由构建视图和账户domain解决。未初始化真机、音频或云端。

recordings已取消Git跟踪并忽略，本机下载内容保持不变；未重写已有远端历史。当前真机已知问题仍保留：foxy-lj6qso7y的greet_open成功启动，播完请求neutral被左肩0.035737rad偏差（大于0.03）拒绝，随后ROS槽位等待超时。本轮只整理部署并推送，不取消该门禁，不宣称现场动作问题已修复。

# 2026-11-25 人工验收：语音正常、LLM动作被到位检查拒绝

现场foxy-z7itlovg为robot模式。DeepSeek生成greet_open及please_wait，ROS接受；motion-native.log只有两次neutral启动，两次arm has not settled at commanded pose拒绝，无greet_open启动。直接原因是sequence_library.hpp保留的actual-commanded最大关节误差>0.03rad检查；尚无逐关节轨迹，不能认定具体关节/硬件故障，也不能证明neutral实际到位。后续ROS motion goal rejected是队列/执行状态问题，非模型未出动作。原生idle仅表示规划轨迹结束，不代表实测到位。

本轮补充拒绝日志最大偏差关节名、gap_rad、actual_rad、commanded_rad和limit_rad；不改变0.03rad判定。回归先红后绿，原生服务已重编译，4项C++测试通过。真实SDK/音频/云未由Agent启动。下次用户按原命令Enter验收后读取motion-native.log确认实际偏差，现场症状尚未宣称修复。原现场gesture.jsonl有双写导致的坏行，分析时跳过坏行并对照原生日志，不把ROS accepted当作动作已开始。

# 2026-11-25 倾听／说话动作状态

新增本地播放驱动状态：初始listening，音频playback.ready后请求neutral，避免ROS节点启动时资源尚未激活。playback.started进入speaking；aligned和immediate均以播放开始为动作执行前提，文本仍可提前规划。确认打断、停止或预计播完取消当前队列/执行并请求neutral；迟到动作和旧回复停止事件不能恢复或打断新回复。云端response.done不结束speaking。播完仍为drained_estimated，不是硬件结束回执。

验证：GuideBot环境141项主回归通过，Python编译与git diff --check通过。真实ROS四节点→原生offline-server验收通过，含初始neutral、播放前已规划但不执行、取消后等待idle再neutral；证据~/.local/state/guidebot/ros2/foxy-ae3pkq2q/acceptance.json。neutral过渡采用2秒，为本地IPC保留余量；ROS取消等待Action结果及原生idle，避免减速期间复位被拒。旧contract_checks中上下文缺失应拒绝的断言同步改为允许，符合上一轮门禁取消策略。未连接云/音频/机器人，现场效果待用户Enter验收；未提交推送。

# 2026-11-25 动作上下文与接管运动门禁已取消

按用户要求，10个动作全部可选（含neutral），Catalog.context_allows恒为True，Motion不再为neutral要求scheduler_managed；提示词同步取消结构化状态前置条件，neutral支持LLM及显式调度器请求。资产审批、参数/锚点/时长、执行互斥和关节限位仍保留。

原生接管取消500ms稳定等待、腿/臂/gyro速度、腰绝对角及渐入后姿态偏差门禁；仍用约2秒渐入。取消owned主循环腿速立即撤权及腰/臂跟踪误差撤权。仍保留ready（有效新鲜lowstate、R1+R2、信号、有限姿态）、50ms迟到/socket健康退出；序列开始0.03rad误差检查与正常释放回位检查保留。已明确向用户说明并非无条件对失效状态强制控制。

本次仅离线回归与编译，不初始化硬件；主测试139项通过。启动前仍需运控模式，main.py等待Enter。上轮四节点与本轮改动均未提交推送。

# GuideBot 维护续接文档

## 2026-11-25 四核心节点已实现，业务与Runtime独立保留

按用户四节点建议合并ROS通信边界：session_manager、conversation、gesture、motion。Gesture合并Interaction/Planner/Scheduler，直接调用业务Planner，不再跨ROS规划Action；业务GestureService调度线程、输入队列与两线程规划池保留，ROS回调不做阻塞HTTP。Conversation仅承接原语音Gateway职责，StepFun实时语音和16ms音频流水线仍在Runtime资源进程。Motion独立执行/取消/保护边界不变，四ROS节点不等于四总进程。

节点文件conversation_node.py、gesture_node.py、motion_node.py及session_manager.py。删除内部PlanGestures及专用四个消息、转换器，重新清理构建Foxy接口与launch包；外部旧规划Action调用者需改，未保留兼容端点。上下文可信来源、版本、TTL在Gesture内校验后发布Motion。内部控制roles为motion/conversation/gesture，生命周期顺序与Enter授权保持。

139项主测试（含close(wait=False)停止不等待HTTP和迟到动作拒绝）、实际四节点/无旧Action图检查、原生离线执行/取消/fence及不可信高版本上下文拒绝通过；真实FP32后台工作进程→锚点→ROS→模拟Motion通过；四组生命周期和EOF待命无激活/凭证清理通过。证据~/.local/state/guidebot/experiments/four-nodes-20261125，详见docs/experiments/four-core-nodes-20261125.md。未初始化真机/采音/播放/云；现场仍待用户Enter。标准语音、FP32及原生运动规则不改，腿速保护问题独立保留。

命令仍conda activate GuideBot后python main.py --gesture-backend unitree，先开运控、不另起serve。上轮e7dea13已推GitHub，本轮四节点改动尚未提交推送。下方六节点描述均为历史。


## 2026-11-25 正式FP32与runtime改名已完成，全链路离线复核通过

用户批准FP32并将host_bridge改名runtime。唯一入口仍main.py，现导入GuideBot.runtime.launcher；全部当前代码/测试/工具引用及worker子进程路径已更新，无旧host_bridge兼容目录。ROS/SDK独立环境、本地IPC、Enter授权和资源worker保留，不属于Docker专属逻辑。Docker专属代码均已在archive/docker-humble，核对正式路径无Docker命令/容器路径；未删镜像、Docker程序或GuideBot-py310-backup。标准StepFun、LocalVQE v1.2→AGC2、gate关闭、ref0和运动规则保留。

正式gesture/timing.py的quantized=False；threads1、reuse_predictor及完整前缀策略保持。已知FP32两环境一致性与性能见前轮复测；不宣称FP32与旧INT8相同。当前及旧3.10备份运行当前代码各138主测试通过，38运动Python通过；音频零参考版本回归PCM一致。旧Docker历史八项通信契约与本次原生离线相同，P99 4.478→4.751ms（非同负载统计结论）。新增tools/ros2/aligned_acceptance.py --real-aligner，真实StreamingTimestamps FP32后台进程→锚点→ROS调度→模拟执行通过。四组生命周期、ABI/pip检查、正式入口EOF无激活清理通过，无残留节点。

本轮日志~/.local/state/guidebot/experiments/runtime-fp32-20261125，完整运行证据索引见docs/experiments/runtime-fp32-chain-20261125.md。未启动真实云/音频/机器人DDS；现场语音、打断和关节仍待用户Enter验收。旧展臂腿速撤权问题未改。启动conda activate GuideBot后python main.py --gesture-backend unitree，先开运控，不另起serve。未提交推送，下方旧路径与INT8标准描述均历史。


## 2026-11-25 时间戳复测：主要瓶颈收敛到INT8，FP32实验恢复速度，尚未改正式配置

用户要求再次测试；离线9进程96次调用，工具tools/timestamps/retest_runtime.py，报告docs/experiments/timestamp-runtime-retest-20261125.md；原始证据~/.local/state/guidebot/experiments/timestamp-retest-20261125。相同录音与模型、threads1、reuse_predictor、固定随机种子，INT8旧→新→新→旧交替，补首次6s和FP32控制，未启动ROS/云/设备。正式依赖、代码和标准配置未变。

增长前缀1/4/6s与6s final热运行中位数：旧INT8 .223/1.266/1.923/1.874s；新INT8 1.232/2.284/3.433/3.415s；旧FP32 .240/.529/.694/.657s；新FP32两独立进程 .246/.504/.686/.648s，逐次边界与count完全复现。FP32新旧对应边界一致，仅count有浮点微量差。说明当前INT8路径是主要瓶颈，不能归因Python3.8本身；尚未定位到PyTorch/oneDNN具体算子或缺陷。推荐FP32作为下一步正式切换候选，未擅自关闭正式INT8。

重要修正：直接从6s开始旧INT8 final .514、新3.368s（6.55倍），但先1/4s再6s旧1.874、新3.415（1.82倍）；旧INT8估计count随调用历史从25.033变44.119，新约25.045不变。4s增长前缀旧/新INT821/14单元、共有索引最大边界差1.265s，6s最大.5s。以前20ms仅适用于直接6s控制，不能外推流式。新INT8/FP32的4s边界也差.28s。旧INT8不应作为正确性真值。标签为长度控制，并非真实逐字标注，尚未人工准确性验证；没有声称FP32已全部验收。


## 2026-11-24 本机Foxy迁移已实现，正式GuideBot为Python3.8.20

用户已批准并完成本机Foxy迁移：唯一正式入口conda activate GuideBot后python main.py，不再运行Docker。标准StepFun、LocalVQE v1.2→AGC2、gate关闭、ref0、播放增益/参考与运动逻辑保留；所有真实音频/云/运动仍需Enter。Docker专用代码归archive/docker-humble，未卸载Docker/镜像。host_bridge改本机环境与进程管理；ros2仍管理六节点，ROS与SDK的DDS库分进程隔离，不恢复旧直连入口。

正式环境/home/fk/.conda/envs/GuideBot现为Python3.8.20；原3.10.22备份GuideBot-py310-backup。临时GuideBot-foxy-py38候选已完成使命并清理。依赖与迁移日志在~/.local/state/guidebot/migrations/foxy-py38，不增加requirements。NumPy1.24.4、SciPy1.10.1、Torch/torchaudio2.4.1、FunASR1.4.26、Transformers4.46.3；CycloneDDS Python0.10.2重编译为cp38。pip check通过。Foxy接口与launch包用tools/ros2/build.py构建到~/.local/share/guidebot/ros2/foxy/install。主程序自动加载环境，无需用户运行sh脚本或手动source。

候选138项主测试＋38项运动测试通过；正式路径138项主测试、环境导入与原生离线ROS复验通过（foxy-vitd2v49/acceptance.json）。对齐模式和四组生命周期离线验收通过，具体路径见docs/experiments/foxy-local-migration-20261124.md。正式入口stdin EOF待命取消foxy-9f4hjq5g：六节点均正式GuideBot Python3.8.20，无WAV/语音事件、无激活、临时planner.env清除、无遗留节点。新日志~/.local/state/guidebot/ros2/foxy-*/session，旁边ros.log和session.json。未自动采音/播放/云或机器人DDS。

音频12秒750帧零参考版本回归PCM哈希完全相同；空闲新P99 7.79ms、最大8.34ms、无超16ms。并行ROS启动争用轮有3帧超时（最大108ms），不承诺调度硬实时。重要限制：Torch降版后时间戳明显变慢，6秒片段三次调用旧1.228/0.481/0.477秒，新3.593/3.361/3.375秒，边界最大差20ms；功能保留，未关闭或重新优化。默认immediate动作不等待对齐。展臂腿速保护直接撤权问题仍独立未改，迁移不修复它。

下一步用户真机验收：重新激活GuideBot后python main.py --gesture-backend unitree，先开启运控并关闭旧服务，按Enter启动/结束，不另起serve。纯语音用python main.py。真实语音与动作尚未验收；未提交推送。下方“仅规划”及Docker命令均为历史。


## 2026-11-24 下一步方向改变：本机Foxy＋GuideBot Python3.8，不再采用Docker（当前仅规划）

用户已决定采用本机Foxy、Conda GuideBot改Python3.8、取消Docker。本轮只检查并编写docs/plans/foxy-local-runtime-migration.md，未改变环境或正式代码；当前GuideBot仍3.10.22，main.py仍走Docker，不能误记已迁移完成。

系统Ubuntu20.04/aarch64/Python3.8.10；source /opt/ros/foxy后系统Python导入rclpy/action/executors/launch成功，未rclpy.init/SDK/云/设备。当前NumPy2.2.6、SciPy1.15.3、Requests2.34.2、Transformers5.20.2、hub2.4.0、Numba0.68.1、CFFI2.1.1需降为支持3.8版本。PyPI核实Torch2.4.1与torchaudio2.4.1有cp38/aarch64轮子；Torch2.5.1未找到。FunASR1.4.26声明支持，但完整依赖和实际INT8模型仍待候选环境验证。SDK声明>=3.8，但现有CycloneDDS Python扩展为cp310必须重装。BooleanOptionalAction、str|None和shutdown(cancel_futures)明确不兼容3.8。

Foxy使用libddsc0.7，未source时ldd会选到SDK库，source后选Foxy库。故保留ROS/SDK分进程与独立LD_LIBRARY_PATH，取消Docker不等于合并进程。Foxy ros2/colcon shebang为系统Python，启动必须明确指定GuideBot解释器；接口需Foxy重新编译。建议先候选3.8环境验证，再最终切换GuideBot，不原地破坏已验证3.10。六节点、标准语音与Enter授权保留，host_bridge改本机引导，Docker专用代码归档。展臂突降的C++保护问题独立未修复，换运行环境不会自动解决。


## 2026-11-24 现场展臂保持后突降：明确发现腿速保护直接撤权

最新现场run-k8tzntyz/session：+15.210s greet_open下发、+17.743s末姿态保持成功，+20.064s播完reset只停止；无neutral命令。motion-native.log明确[SAFETY] leg motion detected while upper body is owned; releasing control。native控制循环max_leg_speed>=0.18rad/s时直接发weight0、标released、return false，退出因weight已零跳过ramp_down，解释突然交还原生控制。不是Scheduler30秒自动回位。日志还有arm has not settled拒绝，缺关节误差轨迹不能断言硬件故障。

没有逐行原生时间戳或腿速采样，不能确认站立微调/测速尖峰/实际运动哪种触发，也未测物理回落速度。原生释放后语音仍继续，建议先增加精确释放诊断与ownership故障上报，再分离正常neutral策略与紧急撤权；未取消保护、未改阈值、未启动真机复现。本轮仅回答原因。详见docs/experiments/pose-drop-safety-release-20261124.md；原会话pose-drop-diagnosis.json已核实无neutral、无ROS transport_lost。


## 2026-11-24 用户确认的ROS2结构重构已实现：唯一入口main.py

正式入口改为conda activate GuideBot后python main.py；--gestures或--gesture-backend simulated启用模拟，--gesture-backend unitree启用真实动作。全部模式经Docker ROS2 launch和session_manager；旧直连、工具启动器、shell包装及兼容转发归archive/pre-ros2-management，无正式回退入口。用户要求的Docker/宿主资源代码在GuideBot/host_bridge；节点、launch、config、interfaces均在GuideBot/ros2。顶层bringup/deploy/interfaces已归并。业务仍conversation/gesture，低层SDK采集drivers/unitree_audio，播放队列conversation/playback.py，可选音轨diagnostics/audio.py；制作/注册仍tools。

六个独立节点进程由guidebot_ros2启动包编排，跨节点Shared已移除；每个节点经显式ROS服务配置本地会话副本。session_manager统一激活/停止；宿主worker未获终端Enter授权会拒绝activate，且没有独立对话入口。语音使用注入的ROS事件适配，不再按GUIDEBOT_COMMUNICATION选择直连。标准StepFun、LocalVQE v1.2→AGC2、gate关闭、ref0、音量/增益/重采样/参考及spool保留；真实动作规则未改。采用自定义SessionControl生命周期，不是rclpy LifecycleNode标准管理接口。

验证136主Python、38运动Python通过；最终原生离线ROS证据run-jm6_dwxl/acceptance.json，对齐run-v51ea8yv/aligned-acceptance.json，统一生命周期run-raxzm7qm（voice）/run-wd492eg4（simulation）/run-l_hw2rf8（激活失败）/run-hcc5dzda（节点退出），均在~/.local/state/guidebot/ros2下。根main.py stdin EOF待命取消run-_xyn14cy验证无WAV、无会话事件、未激活硬件/云、临时planner.env清除。所有测试容器已清理。Docker runtime镜像sha256:038161d17b9da2a407561400ecdb9a025fa1760a13d4a8db2b3a1ae92a54f79c。

下一步用户手动现场验收：先开运控、关闭旧运动服务，用python main.py --gesture-backend unitree，按Enter后由ROS激活并接管，再按Enter关闭。不另起serve。新日志~/.local/state/guidebot/ros2/run-*/session（旁边container.log与session.json）；旧日志和模型/密钥未搬。尚未验证真实云连接、声学或关节效果，不得把离线通过当现场验收。详见docs/experiments/ros2-structure-migration-20261124.md、test/docs/repository-layout.md。未提交推送，保留本轮前已有未提交改动。此前讨论稿与旧运行命令以本节为准。


## 2026-11-24 结构讨论补充：host_bridge与ros2平级

用户指定Docker相关逻辑放GuideBot/host_bridge，节点规划放GuideBot/ros2。已更新docs/plans/repository-structure-redesign.md目标：host_bridge包含Docker构建/启动/挂载/清理、宿主worker与内部IPC；ros2包含节点、launch和节点配置。取消独立bringup/deploy目标目录，interfaces及tests保留。根main.py只转发host_bridge启动接口；ROS会话管理权不变。仅修改方案和交接文档，实际目录尚未迁移。


## 2026-11-24 仓库重设计方向纠正：完全转向ROS2管理

用户否定“旧直连临时回退”及两套正式启动方式，明确要求完全转向ROS2管理。本轮只修订设计，未改运行代码。目标为根Python薄部署入口→Docker ROS2 launch；launch负责节点编排，ROS会话管理器负责Enter开始请求、激活顺序、错误与退出协调；宿主SDK/音频/模型暂留GuideBot环境，以受管worker和内部IPC接入，不再拥有独立会话入口。旧完整运行路径归档，不保留兼容转发/直连备用；离线业务测试仍允许。保留标准语音和动作规则，未自动硬件。

最新讨论稿docs/plans/repository-structure-redesign.md已取代上一版Application统一管理＋回退方案。bringup拟成为真实launch包，目前仍只有README；现有tools/ros2/conversation.py尚未迁移，不能把目标命令当已实现。用户正在讨论结构，尚未授权本轮结构实现。


## 2026-11-24 回复中自停已定位并修复：旧30秒播放缓存保护

用户会话1795524379155030464/sidecar run-75twkym4，+39.531s Speaker buffer exceeds 30s导致session.fail；当时约44s云音频只提交14s，待播超过30s。不是ROS心跳丢失或接管失败；native接管成功且正常释放。

StreamingSpeaker现在用PCM spool：2秒内存、较大则匿名临时文件，不阻塞云端接收；中断/取消/播完/关闭删除。保留SDK分块、播放节奏、增益与AEC参考。300秒总待播/单回复上限改为只丢弃该回复和动作/对齐，保留会话。录音关闭也可能使用短期匿名播放存储，不是持久录音。

45秒突发测试先精确复现旧异常再通过；真实日志286包大小/提交量回放峰值30.164s也通过，证据原会话speaker-queue-replay.json。新增顺序、临时文件释放、异常回复非致命测试，132主Python通过。详见docs/experiments/speaker-backlog-20261124.md。宿主代码变更，无需重建ROS镜像；用户同一Python命令按Enter复测。未自动录放音、云调用或运动；未提交推送。


## 2026-11-24 用户Python ROS入口：接管ramp拒绝，待诊断复测

用户会话1795524112118357056/sidecar run-10xf553a在MotionRuntime.start的acquire ramp拒绝，尚未session.start，无语音/ROS规划会话。旧信息合并stale/exit/movement，无法确认实际触发条件。当前ramp腿0.25、gyro0.15，arm不参与；初始稳定腿0.18/arm0.12与ramp不同。没有归因于Docker或猜测具体关节。

已增加[ACQUIRE-GUARD]含step、received、age、signal/remote_exit、finite_pose、速度/阈值及reasons，原门限不变。MotionRuntime新增stdout/stderr tee到会话motion-native.log，失败时session.fail保存result.json；此前接管失败目录未创建，无持久采样。宿主motion_library_server已重建，无需更换ROS镜像。129主Python、4CTest通过，新增拒绝路径日志持久化测试；未复现真机拒绝或声明根因修好，未自动硬件。

下一步用户仍运行python test/tools/ros2/conversation.py --gesture-backend unitree，按Enter取得guard行。详见docs/experiments/ros2-acquire-rejection-20261124.md。原生fork现因新增诊断不再字节一致，但控制/阈值未变。未提交推送。


## 2026-11-24 用户要求Python直接启动

正式推荐ROS验收命令改为：conda activate GuideBot 后，python test/tools/ros2/conversation.py --gesture-backend unitree（或simulated）。入口现已自行为宿主语音子进程配置UNITREE_SDK_PATH、PYTHONPATH、CYCLONEDDS_HOME及LD_LIBRARY_PATH，不再依赖sh脚本；保留现有显式DDS路径覆盖。Enter授权和容器生命周期不变。更新当前README/验收文档，旧sh入口仅兼容保留。未启动真实音频/运动。


## 2026-11-24 ROS2通信候选实现：已到人工验收阶段

用户授权持续执行到需人工验收。已完成Docker Humble候选链路：五个节点voice_gateway/interaction_manager/gesture_planner/gesture_scheduler/motion_gateway；10msg、SessionControl srv、PlanGestures/ExecuteGesture Actions。DeepSeek规划在容器，宿主保留StepFun、LocalVQE v1.2→AGC2、FunASR、SDK音频及原生Player。核心业务复用，现有语音和动作策略未改。容器/宿主私有IPC及原生socket仍作运行时边界，未宣称消灭全部socket。

入口：bash test/tools/guidebot.sh ros-conversation --gesture-backend simulated（真实语音＋模拟动作）；真机改unitree，先开运控，不另起serve，仍须Enter。ROS入口默认immediate；原普通入口不变，验收前不切换默认。当前仅标准registry/default targets，传自定义会报错。细节docs/experiments/ros2-acceptance-20261124.md。

验证128主Python、38运动Python、4CTest通过；原生C++ --offline-server贯穿ROS链路完成/取消通过；世代/重复/超时/缺上下文拒绝、上下文到期、容器pause心跳丢失、正常关闭通过。另aligned锚点与旧revision过滤通过。核心消息转换会修改输入列表的问题已修复（deepcopy），避免stale_text误判。ROS目标除schema/上下文还会重复检查，native成功要求观察运行后idle。心跳3秒失联会禁止新执行、请求停止；真实语音会话走现有退出释放流程。没有改自动neutral/六动作上下文门禁，没有伪造导航/任务状态。

最终镜像guidebot-ros2:runtime，sha256:6040ac9ec5245d7ca42e1ec06c1d3ef7287caffc0adfa5dcccf11aee61cf6bf5。最终native离线证据~/.local/state/guidebot/ros2/run-3oyxtyeb/acceptance.json；aligned证据run-ltvth5bc/aligned-acceptance.json。较早100条顺序输入测量P99=5.092ms（仅submit入队→ROS订阅，非DAC/关节延迟）。所有测试容器及本轮失败构建残留均已清理；日志仓库外保留，planner临时密钥文件正常删除。未自动录放音、云模型调用或机器人DDS/运动；未提交推送。

下一步只需用户手动语音/真机验收。之后再决定默认切换与旧公开工具通信归档。不要把原本静态保持、不自动neutral误记为本次ROS回归。Compose文件提供但插件未装，已验证路径为原生Docker+宿主supervisor。宿主旧会话用sg docker访问组权限。


## 2026-11-24 ROS2 Docker阶段1环境验证通过

用户已手动pull官方Humble基础镜像；派生guidebot-ros2:humble-stage1构建成功。GuideBot环境运行tools/ros2/verify_container.py --docker-group：容器内两个独立ROS进程通信、容器↔宿主挂载Unix socket随机token往返均通过，退出码0。domain42、localhost、CycloneDDS，未接机器人DDS；临时容器已删除。基础digest与派生镜像ID及版本见docs/experiments/ros2-docker-stage1-20261124.md，复现见deploy/ros2/README.md。此前镜像拉取阻塞已解除。

尚未实现正式接口包、业务节点迁移或worker协议；未验证跨容器/局域网、业务时延或真机。现有conversation/LocalVQE+AGC2/动作策略未改。下一步类型化契约与模拟通信；真实运行仍须Enter。无Compose插件，当前原生Docker即可复现。未提交推送。


## 2026-11-24 ROS2 Docker规划与阶段1准备

用户同意ROS2通信重构并指定Docker Sidecar路线。详见docs/plans/ros2-communication-refactor.md：宿主保留音频/模型/宇树控制，容器Ubuntu22.04＋Humble ARM64；不使用宿主Foxy作为新业务运行时，Enter授权不变。尚未迁移业务通信。

用户已将fk加入docker组；当前进程组列表未刷新，但sg docker -c可连接daemon26.1.3/arm64。无Compose插件。官方镜像直连connection reset；docker.m.daocloud.io代理下载部分层成功，两层长时间未完成，已中断本次拉取，无镜像/容器就绪。未修改daemon配置或重启服务。

新增deploy/ros2/Dockerfile、smoke_test.py、README.md和.dockerignore。脚本语法编译通过，容器构建与运行尚未验证；测试仅单进程双ROS节点，不代表跨进程、宿主IPC或延迟已通过。下一步恢复镜像下载，构建后完成容器环境测试，再推进接口和宿主IPC。未触发音频、云模型或运动，未提交推送。


## 2026-11-24 开场动作后保持姿态：已诊断

用户现场会话realtime-1795506408388506560：3轮回复、7次动作规划，1次greet_open下发、2个动作被可信上下文门禁拒绝、4次空列表，未下发neutral。+12.58s开场播完reset只发送停止，并非回位。greet_open单帧静态姿态，原生Player停后维持末姿态；真实资产离线复现cancel后tick60s仍保持目标，与neutral最大差0.655932rad（仅指令目标，非真机测量）。conversation未接入set_interaction_context或request_base_pose，用户回应未触发聆听/回位状态；不能靠解除门禁或仅释放调度记录解决。

独立修复：stepfun.stop残留旧executor.failed访问造成退出AttributeError。新增失败复现后删除该过期检查，121主Python通过。未改动作策略、前端或目录，未自动真机/云模型调用。下一项建议为真实交互状态机及显式neutral策略，尚未实现。详见docs/experiments/pose-hold-diagnosis-20261124.md，证据~/.local/state/guidebot/motion/pose-hold-diagnosis-20261124。


## 2026-11-24 最新澄清：保留原结构与LocalVQE＋AGC2，只采用fork动作逻辑

用户明确纠正：原`drivers/assets/tools`目录和标准语音必须保留。此前整树替换fork的操作已撤回，不采用hardware目录和fork的AEC+gate前端。现以codex/pre-fork-20261124（5816421）恢复本地结构与语音，再迁入GuideBot fork b84ff1f的动作语义、上下文门禁、Scheduler、Sequence执行器和服务接管生命周期。此前“完整替换”页面和记录不再有效。

- 当前语音仍LocalVQE v1.2→AGC2，gate关闭、ref0；9个原音频/增强/知识底层文件逐字节保留。没有恢复豆包、没有改变模型位置。
- 底层drivers/unitree_motion，资源assets/motion，制作tools/motion，评估tools/gesture。录入/注册/审批/编辑写入逻辑保留tools，drivers/assets.py只读解析校验。GuideBot/hardware和tools/motions不作为运行目录。
- native server与fork b84ff1f逐字节一致，腿速阈值0.18/0.25，返回部分0.12；URDF限位采用fork审计配置。不再用旧execution_v1协议、skip限位参数或8动作旧manifest。旧执行器/实验及测试归档到archive/previous-motion-execution。
- 保留无参数纯语音、--gestures模拟、--gesture-backend unitree真实。真实模式按Enter后MotionRuntime自动启动子进程、写RUN并接管，退出释放。缺动作Key和启动失败明确报错；不要额外启动运动服务。robot默认immediate，aligned仍可显式选择。
- 现场先开运控、关闭旧运动服务，再`conda activate GuideBot`和`python GuideBot/conversation/conversation.py --gesture-backend unitree`，按Enter。语音固定AGC，无需额外参数。
- 构建在~/.local/share/guidebot/deps/motion/build-guidebot-fork-layout；路径统一drivers/unitree_motion/paths.py，不在业务代码建build目录。
- 验证120主Python、38运动Python、4CTest、网页JS、LocalVQE/AGC2 preflight、neutral离线check、CLI/prompt通过。未自动录放音、DDS接管、云模型或真机运动，实际效果待用户实验。
- 本轮未提交或推送。原版本备份分支和本机迁移资料保留。最新细节见docs/experiments/fork-logic-preserved-layout-20261124.md；证据~/.local/state/guidebot/migrations/fork-logic-preserved-layout-20261124。


更新日期：2026-11-21，Asia/Shanghai。请先读本节，再按任务查阅后文。

## 接手速读：当前项目状态

2026-11-21 再次接管拒绝：step5，ready1、age0.393ms、无退出；leg0.134172超过0.12，arm仅信息、gyro0.034正常。未再改阈值。已用GitHub固定commit原文件核实：接管前500ms静止、ramp原全身静止和owned期间leg>=0.12释放均上游已有。当前仅支持静止站立上肢动作，不支持行走协同；仅抬高ramp阈值会在owned阶段再释放。用户要求逻辑报告，已生成 /home/fk/.answer-me-with-html/pages/guidebot-motion-logic-20261121-140507.html 。建议下一步连续状态采样再统一设计去抖/滞回，尚未实现或自动触发硬件。

2026-11-21 用户提供ACQUIRE-GUARD：step3/200，ready=1、age0.53ms、无退出、leg0.0447、gyro0.0181，仅arm0.1381超过0.12。确认本次中断由接管中的手臂速度检查触发；不能据此认定硬件故障。ramp_up改为stationary_base，接管前500ms standing_still及接管后arm/yaw位置偏差检查保留；诊断中的arm速度改为informational。需重启服务再手动实测，未由agent触发运动。

2026-11-21 后续真实接管失败：服务终端明确为 acquire ramp interrupted（已通过初始稳定检查）。仍不能区分状态过期、退出按键、接管中速度超限；未放宽阈值。在 ramp_up 失败分支增加 [ACQUIRE-GUARD]，输出step、状态年龄、ready、退出信号及腿/臂/陀螺速度。需重启运动服务后用户手动重试，取得该行再定位；未自动触发硬件。

2026-11-21 首次真机联动反馈“未工作，后期才打开运控”：诊断会话 realtime-1795239805407866592 在15.138633s因DEEPSEEK_API_KEY缺失而禁用动作，未创建gesture.jsonl、未进入接管。本机conversation.env只有语音Key、无动作Key；未显示或修改密钥。运控晚开不能解释本次尚未进入的动作执行。已修复真实模式静默降级：Enter前缺Key报错；动作启动/接管失败则终止本次启动，不继续纯语音；result增加gesture_startup_status。2项失败复现已转绿，117项正式回归通过。未启动真实音频/运动。下一步用户自行补DEEPSEEK_API_KEY，再按“G1运控→运动服务RUN→conversation Enter”重启测试；原失败会话不会自动恢复。细节见 test/experiments/reports/conversation-unitree-20261121.md。


2026-11-21 用户要求直接接入conversation真机动作，并明确允许跳过关节限位。现已新增 `--gesture-backend unitree --skip-joint-limits`；默认仍是纯语音，`--gestures`仍模拟。终端一 `python test/tools/motion/serve.py --skip-joint-limits` 并输入RUN，Ready后终端二启动上述conversation参数、按Enter接管与录放音。退出取消任务、返回接管初始姿态并释放上肢。语音标准前端未变。真实目录为 assets/motions/conversation.json，通过SHA/approved校验，开放8个物理动作ID并配套few-shot；draft/缺失/旧抽象动作不进入真实执行。两端skip选项须一致，限位文件未改写；控制循环新鲜状态/站立/跟踪/手柄退出规则保留。关联回执和按ID取消已扩展至真实控制循环；迟到计划可延迟执行、最短300ms切换，保留完整轨迹，不承诺精确物理到位。115项正式Python、38项运动Python、4项CTest及网页JS通过；8个实际导入资产在离线C++逐一开始/取消通过。证据在 ~/.local/state/guidebot/motion/conversation-unitree-20261121/。本轮未启动真机/音频/云端模型、未提交推送。完整现场步骤及边界见 test/experiments/reports/conversation-unitree-20261121.md；下文“仅离线”“未接通”结论为历史状态。


2026-11-21 已完成用户确认的“边说边动实验一”，仅离线：人工计划经Scheduler→异步OfflineExecutor→C++ offline-server→Player完成、取消、拒绝及断连失败处理。新execution协议与关联回执仅离线启用；硬件服务拒绝，conversation --gestures仍模拟，未进入实验二。新增9项执行测试；正式107项、运动38项、CTest4项及网页JS均通过。最终离线开始偏差约18.077ms、取消到空闲525.845ms；无DAC或关节实际测量。合成资产/限位夹具仅在本次state输出，未改真实限位/资产、未使用preview绕过；正式限位仍未验证。复现 `python -m tools.motion.offline_gesture_experiment`。详细范围、协议限制、证据和真机前置条件见 `test/experiments/reports/offline-gesture-execution-20261121.md`。


2026-11-21 正式语音入口精简与归档：用户确认仅使用 StepFun，conversation.py 移除 provider 与 AEC/AGC/gate/参考延迟实验参数；固定 LocalVQE v1.2 → AGC2、gate 关闭、延迟0ms，显式指定本机 v1.2 权重（LOCALVQE_MODEL 不覆盖正式入口）。保留 --vad-energy、--voice、--sync-knowledge、录音开关及动作/时间戳参数。--no-diagnose-audio 关闭音频轨及索引，但保留 events/result、错误与可选 alignment/gesture 日志。豆包 demo、G1 provider、对应测试及多provider CLI快照已移到 archive；旧 play、拳击、TTS探测、watchdog/systemd 也归档并移除默认CMake目标。teach、teach_with_name、站姿腰部示例仍保留。当前用法以根README为准，归档清单见 test/archive/README.md。 本轮离线验证：正式Python回归98项（含3项新入口契约测试）、归档豆包6项、运动Python38项、CTest4项、运动网页JS均通过；剩余8个C++目标构建成功。未启动真实音频或动作，未提交或推送。


2026-11-21 目录整理：原 `GuideBot/motion/` 已拆为 `GuideBot/robot/motion/`、`test/tools/motion/`、`assets/motions/`。LocalVQE、AGC2、FunASR 底层实现迁到 `drivers/{localvqe,agc2,timestamps}/runtime.py`，旧 conversation 模块仅兼容转发。按用户要求，LocalVQE 和时间戳权重实际迁到 drivers 下的 models 目录并忽略 Git，旧安装路径保留符号链接。AGC2 原生桥接与构建入口也迁入 drivers。离线 gesture 评估/回放迁到 `test/tools/gesture/`，音频诊断迁到 `test/diagnostics/audio/`。新运动构建目录为 `~/.local/share/guidebot/deps/motion/build-reorganized`，旧缓存不覆盖。详见 `test/docs/repository-layout.md`；下文导入时的旧路径为历史记录。语音标准、Enter 启动与模拟 gesture 不变，未自动接通真机，也未完成两套目录的语义绑定。 新目录构建12个C++目标成功，4/4 CTest、原有101项Python回归、38项运动Python测试及运动网页JS通过；工具离线预览与CLI帮助已检查，未自动真机运行。


2026-11-21 已按用户要求在本地集成 `424419808-cell/kwx-unitree` 固定提交 `486408e3f7b4842601e63b7d9ca0af40df005623`，位于 `GuideBot/motion/`。对方当前实际为独立C++上肢动作库，无语音代码，因此并存导入而未覆盖现有conversation/gesture；保留原有未提交改动。包含示教、Pose/Motion/Sequence、腰yaw、中断恢复、CLI和时间轴网页。运动程序不随语音启动，`--gestures`仍模拟执行，尚未接自动语音→真机动作映射。共享SDK编译的产物在 `~/.local/share/guidebot/deps/motion/build`，Python工具可用 `GUIDEBOT_MOTION_BUILD_DIR` 覆盖。12个C++目标构建成功，4项C++、38项运动Python、网页JS及原有101项回归全部通过；无真机运动、录音或播放。上游审批不代表本机确认，关节限位配置仍未验证；没有伪造限位或启用systemd/watchdog。用法见 `GuideBot/motion/README.md`，来源、逐文件hash见其 `UPSTREAM.json`，详细集成证据见 `test/experiments/reports/motion-integration-20261121.md`。

2026-11-17 用户选定 LocalVQE v1.2 → WebRTC AGC2、关闭RMS gate为所有provider的标准默认。StepFun在AGC后重采样至24kHz，豆包上传16kHz。`--no-agc`可回退默认播放期gate；`--no-agc --no-mic-gate`关闭两者。启用诊断保存 `microphone-agc-16k.wav`，result含AGC统计。旧gate、v1.3、v1.4-AEC-only及门限试听保留为归档对照，不作默认。

2026-11-17 用户反馈v1.4-AEC未压住播报回声。复核 `1794905160532021120`：软件时间线将麦克风收包与实际SDK提交参考PCM放在同一单调时钟上，RPC完成时刻用于参考可用性；声学/DAC起播点没有硬件回执，故零延迟物理对齐无法证明。v1.4-AEC参考延迟0/50/100/150/200ms离线扫描，播报窗口RMS仅降低约1.5–2.5dB，各候选无显著优胜点。处理后的回声对照片段见 `~/.local/state/guidebot/conversation/realtime-1794905160532021120/v14-aec-listen/speaker-echo-raw-v14-aec.wav`，完整参数记录见 `test/experiments/reports/normal-speech-20261117.md`。这说明当前AEC-only模型对本次声学回声抑制不足；不要把门限试听结果当成AEC校准。下一步若需准确校准，需取得扬声器/麦克风硬件回环或可靠声学延迟测量。

2026-11-17 第二次现场复测 `realtime-1794905160532021120`：LocalVQE v1.2、AGC2启用、gate关闭；SetVolume(100)读回100。不要误记为no-AGC试验。U2 27.97s暂定“陪伴”且无completed；U3 32.53s最终“可以帮我做什？”，缺“你/么”后仍在34.12s获回复。两窗口上传RMS（含停顿）-29.2/-32.6 dBFS，较AEC输出高约6.2/4.9dB，无削波，单纯音量低解释不足。详细指标与下一步commit判停实验见 `test/experiments/reports/normal-speech-20261117.md`；当前未启用强制commit。

2026-11-17 用户要求扬声器100%：StreamingSpeaker 在Enter启动后的SDK初始化阶段调用 AudioClient.SetVolume(100)，失败显式报错，随后GetVolume读回；不再只读音量。18项G1音频测试通过，未自动现场录放音。目标人声RMS补偿仅讨论，尚未实现，不能把现有AGC2描述为固定目标-27.6dBFS。

2026-11-17 官方协议核查补充：当前JSON全双工/model 1.2.6.1明确支持 `input_audio_buffer.commit` 强制判停（确认query发完后发送），现有接入未调用；`transcription.completed` 官方定义为模型判定用户说话结束，缺失不能只归因于ASR漏字。公开表有 `extension.asr.extra.enable_asr_twopass`（默认false），未查到此接口公开的VAD能量门槛/静音等待参数。`enable_loudness_norm`官方明确仅为输出响度均衡。用户本轮仅要求查询，尚未实现commit或twopass。优先建议手动判停对照，不要未经验证按ASR停更自动提交。

用户随后试听确认：明显被LocalVQE压低的片段就是“你可以帮我做什么”，共提问三次才回应；目标人声误抑制已有人工确认。v1.4 AEC-only现场试用效果一般，随后离线验证它对播报回声压制也弱；不采用为默认。三次失败未逐句精确标注，不应全部归为唯一原因。详见正常音量报告。

2026-11-17 正常音量不响应排查：真实会话 `1794901057088801760` 有 LocalVQE 显著抑制片段，用户确认是目标人声；+12dB输入产生削波，未采用。之后v1.4-AEC现场体验一般；另一会话的AGC关闭试验有一次完整识别，但最近音量100%会话AGC实际上启用，两个较弱提问仍出现截断/未完成转写。已增加暂定ASR显示，修复暂定文本累加、轮次及主动结束时的预期传输错误。事件、试听与限制见 `test/experiments/reports/normal-speech-20261117.md`。当前统一标准为v1.2+AGC2，仍需真实场景持续观察。

2026-11-17 豆包语音与 3A：新增 `--provider doubao`，复用 G1 AudioClient.PlayStream/PlayStop；ASR started 打断同时检查云端 active 与本地待播队列，修复云端生成结束后仍播放时漏打断。LocalVQE v1.2（AEC+NS+去混响）→ WebRTC AGC2，外部 RMS gate 关闭现为所有 provider 的标准默认；AGC2 3 dB/s、初始饱和余量24 dB、噪声增益约束-50 dBFS，浮点处理后量化前预留-1 dBFS输出余量。StepFun在AGC后重采样24kHz，豆包上传16kHz。v1.3在当前2线程本机超出16ms预算，未切默认。实验与可试听资产索引见 `test/experiments/reports/3a-front-end-evaluation-20261117.md`；未自动现场录放音、未保证大厅/弱声双讲/多人交谈或全部人声电平达标。原始、AEC中间、AGC后及SDK提交音频按会话存储；新增AGC状态统计。Key为仓库外DOUBAO_API_KEY，豆包暂未迁移StepFun云端检索/联网搜索。历史时间戳结论如下。

本轮时间戳优化已收束，用户已取消原来的“接下来继续优化时间戳”要求。当前没有预设的下一项开发任务；接手后根据用户的新需求工作。以下是现状，不是待执行的优化计划。

- 项目目标：流式语音交互，以及“流式文本 → LLM 稀疏动作规划 → 文字锚点对齐 → 动作调度”。语音始终不等待动作；用户允许牺牲开头动作质量。
- 硬件约束：上肢有肘部，没有手部和头部自由度。动作提供开始时间；持续型动作另有持续时长，位姿型动作不需要。底层按上层指定的到位时刻平滑切换，是接口假设，尚未实测。
- Gesture 模块是在无机器人、无音频外设的服务器环境开发和验证的；当前本地工作区位于 G1 主机，但 gesture 执行器仍为模拟接口。历史宇树语音链路已有机器人验证，不能将服务器动作回放表述为现场验证。
- 已完成：`GuideBot/actions/` 的 JSON 动作注册、动态 prompt、稀疏 few-shot、DeepSeek 流式规划、开始/到位双文字锚点、对齐与模拟调度，以及可选 `--gestures` 接入。真实 DeepSeek 合成样例 21/21，未示范动作 12/12；执行端仍是模拟接口。
- 保留方案：FunASR INT8 单线程、同窗口 predictor 复用、完整前缀、step=.5s、tail=.1s、周期重同步关闭、结束全文修复。配置在 `GuideBot/actions/timing.py`，用于 `--gestures`；单独 `--timestamps` 默认参数未改。完整前缀不代表等待满窗口。
- 结果：17 组配置、51 次墙钟回放；固定完整音频 FP32 参考下，314/327 字同时满足“一字完整时长容差”和“参考起点前发布”。前两秒后为 295/303；8 处均为定位误差，不是发布迟到。该参考是模型输出，不是人工真值。
- 独立后台复核：同一 104 字录音两次分别 102/104、104/104 联合通过。第一轮中“中”预测准确但发布迟到85ms，“息”预测偏晚440ms；两次合计四个模拟动作均通过、误差20–60ms。使用缓存人工计划，不是实时 LLM 全链路验证。不能声称稳定全量实时达标。
- 最新验证：91 项无硬件测试通过。录音试听文件本身正常，用户已确认此前的近乎静音为其播放侧失误。

按需阅读：动作接口与运行方法见 `GuideBot/actions/README.md`；LLM 规划证据见 `test/experiments/reports/gesture-integration.md`；统筹框架与取消契约调查见 `test/docs/research/orchestration-options.md`；最终参数、失败边界与全部优化对照见 `test/experiments/reports/realtime-optimization.md`。下文保留历史硬件、依赖与实验背景，遇到日期或任务冲突以本节为准。

服务器环境：`/148Dataset/data-fang.kai/miniconda3/envs/GuideBot/bin/python`。密钥由当前用户配置加载，录音在仓库本地 `recordings/`；密钥、录音、模型与运行状态不上传 Git。迁移主机后应核实依赖位置，不能照搬原机器路径。

服务器续接补充：当前 `/148Dataset/data-fang.kai/projects/GuideBot/GuideBot-UniTree` 是无外设服务器，已建立命名 GuideBot 环境、校验 recordings 并完成三组离线回放。环境路径、依赖构建差异、57 项测试与参数比较见 `test/experiments/reports/server-timestamp-replay.md`。下文 `/home/fk` 与硬件配置仍描述原机器人，不能直接套用到服务器；在线默认参数尚未更改。

服务器第二轮：已接入真实 transcript delta、追加保留前缀及独立 `alignment.starts`，63 项测试通过。三段完整回复已回放，并实跑 Qwen3-ForcedAligner CPU 对照与不完整音频/错误文本探针。结论为稀疏动作尽力同步可行，但句首双锚点与冻结后的时间修订尚无严格保证；不等待语音。量化结果、外部模型位置、ASAPRealizer/Greta 参考及整体调度建议见 `test/experiments/reports/action-anchor-improvement.md`。LLM 与运动尚未接入；合成 delta 实验不可冒充历史真实增量回放。

## 最后确认：维护后的交接方式

2026-11-15 最新时间戳优化：继续前读 `test/experiments/reports/realtime-optimization.md`。已按固定 FP32 全音频参考、一字完整时长容差及真实发布期限，完成 17 组配置×3 完整回复=51 次墙钟回放，并复核两次真实后台进程。综合最佳为 INT8 单线程、同窗口 predictor 复用、完整前缀、step=.5/tail=.1、resync=0、final_repair=True，首发联合通过 314/327，仍未严格全量达标。配置在 `GuideBot/actions/timing.py`，已接到可选 `--gestures`；单独 `--timestamps` 默认仍 6/2/1。`window=120` 表示已有上限内完整前缀，不等 120 秒。FP32 ONNX 14 对输出一致，但墙钟总体未优于保留方案；起点游标、短窗、更多 tail、不减一计数均保留失败数据。91 项测试通过。真实后台复核 102/104 与104/104，两个人工计划各次均 2/2 命令、无压缩/跳过，四次动作误差20–60ms；不是现场或实时 LLM 验证。试听在 `~/.local/state/guidebot/gesture-best-prefix-verify-1/`：`actions-realtime.wav` 低音开始/高音到位，`realtime-markers.wav` 按实际可知时刻提示每个字，均不增加语音时长；参考版单列。不可用第二次全通过抹去第一轮失败。模型、依赖、实验输出在仓库外；无外设、未上传录音或密钥。

完全关闭重同步实验：继续调整该策略或评估试听前读 `test/experiments/reports/no-resync-replay.md`。离线 `gesture replay --no-resync` 关闭周期/冲突前缀修复和结束全文修复，线上默认未改。22.68s 样本起点 101/104、参考偏差 P95 690ms、最差首次发布落后 2.215s；本轮开启对照为 104/104、387ms、4.815s，两者都 2/2 模拟命令。缺失尾部“找他们”，无重同步不是准确到位保证。首次/末次起点插 150ms 静音的 WAV 位于 `~/.local/state/guidebot/gesture-no-resync/listen/`，新对照位于 `~/.local/state/guidebot/gesture-resync-control-60s/listen/`。86 项测试通过；回放仍为记录全文+缓存人工计划，无外设、无真实 LLM。

服务器第三轮（2026-11-15）：已在 `GuideBot/actions/` 实现 JSON 动作注册表、动态 Prompt、稀疏 few-shot、DeepSeek SSE 规划、双文字锚点解析及模拟调度，并接入可选 `--gestures` 会话事件。没有真实运动执行器。继续动作规划或运动接入前，阅读 `test/experiments/reports/gesture-integration.md` 与 `GuideBot/actions/README.md`。真实 DeepSeek 合成评估 21/21（未示范动作 12/12），首动作中位 0.793s；83 项测试通过。真实 PCM + FunASR + 人工缓存计划回放仅成功 1/2，另一个因前缀重同步长停顿错过期限。保持语音不等待，不能声称稳定实时或硬件到位已验证。服务器 Python 为 `/148Dataset/data-fang.kai/miniconda3/envs/GuideBot/bin/python`；当前用户 Key 配置为 `~/.config/deepseek/env`，需在启动 shell 中 source，勿打印内容。

用户会自行下载并把录音文件夹恢复到同一路径：`~/GuideBot-UniTree/recordings/`，本机绝对路径为 `/home/fk/GuideBot-UniTree/recordings/`。先检查 README.md、manifest.json、long-reply/、live-session/ 是否存在，并校验 manifest 中的文件 SHA256。

用户已经下载录音文件夹，不再修改下载内容。本文件是 GitHub 上的权威续接文档，不依赖 recordings/CONTINUE.md 或 recordings/handoff-reports/。两份实验报告在仓库 test/experiments/reports/。即使录音文件夹里存在旧文档，也以本文件为准。

已验证业务代码提交为 `9ca92f6`，本次仅在其后更新 GitHub 交接文档。五条录音的本地提交 `06e9b1f` 推送失败，用户明确取消录音上传，改为手动提供 recordings 文件夹。不要假定 GitHub 含录音，也不要重试上传该本地提交。

可直接以如下指令续接：“读取 ~/GuideBot-UniTree/AGENTS.md，并按文档继续。”该入口要求继续读取本文。本文保存了工作所需的状态、限制、操作方式与下一步，不是聊天全文。模型、SDK、密钥、Conda 和未选历史录音仍需检查是否保留，不能把交接文档当成这些资源的备份。

## 接手时的核实

根据用户的新任务核实当前主机、依赖与 Git 状态；涉及代码改动时，在 GuideBot 环境运行相应无硬件测试。历史实验无需自动重跑。报告继续区分首次结果与最终修复、模拟调度与真实硬件执行。

2026-11-17 本机 G1 工作区已接回 GitHub `main` 的 gesture 模块。当前主机有 G1 硬件，但该模块的执行端仍为模拟接口；此前服务器实验、API 测评和模拟回放不能视为本机现场 gesture 验证。动作系统状态与下一步见本节速读、`GuideBot/actions/README.md` 和 `test/experiments/reports/gesture-integration.md`。

本机时间戳窗口对照记录于 `test/experiments/reports/timestamp-window-tuning.md`：3 / 0.75 / 0.35 / 8 秒配置提高首发覆盖率至 187/197，但出现 4 次顺序冲突和 4 次游标丢失，未更改在线默认值。

## 用户约束与操作约定

- 中文沟通。业务代码位于 `GuideBot/conversation`；`GuideBot/agent` 仅有 `soul.md` 和 `knowledge/`。
- 使用命名 Conda 环境 GuideBot，每个用户自行安装依赖。当前解释器 `/home/fk/.conda/envs/GuideBot/bin/python`。不要在业务目录创建 .conda/venv，也不把 Conda 迁到 /opt。
- 共享 SDK 在 /opt，通过全用户 profile 提供路径。模型、编译产物、实验录音在仓库外。用户暂不需要 requirements.txt。
- 录音/播放均需用户知情手动按 Enter 开始，结束也按 Enter。Agent 可自主做无硬件测试和离线分析。
- 保留现有音频默认值；实验参数需显式说明。用户允许时间戳修订，但必须报告修订。
- 密钥曾误发到聊天；代码和文档不得包含其值。使用本地配置，不上传录音、云端同步状态或模型。
- 本次已获授权上传 GitHub；以后独立的发布任务按新请求处理。不要自动启动其他 agent。

## 代码职责

| 文件 | 职责 |
|---|---|
| conversation.py | CLI、start_conversation、可选先同步知识库、Enter 控制 |
| stepfun.py | 原生 WebSocket 实时协议、VAD 确认打断、播放和时间戳协调 |
| audio.py | 宇树 SDK 加载、UDP 麦克风、SDK 播放队列、可选 RMS gate、诊断；含旧 Speex 实验实现 |
| agc.py | WebRTC AGC2 流式处理与统计，所有 provider 共用 |
| localvqe.py | LocalVQE C API ctypes 绑定、带时间参考适配 |
| knowledge.py | soul 加载、SHA256 增量云端知识同步、可恢复状态 |
| timestamps.py | FunASR MonotonicAligner 窗口化增量对齐、独立进程和版本结果 |
| aec_test.py / echo_diagnostic.py | 历史 Speex/原始双轨诊断实验，不是在线默认 AEC |
| localvqe_test.py | 本地 LocalVQE 对照实验 |

在线使用 Python websocket-client 直接对接阶跃，不依赖最早试用的 Node SDK或 g1-audio-driver。未实现导航或机器人运动。

## 已验证语音链路

StepFun 模型 `stepaudio-3-realtime-preview`。16 kHz 单声道 PCM16 麦克风，经 LocalVQE v1.2 与 AGC2 后重采样到 24 kHz 上传；云端 24 kHz 回复转 16 kHz 送宇树 PlayStream。豆包输入保持16kHz。

麦克风来自 UDP `239.168.123.161:5555`，发送方 PC1 `192.168.123.161`，本地接口地址 `192.168.123.164`，SDK eth0。用户明确不需要把本地 IP 改为参数。不是四路原始 ADC：只有一路可用 PCM，固件内部 DSP 未确认。

官方助手需保持已验证可用的唤醒状态；早期全零包在官方语音恢复后消失。无法据此认定硬件故障。程序不改官方语音模式。官方语音和其他账户操作可能影响同一硬件资源；曾有 session_end 是其他账户截断，不是本程序错误。

当前默认 LocalVQE v1.2 + AGC2，RMS gate关闭；`--no-agc`才恢复−35 dBFS播放期间gate（20 ms RMS、6 dB滞回、200 ms保持）。额外AEC参考延迟0 ms，云端StepFun VAD energy 4999。诊断录音默认开启。SDK扬声器启动时设置100%并读回，播放PCM软件gain默认1.5。

候选 `speech_started` 不是确认打断：等待云端 interrupt 确认才停止旧回复；backchannel 保留播放。早期“自我打断”确实发生，硬门限及 LocalVQE 在用户体验中有效。Speex 降噪改善但残余人声可辨，已弃作在线默认；不要恢复旧路径。

## 本机依赖与恢复

| 内容 | 已验证位置 / 版本 |
|---|---|
| Python | 命名 Conda GuideBot；使用支持 audioop 的 Python（现有代码不能直接用 Python 3.13） |
| Unitree Python SDK | /opt/unitree_robotics/unitree_sdk2_python |
| Unitree C++ SDK | /opt/unitree_robotics/unitree_sdk2 |
| CycloneDDS | /opt/unitree_robotics/cyclonedds |
| Saxion 参考源 | /opt/unitree_robotics/unitree_converse/stt_node.py |
| LocalVQE | ~/.local/share/guidebot/deps/LocalVQE，commit 7f61cd05095d42e56a135b303f5bb4d761da22b9 |
| LocalVQE 动态库 | ggml/build/liblocalvqe.so，相对上述根目录 |
| LocalVQE 模型 | models/localvqe-v1.2-1.3M-f32.gguf |
| FunASR 模型 | ~/.local/share/guidebot/deps/funasr-fa-zh |
| 模型来源 | iic/speech_timestamp_prediction-v1-16k-offline，MonotonicAligner/SANMEncoder/CifPredictorV3 |

已装版本（环境快照，不是锁文件）：numpy 2.2.6、soundfile 0.13.1、requests 2.34.2、python-dotenv 1.0.1、websocket-client 1.8.0、FunASR 1.4.26、torch 2.5.1、scipy 1.15.3。还有 SDK Python 依赖及本机 libsndfile；旧 Speex 实验需要 libspeexdsp。新机器根据实际架构恢复，不能把这个表当成可直接解析的安装清单。

LocalVQE 源码：https://github.com/localai-org/LocalVQE 。优先保留当前已验证编译目录；新机器按固定 commit 的构建说明编译并验证 C API 符号。LOCALVQE_HOME / LOCALVQE_LIBRARY / LOCALVQE_MODEL / LOCALVQE_THREADS 可覆盖，默认 2 线程。若 /opt/localvqe 存在，代码优先该共享目录。

FunASR 模型可使用 `test/tools/models/download_funasr.py` 下载并核验服务端 SHA256；它会联网。G1_TIMESTAMP_MODEL 可覆盖路径。timestamps.py 直接用 torch encoder/CIF，不依赖 transformers 的模型加载路径。现有 transformers 会提示需要 torch>=2.6，但已验证此 aligner 可运行，不要仅因该警告盲目升级 torch。

`/etc/profile.d/guidebot-audio.sh` 已设 UNITREE_SDK_PATH、UNITREE_CPP_SDK_PATH、CYCLONEDDS_HOME、G1_MIC_CAPTURE_SOURCE，追加 SDK 到 PYTHONPATH、CycloneDDS/lib 到 LD_LIBRARY_PATH。新终端 source 此文件即可；它只提供路径，不激活 Conda。audio.py 也提供共享 SDK 默认查找路径。

密钥：`~/.config/guidebot/conversation.env` 中 STEP_SECRET，或环境 STEP_SECRET / STEP_API_KEY；GUIDEBOT_CONFIG_FILE 可覆盖。勿打印其内容。

运行状态：`~/.local/state/guidebot/conversation`，GUIDEBOT_STATE_DIR 可覆盖。知识库同步 manifest 包含私有云端 ID，留在状态目录；迁移后缺失应显式同步，而不是复制旧 ID 冒充已完成。knowledge.py 用相对路径与 SHA256 判增量，新增/修改文件有独立上传 ID，尽量保留知识库容器 ID，维护 pending/retired 状态与文件锁。正常会话默认只读取状态；`--sync-knowledge` 才先同步。

## 运行与检查

```bash
conda activate GuideBot
source /etc/profile.d/guidebot-audio.sh
python GuideBot/conversation/conversation.py --help
python -m unittest discover -s tests -v
# 需要网络/密钥，且会上传本地知识文本：
python GuideBot/conversation/conversation.py --sync-knowledge
# 实验性时间戳，Enter 开始/结束：
python GuideBot/conversation/conversation.py --timestamps
```

默认参数帮助以 CLI 为准。soul 每次启动读取，关联检索知识库；内容是示例/公开资料，真实企业名、设施位置和流程仍待用户提供运营资料。模型最终文本常先于 ASR-final 到达，这是独立云端事件流，不等同于播放完成或跨会话记忆。

## 时间戳当前实现与局限

`--timestamps` 默认关闭。精确复用 StreamingSpeaker.feed 返回的最终 PCM，后台 spawn 进程 2 CPU 线程；6 秒近期窗口、约 2 秒更新、1 秒尾部保留、约每 10 秒全前缀重同步；completed 时全段最终修复，incomplete/打断不修复。输入队列合并快照，避免逐项推理积压；队列溢出/初始化失败不应中断语音。

中间结果可修订；冲突顺序拒绝发布并安排修复。时间戳相对回复 PCM 起点，不是 DAC 时钟。中文按字，英文词和数字串按单元；index 从 0 起。模型主要使用文本长度，不做文本音素匹配：等长错误文本控制实验也能产生近似结果，必须保留这一限制。

保存 alignment.jsonl（版本、所有单元、修订、compute_seconds、估计播放位置）、alignment-worker.log。events.jsonl 与 audio-index.jsonl、microphone 原始/AEC/gated WAV、speaker WAV、result.json 联合分析。SDK 无真实结束回执，playback.drained_estimated 仅估计。

历史离线长音频用户已试听接受；这不代表首次流式结果准确。首次真实会话：3 轮，两完整一打断，无错误；14 次近期窗口计算中位 0.872 秒；长回复最终 104/104，按最终边界计只有 59/104 首次发布早于预计播放，最差落后 2.31 秒，最大单次修订 1.05 秒。完整结果比预计播完提前 3.55 秒，不能推论每个字都提前。详见现场报告。

窗口参数对照已完成，当前结论及续做建议见 `test/experiments/reports/timestamp-window-tuning.md`。时间戳不能保证 t>=0，也不增加播放缓冲；严格提前保证需要播放等待/缓冲策略，需另行讨论延迟取舍。

## 实验资产索引与保存边界

已归档到 Git 的测试和脚本：test/unit/conversation/test_streaming_timestamps.py；test/tools/timestamps 下的下载、回放、审阅脚本；test/docs/experiments 下两份结果报告。回放和审阅默认使用下列本机数据布局，可通过 GUIDEBOT_ALIGNMENT_DATA 指定包含 reply.wav、provenance.json 的回复实验目录。数据文件本身不在 Git 中。

本机现场数据：`~/.local/state/guidebot/conversation/realtime-1794538701387449792`。
此前长对话：`realtime-1794530321523229152`，长回复 ID `f1b32726-cda0-453a-8c76-ed204c6acb0f`。
完整实验根目录：`~/.local/state/guidebot/conversation/phrase-alignment/`；该回复子目录有 reply.wav、provenance.json、live-replay-validated/、关键词试听等。

维护交接时将 VAD、诊断、gate、知识同步、LocalVQE 和时间戳测试一起收录到 tests/，仓库内合计 55 项测试全部通过。LocalVQE NativeTests 会加载本机动态库与模型，但不录放音；恢复环境前缺少模型可能导致该测试失败。更早实验测试仍在状态目录 test/archive/。pytest 未安装，采用 unittest。

用户选择五条代表录音与必要日志，最终决定手动搬运 recordings/，详见 recordings/README.md。迁移后可用 long-reply/reply.wav 继续回放；GUIDEBOT_ALIGNMENT_DATA 设为该 long-reply 目录的绝对路径。其 provenance.json 的 source 为 recordings/long-reply，脚本须从仓库根运行才能正确解析相对路径。

其他录音、模型、原生库、Conda、密钥、私有同步状态未上传；硬件维护若会清空磁盘，需要用户另行保存这些资产。根目录 zero_shot_prompt.wav 是用户提供测试音频，保留本机，已忽略；老实验默认路径指向它，缺失时用 --source 指定新音频。

参考：https://platform.stepfun.com/docs/zh/api-reference/realtime/chat 、https://github.com/modelscope/FunASR/blob/main/funasr/models/monotonic_aligner/model.py 、https://github.com/SaxionMechatronics/unitree_converse 。
