> 2026-12-08 整合后的正式入口、配置位置与验收以[三任务整合验收](competition-acceptance-20261208.md)为准。本页保留对应诊断与历史行为说明。

> 当前正式规则：实时入口固定0.7秒；正式导览、网页编排及验收按相邻姿态计算0.5～1秒。关键词不移动，冲突不通过压短建议过渡解决。核心下限和无最低末帧保持规则沿用。

# 语音交互与导览服务

> 2026-12-05：已正式启用用户确认的46句独立续讲切点，不再固定前取0.25秒或缺句退回前一句。
> 正式导览使用豆包语音、语速0、连续开场及100个离线动作。
> 当前启动和配置以[正式导览说明](tour-versions.md)为准；下方日期化验收记录保留为历史资料。

唯一启动入口仍为 `main.py`。不加 `--service` 会显示业务选择菜单；选好后仍需按 Enter 才启用麦克风和扬声器。普通问答空回车停止；当前豆包导览运行中空回车代替唤醒词打断，`stop`并回车退出。

```bash
conda activate GuideBot
python main.py --service conversation
python main.py --service tour
```

语音交互读取 `developer/conversation/prompt.md` 及其知识库。导览读取 `GuideBot/task/guide/config/prompt.md` 和 `context_template.md`，不叠加自由对话人设或其云知识库。

## 配置与离线准备

- `GuideBot/task/guide/config/points.json`：讲解点 `id/name/script`，数组顺序就是讲解顺序。当前保留用户编辑的宇树 G1 点位。
- `prompt.md`：导览问答要求，全部可见。
- `context_template.md`：实际发送模型的点位、已讲片段和未完成片段模板，全部可见。
- `speech.json`：TTS 模型、音色、语速、WAV/24kHz及分段长度。当前为 `seeduplex-1.2.6.1`、`zh_female_vv_uranus_bigtts`、原生语速0，使用人工确认的11个播放片段。

先检查，再生成：

```bash
python test/tools/tour/prepare.py --dry-run
python test/tools/tour/prepare.py
python test/tools/guidebot_preflight.py --service tour
python main.py --service tour
```

`--dry-run` 不读取密钥、不联网、不写资产、不启动设备。当前实际准备命令仅导入已生成、已对齐的豆包录音，不调用StepFun或其他TTS，不会播放。修改讲解词、顺序或音色后须重新准备，运行时不默默使用过期版本。

每个片段按文本/模型/音色/参数/切分版本缓存。重试会复用已成功片段，仅完整成功后发布新bundle；运行中冻结使用同一版本。wav必须是24kHz单声道PCM16，加载时校验音频摘要。若已发布bundle损坏，预检拒绝启动；可移走对应bundle目录后重新准备，保留cache可避免再次合成。

数据位置：

```text
~/.local/share/guidebot/tours/
  cache/<segment_hash>.wav
  bundles/<bundle_id>/
    manifest.json
    audio/<segment_hash>.wav
~/.local/state/guidebot/ros2/foxy-*/session/
  tour-events.jsonl
  tour-checkpoint.json
  events.jsonl
  result.json
```

资产根目录支持 `XDG_DATA_HOME`；会话日志沿用现有ROS托管目录。导览检查点用于定位进度与问题，目前不自动跨进程续播，重启从首点开始。音频、凭据与同步状态均不进入Git。

## 运行和状态机

状态机在 `GuideBot/task/guide/controller.py`，不直接执行HTTP、文件读取或硬件操作；`session.py` 负责事件消费与调用适配器，`navigation.py` 是人工导航适配器。

```mermaid
stateDiagram-v2
    [*] --> READY
    READY --> NARRATING: Enter启动且会话就绪
    NARRATING --> NAVIGATING: 点位最后片段排空
    NAVIGATING --> NARRATING: 人工确认匹配的到达事件
    NARRATING --> COMPLETED: 最后一个点播完
    NARRATING --> PAUSED: 明确暂停或回答失败
    NAVIGATING --> PAUSED: 暂停或导航失败
    PAUSED --> NARRATING: 继续讲解
```

交互状态独立为 `LISTENING / INTERRUPT_PENDING / ANSWERING`。播放讲解时仍持续上传麦克风，LocalVQE与AGC设置沿用正式前端。讲解和回答共用播放器和AEC参考，不同时播放两条声音。

候选人声 speech_started 时继续当前播放，与语音对话服务一致。只有云端 speech_interrupted 确认打断才停止输出，麦克风继续上传。未经确认的云端回答不进入播放；候选超时或 backchannel 不停止或重播讲解。确认后模型结合当前点位上下文回答；确认后长时间无回答、回答为空或失败则暂停，等待人工处理。离线本地讲解能否收到云端确认事件仍需实机验收，不使用候选事件兜底打断。

保存当前片段游标，最新回答的云端生成与本地播放均完成后，从被打断片段开头续讲，不重播整点。重复插话会丢弃旧回答；旧播放完成与旧到达事件不能推进新状态。

当前上下文包含当前点的完整讲解词，以及其它点的名称。不会自动把其它点全文或自由对话知识库塞给模型；跨点事实不足时应明确无法确认。问答准确性仍需实际场景验收。

## 人工到达和暂停

当前没有真实导航动作。首点假设机器人已就位；当前点播完后显示下一点，等待在同一终端输入：

```text
status
arrived 下一个点的ID
pause
resume
```

例如目标ID为 `point_1` 时输入 `arrived point_1`。可加任务ID做额外校验：`arrived point_1 nav-...`。未等待该目标时确认会被拒绝，不会自动跳点。

这些命令按 Enter 提交，只有空行 Enter 才退出。问答期间确认到达会先记录到达，回答排空后才讲下一点。当前只有一个注册点，播完进入COMPLETED，仍可提问，空行Enter退出。

也支持完整、明确的口头指令：`暂停`、`暂停讲解`、`停一下`、`不要说了`、`停止讲解`，以及 `继续`、`继续讲解`、`接着讲`。程序根据最终转写的整句匹配，不把“不要暂停讲解”误当作暂停。未列出的措辞由模型回答，但不保证改变本地流程；终端控制可作为确定入口。

## 当前边界

- 导览默认语音；加 `--gestures` 模拟动作或 `--gesture-backend unitree` 真机上肢。`--sync-knowledge` 仍不适用，底盘仍为人工到点。
- 本地讲解离线播放，云端TTS准备和实时问答仍需联网；Realtime断线沿用已有会话失败清理机制，需要重新启动。
- 现有SDK没有设备播放结束回执，控制器使用 `playback.drained_estimated`。`response.done` 不能替代播放排空。不能承诺字级续播；长句超过分段上限时从当前片段开头续播。
- 当前导航只等人工到达。真实底盘接入前，须独立验证排空误差、导航策略和到达回执。
- 导览固定200ms播放提交块以改善打断粒度；这是提交块长度，不是已实测的打断时延。当前豆包问答音色与语速绑定到音频包；离线音色由speech.json决定，修改后须重新生成并对齐。
- 所有运行所需静态提示词和上下文模板在用户目录；后台不附加隐藏角色或流程提示词。

## 验证记录（2026-11-26）

- 离线软件测试覆盖分段、缓存、合成失败重试、原子发布、改稿失效、音频损坏、双服务入口、句首续讲、重复插话、生成/播放结束乱序、问答期间到达、暂停与事件隔离。
- 实际使用StepFun TTS生成当前1个点的4个片段，合计30.48秒；WAV参数和摘要校验通过。第二次dry-run应显示to_generate=0。
- 实际建立无音频输入的Realtime会话，服务端确认 `stepaudio-3-realtime-preview / cixingnansheng / server_vad`，未绑定检索知识库。此检查不证明实际ASR、回声抑制或插话效果。
- 未启动麦克风、扬声器、DDS连接或运动，未做真机听感与打断时延测试。

人工验收顺序：启动tour并按Enter → 首段讲解时提问 → 确认只有一个回答音源 → 回答结束后从当前片段开头续讲 → 尝试“暂停讲解”和“继续讲解” → 添加第二点并重新准备后确认必须人工到达才开始下一点 → 空行Enter退出。

## 官方接口依据

2026-11-26读取：

- [StepFun TTS接口](https://platform.stepfun.com/docs/zh/api-reference/audio/create-audio)：`POST /v1/audio/speech`，单次input最多1000字符，支持WAV和24000Hz。`stepaudio-3-tts` 中英文括号 `()` 内容被作为指令、不发音，编写讲解词时注意其官方约定。
- [官方音色查询](https://platform.stepfun.com/docs/zh/api-reference/audio/system-voices)：支持按模型查询，示例列出 `cixingnansheng`。
- [Realtime接口](https://platform.stepfun.com/docs/zh/api-reference/realtime/chat)：session.update instructions、server_vad、response.cancel及转写事件。
- [Realtime指南](https://platform.stepfun.com/docs/zh/guides/developer/realtime)：server VAD自动响应，生成结束和播放完成应分别处理。


## 启动后立即停止问题的修复（2026-11-26）

ROS管理器除了检查资源worker，还会检查 `host.sock` 心跳端点。导览最初未创建该端点，导致首次巡检就关闭会话；日志中的 `server_vad` 实际是清理时的默认标签，并不代表用户插话。

纯语音模式VoiceWorker在启动tour前创建独立 `HostLifecycleEndpoint`，只提供带session/generation校验的生命周期接口，拒绝动作执行，不初始化动作LLM或运动SDK。退出清理会释放端点。ROS记录健康检查失败的具体环节；重复停止保持幂等，暂时忙碌时会重试，清理错误不再覆盖主错误。

离线真ROS验收（内部本机回环DDS；假语音、无云调用或机器人DDS）：

```bash
python test/integration/ros2/tour_lifecycle_acceptance.py
python test/integration/ros2/tour_lifecycle_acceptance.py --fail-host
```

前者检查连续健康巡检、状态查询和重复停止；后者故意关闭host端点，检查会话仍会被正确判为fault并停止。对应证据见 `test/experiments/reports/tour-voice-20261126/host-lifecycle-fix.json`。设备音频仍需用户按Enter验收。

## 关键帧手势接入（2026-11-27）

```bash
python test/tools/tour/prepare.py --dry-run
python test/tools/tour/prepare.py --gestures
python main.py --service tour --gestures
# 现场确认后，可改为真机上肢：
python main.py --service tour --gesture-backend unitree
```

准备命令显式调用云端TTS/DeepSeek；离线完整对齐使用本地GPU。每个可恢复讲解片段生成关键帧计划，保存在音频bundle旁的 `gestures.json`。现有音频不会自动具备动作计划，必须显式准备。

运行时不生成离线计划、不延迟语音。计划缺失、过期或非法会提示并禁用该bundle的离线动作。签名覆盖音频、离线Prompt、动作说明和轨迹，加载时重新验证时间轴/边界/互斥。插话回复使用在线流式规划和GPU标点窗。只有云端确认才打断，回复后沿现有状态机从片段边界续讲，旧回复计划不会进入新播放。

手势模式使用ROSGestureService拥有host端点；纯语音才使用HostLifecycleEndpoint，不重复绑定同一socket。未完成新资产的本机真机验收。

## 固定开场人工规划（2026-12-02）

`GuideBot/task/guide/config/motion_plans/point_0.json` 是开场 V3 的确定稿，含分段文本、
文字时间锚点、六次动作调用及轨迹版本。`R_Upright_Split` 使用当前三帧录制，
frame 0 对齐“整体情况”、frame 2 对齐“入驻企业”，frame 1 为过渡。
音源在 `~/.local/share/guidebot/tours/sources/opening-v3/`，不进入 Git。
其他电脑需复制匹配的音源，或复制完整已发布 bundle。

`python test/tools/tour/prepare.py` 会优先导入人工稿的音频并发布 `gestures.json`，
不为人工稿调用动作 LLM 或对齐模型。其他未指定动作稿的点位生成正常 TTS，
此次发布的这些点位动作计划为空。显式 `--gestures` 才会为其生成模型动作。
人工稿即使使用 `--gestures` 也保持原稿，不由模型覆盖。

固定开场按五个完整句子分段：问候、欢迎、自介、流程、邀请提问。
插话后从被打断句子的开头恢复，已完成句子不重播。
源音频 5.2 秒处增加 100ms 静音；五句前置准备静音分别为
0、510、1301、930、200ms，各句尾部保留 100ms 余量。
这些静音供完整动作提前准备，语音内容和语速不变。
这是正式导览分段版本，与单条连续演练的姿态过渡不完全相同，需再次实机验收。

运行：`python main.py --service tour --gesture-backend unitree`，按 Enter 才启用设备。
讲解只提交 prepared 计划，不做实时动作规划；插话问答仍沿用实时会话。
恢复从当前句开头重播并重新执行该句动作，不承诺字级无重复恢复。
修改讲稿、动作版本或手工时间轴后需要重新准备；动作稿不匹配时拒绝启动。

## 统一女声开场（2026-12-02）

当前开场改为jingdiannvsheng、speed=1.0，音源opening-unified-female-v1/audio.wav，17.321秒。原五句、六动作保留，FunASR时间戳重算并补动作准备静音；point_0人工计划和bundle已更新，旧opening-v3不再引用。GuideBot/task/guide/config/speech.json同时控制导览、平时交互和素材工具；冲突音色/语速参数拒绝，STEP_VOICE不覆盖。实时会话发送speed=1.0，服务端接受但未回显该字段，实际语速需试听核对。

第二段沙盘前18个审阅片段、43次动作，全文不变，语音193.12秒。审阅规划在GuideBot/task/guide/config/review/，尚未接入正式point_1运行。回放页保留播放器、时间线、逐字和动作锚点跳转。完整轨迹检测原有6处问题已通过删减5次调用、改横扫为单锚点解决，当前无时间冲突；不代表真机验收。

## 第二段接入正式导览（2026-12-02）

point_1人工计划已发布：GuideBot/task/guide/config/motion_plans/point_1.json。采用已确认的女声1.0、193.12秒、43动作，横扫版本6。18个细分审阅单元合并为7个不跨越动作窗口的正式片段，音频逐字节及动作绝对起止时间与独立演练一致，不增加静音。插话后从当前正式片段开头恢复。bundle a1f6b5ecc8d61107b5f99c56a8a062ae0a590d95a972fab7686b9de6f2e39676。
