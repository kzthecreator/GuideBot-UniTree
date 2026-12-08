---
title: Qwen Audio 3.1 Realtime Flash接入规划
file: qwen-audio31-realtime-plan
style: off
---

## 目标与当前状态

接入确切模型qwen-audio-3.1-realtime-flash，先作为conversation与tour的可选服务商，StepFun仍为默认。当前仅完成官方资料核验和方案，未写运行适配器、未切供应商、未调用收费推理API、未修改依赖、未启动现场设备。

用户提供的官方模型页：https://help.aliyun.com/zh/model-studio/qwen-audio-3-1-realtime-flash 。它属于Qwen-Audio系列，不能用Qwen-Omni的工具/搜索限制或参数替代。

## 已确认的官方能力

| 项目 | 官方说明 | 接入含义 |
| --- | --- | --- |
| 模型ID | qwen-audio-3.1-realtime-flash | 不替换成Omni、ASR或TTS模型 |
| 接口 | WebSocket、WebRTC、AOQ | 首版用现有websockets库直连，无需先安装DashScope SDK |
| 输入音频 | pcm，16kHz、16bit、单声道 | 前端16k处理后直接上传，不沿用StepFun的16→24k上传转换 |
| 输出音频 | pcm，24kHz、16bit、单声道 | 复用现有24k→16k重采样与G1 SDK播放 |
| 自动判停 | server_vad、smart_turn、smart_turn_v2 | 默认候选smart_turn_v2，与本地VAD强制提交分开 |
| 手动提交 | turn_detection=null，commit后response.create | 可映射已有force-submit选项；自动模式忽略commit |
| 联网 | enable_search=true | 可用原生搜索，search_options.enable_source=true请求来源 |
| 工具 | Function Calling，且可与内置搜索共存 | 允许本地工具，但首版不默认同时启用两套搜索 |
| 音色 | 默认longanqian_v3.1 | Qwen单独配置，不能传StepFun的jingdiannvsheng |
| 语速 | speech_rate范围0.5–2.0，默认1.0 | 可原生试1.2或1.4，不改采样率，不先加本地变速 |
| 云端语音打断 | Flash专属页标“不支持” | 本地唤醒/Enter停播保留，不依赖云端自主打断 |
| 历史音频 | 最多50轮、累计300秒音频历史 | 不能将大token窗口误当无限音频历史 |

来源：[模型页](https://help.aliyun.com/zh/model-studio/qwen-audio-3-1-realtime-flash)、[实时指南](https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-user-guides)、[客户端事件](https://help.aliyun.com/zh/model-studio/fun-audiochat-client-events)。官方文档能力不代表本账户已获权限，也不代表语速、识别或搜索效果已测量。

## 音频及状态链路

```flow
M260C 16k采集 -> 现有前端
现有前端 -> DPDFNet -> AGC -> Qwen协议适配: 16k，20ms包
Qwen协议适配 -> smart_turn_v2: 云端自动判停
smart_turn_v2 -> Qwen回复: 24k PCM与文本
Qwen回复 -> 现有重采样: 24k→16k
现有重采样 -> G1播放
导览本地唤醒或Enter -> 本地停播与旧响应隔离
本地停播与旧响应隔离 -> 进入Qwen收听
```

采音、静息SeACo唤醒、DPDFNet、AGC、缺口处理、Enter复盘标记、ROS资源授权继续共用。唤醒关键词仍从当前配置读取，不在新provider里写死“小创”。普通对话继续播放期间不收音/不打断；导览只有被打断后才处理问题。导览AEC仍只作用于需要检测打断的播放期，问题聆听不加AEC。

PCM不带WAV头；每个20ms输入包仍为640字节。输出的24k PCM必须实际转换到16k再送SDK，不能只改声明、WAV头或播放时钟。音频时长与频率要在适配测试中再次核对。

## 自动判停和打断策略

首版默认候选smart_turn_v2，理由是官方推荐且更重视上下文完整性；它不是“本地静音1秒”。保留可选server_vad做声学判停对照，首轮建议silence_duration_ms=800、threshold=0.5，均明确记录。smart模式中silence_duration_ms无效，不能给用户一个看似有效的静音时长开关。Qwen阈值范围[-1,1]，不直接复用现有StepFun的vad-energy=4999。

若开启force-submit，则turn_detection=null，由本地VAD结束后发送commit＋response.create，Enter仍只记录发言。自动模式不混发commit。首版以自动模式验收，不把不同判停策略混进同一实验条件。

Flash专属页与系列通用打断说明存在差异：前者明确“不支持语音打断”，后者描述VAD打断和response.cancel。以专属页的限制为准，不承诺云端自动barge-in。现有本地导览打断不依赖这项能力：先立即停止本地播放并作废旧response_id，有进行中的推理时尝试显式response.cancel，忽略已隔离响应的迟到音频；如显式取消不适用于该模型，验证后采取关闭旧连接、新会话收听的路径。没有进行中推理时不要盲发cancel导致错误。

点位、续讲位置和动作仍归本地控制器；每次导览提问注入最新点位与播放器快照，不能让模型自行朗读续讲稿或控制导航。新provider不重生成预录导览，不变更现有动作文件。

## 联网搜索方案

建议Qwen首轮使用原生搜索：enable_search=true并请求来源，避免换语音模型后仍必须持有StepFun搜索key。保留你所写web_research的回答风格；原生搜索是另一种检索实现，不能称与StepFun工具链完全相同。

若后续要做“只比较语音模型”的对照，可选工具模式：Qwen调用你现有web_search工具，程序仍调用StepFun搜索API、用STEP_SECRET鉴权，然后回传function_call_output并response.create。不能把Qwen密钥传给StepFun搜索，也不能声称web_research已成为阿里云原生搜索。

首版拟新增search_mode=native/tool/off，默认native。虽然官方支持native+tools共存，默认不同时启用内置搜索和外部web_search，避免一次问题重复搜索。普通动作/业务工具与搜索工具分别注册；仅声明工具不代表真正执行，日志保存调用、来源及错误。你提供的web_research文件保持原样，不根据回复好坏修改它或自动补跑实验。

## 代码和目录分工（拟新增，尚未实现）

| 位置 | 计划职责 |
| --- | --- |
| GuideBot/conversation/providers/qwen_m260c.py | Qwen配置/鉴权、会话握手、输入提交、下行事件归一化与错误脱敏 |
| GuideBot/task/guide/qwen.py | 复用现有导览本地控制、M260C和续讲状态，只换云端适配 |
| GuideBot/conversation/providers/qwen/config/realtime.json | 模型、音色、speech_rate、turn模式、搜索模式的非密钥配置 |
| runtime/app/launcher.py | --voice-provider增加qwen，保持默认stepfun |
| runtime/app/services.py、conversation/session.py | 两服务显式路由Qwen，避免落入旧StepFun分支或请求StepFun密钥 |
| test/unit/conversation/test_qwen_m260c.py | 假WebSocket事件回放、音频格式、判停/提交、工具闭环、错误/取消/迟到事件 |
| test/unit/tour/test_qwen_tour.py | 导览两种打断、回答后续讲、切点隔离、动作/音频归属 |

复用已有M260C公共基础，但不继承StepFun专有鉴权、上传24k重采样或固定音色校验。Qwen语音配置独立于当前GuideBot/speech.py的StepFun音色与speed=1.0约束，不为新增模型放松旧模型的参数校验。不进行与接入无关的大重构。

将Qwen response.audio.delta/response.audio_transcript.*、用户转录、response.done映射到现有内部事件。音频/转录事件允许乱序，晚到的旧ASR不能关闭新一轮聆听。云端音频完成与物理播放完成继续分开处理。工具调用完成前不能把过渡播报视为整轮回答结束。

## 配置与接入地址（拟新增）

在本机Git外conversation.env保存QWEN_API_KEY（项目自定义别名，不是要求分享密钥）、QWEN_WORKSPACE_ID、QWEN_REGION；地区首选与账户已开通的地域一致。Qwen配置单独读取，不能调用现有load_secret()而意外读取STEP_SECRET。

官方推荐WebSocket地址：

```text
北京：wss://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash
新加坡：wss://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime?model=qwen-audio-3.1-realtime-flash
Authorization: Bearer <对应地域的API Key>
```

来源：[模型系列WebSocket接入](https://help.aliyun.com/zh/model-studio/audio-realtime-websocket-access)。现有DashScope旧域名仍可使用，首版按官方推荐域名配置；账号地域、WorkspaceId和实际权限待用户配置及后续授权握手验证。无需在聊天中发密钥。

计划配置示意，不是已生效配置：

```json
{
  "model": "qwen-audio-3.1-realtime-flash",
  "voice": "longanqian_v3.1",
  "speech_rate": 1.0,
  "turn_detection": {"type": "smart_turn_v2", "threshold": 0.5},
  "search_mode": "native",
  "enable_search": true,
  "search_options": {"enable_source": true},
  "input_audio_format": "pcm",
  "output_audio_format": "pcm"
}
```

本地search_mode要映射为协议字段，不能原样发送到云端。speech_rate首轮固定1.0供可比基线；之后可明确选1.2或1.4试听，不用修改采样率实现加速。增加参数不等于真实语速效果已验证。

## 实施及验收顺序

1. 配置/协议适配：不改默认服务商，完成事件归一化、采样率/时长/音调探针、资源关闭和凭据脱敏测试。
2. 假WebSocket验收：验证session.updated配置、自动与手动提交互斥、工具回传/response.create、迟到ASR和取消隔离、导览续讲/切点/动作归属。不自动启动硬件。
3. 账户已配置且明确执行模型测试后，先做一次真实握手及短音频回放，核实模型ID/音色/判停/语速/搜索参数接受情况。公网页规格不能代替账户可用性。
4. 冻结代码、prompt、音色/语速、判停与搜索配置，先跑已有5道联网录音，再规划20题完整对照。每条件只跑一次，不因回答不满意改代码重跑；程序错误/中止要保留并告知，不能偷偷替换失败数据。
5. 20题保留顺序与追问上下文，回复期间暂停源时间轴，尾键只事后计时、末尾同场景背景15秒。不按标定句尾强制提交。历史日期明确固定，不能把旧录音的“今天”冒充当前查询。
6. 核对50轮/300秒音频历史预算。20题原输入约196秒，再加云端回复可能超出预算；必须先确认服务端裁剪机制并记录截断/重连，不能静默删题、重置上下文后报告同条件成功率。
7. 用户Enter授权进行conversation和tour现场验收。只有验收通过并由用户决定采用后，才考虑更改默认provider。

统计继续包含每题是否回答、首包等待、完整回复、任务完成及未确认理由；新增自然说话速度、原生speech_rate效果、搜索来源、每轮提交/判停模式、历史预算情况。收到回复不等于正确完成，也不因服务器过滤噪音就自动判用户没说话。

**后续命令形态（尚不可运行）**

```bash
python main.py --service conversation --voice-provider qwen
python main.py --service tour --voice-provider qwen
```

实际实现前还需要本机Qwen凭据、地域和WorkspaceId。当前无需停止或替换正在使用的StepFun服务。

**官方依据与核查边界**

[模型专属页](https://help.aliyun.com/zh/model-studio/qwen-audio-3-1-realtime-flash)

[实时语音指南](https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-user-guides)

[WebSocket接口](https://help.aliyun.com/zh/model-studio/audio-realtime-websocket-access)

[客户端事件与speech_rate](https://help.aliyun.com/zh/model-studio/fun-audiochat-client-events)

[本仓库官方资料审计](/home/fk/GuideBot-UniTree/test/docs/research/qwen-realtime-official-sources-20261207.md)

截至本次仅公开文档GET核验；未调用模型API、未安装SDK、未读取或修改密钥、未执行模型回放或现场播放。规划不构成语速、识别、搜索准确率、首包时延或打断兼容性已验证。
