> 2026-12-08 供应商目录与提示词已统一：任务配置在 `GuideBot/task/{consultant,guide}/providers/{qwen,stepfun,doubao}/`；云端实现和音色参数在 `GuideBot/conversation/providers/`。每个任务供应商的 `prompt.md` 是完整业务指令，不再运行时抽取知识库或追加续讲规则。下文旧实验说明不代表新入口；当前验收见 [三任务说明](test/docs/competition-acceptance-20261208.md)。

# GuideBot-UniTree

当前正式入口已整合为三任务：`python main.py` 顺序执行任务一→二→三，`--task 1/2/3` 独立运行。`--no-motion` 仅关闭实时回复的LLM手势规划，导航和预录动作照常。API默认读取本机共享 `/opt/api_keys`。首次使用先运行 `python main.py --check`；任务一、三讲稿及现场点位仍待配置。

[当前配置与验收流程](test/docs/competition-acceptance-20261208.md) · [安装环境](test/docs/setup.md)。下文保留原对话/导览诊断功能说明。

宇树 G1 导览机器人：普通对话与导览均默认Qwen，M260C 六麦、G1 SDK 播放，以及统一的动作与导览。
静息语音唤醒，聆听DPDFNet→AGC→Qwen smart_turn_v2自动判停，使用Qwen原生联网搜索；导览播放期LocalVQE v1.4用于打断。

```bash
conda activate GuideBot
python main.py
# 不保存音频，仍保存事件、错误和会话结果
python main.py --no-diagnose-audio
# 可选时间戳、动作规划（模拟执行）
python main.py --gestures
```

普通对话按 Enter 开始、说“小创”唤醒；聆听时空回车仅标记发言开始/结束，stop或Ctrl+C停止。导览选点位并回车启动，讲解/回答中说“小创”或空回车打断，stop回车退出。
需要本机 Foxy、SDK、外部模型和 Python3.8 GuideBot 环境。普通StepFun对话与豆包均直接使用本地园区资料；StepFun不再强制依赖旧知识库同步缓存。当前默认链路的测试命令见 [Qwen现场验收与语速配置](test/docs/qwen-default-acceptance.md)。

## 本机其他账户首次安装

fork/clone 后运行：

```bash
source /opt/conda/etc/profile.d/conda.sh
conda env create -f environment.yml
conda activate GuideBot
python test/tools/deployment/setup.py install
```

脚本从本机 `/var/tmp/guidebot-runtime` 校验并安装模型和音频原生库，
安装当前 Python 3.8 固定依赖，构建本账户的运动程序与 ROS 接口。
本机API密钥共用 `/opt/api_keys`，无需各账户重新填写；默认任务使用本地prompt和知识资料，不要求旧知识库同步。
完整步骤见[安装与环境恢复](test/docs/setup.md)。Python 依赖仅使用 `requirements.txt`。

## 边说边动（手动真机试验）

先开启 G1 运控模式并关闭旧运动服务。在仓库根目录使用单终端：

```bash
python main.py --gesture-backend unitree
```

按 Enter 后自动启动运动子进程、接管上肢并连接语音；再次 Enter 停止并释放。
实时对话默认使用已验收的原结束时间截断策略：已过原动作结束时刻则跳过，否则仅执行剩余窗口，到原结束时刻发停止请求，不后延。B_Lateral_Beat从实时规划可见库排除。停止仍含IPC和制动延迟。
不要同时手动运行运动服务。原 `--skip-joint-limits` 参数已移除，使用 fork 的 URDF 范围审计配置。
豆包需配置 `SEEDUPLEX_API_KEY` 或应用凭据；动作默认使用 DeepSeek API，另需 `DEEPSEEK_API_KEY`。可选本地 Qwen 的安装见 test/docs/setup.md。默认录音保留。
动作库已迁入 feature/streaming-gesture-narration 的资产与验收元数据，当前24个动作可供选择。
LLM只接收完整可见Prompt、后台动作表和原文段，流式返回动作、真实帧号及原文引用。
本地GPU标点窗提供时间戳，编译为1秒入口、批准核心与保持；音频不等规划或时间戳。
入口已过或预算不足就跳过，不补做或压缩核心；同轮动作串行，冲突候选跳过，用户确认打断仍取消。
本地状态分为倾听和说话：倾听请求neutral，播放开始后才执行LLM队列。
确认打断或预计播完时取消当前队列并回neutral；云端response.done不结束说话。
文本可提前规划，但播放前不执行；过期回复和迟到结果不能恢复动作。
播完沿用播放时长估计，SDK没有设备结束回执。

序列起步时，14个手臂关节最大实测／指令偏差超过0.3rad才拒绝，包括neutral。
此前现场约0.0357rad偏差现可通过此检查；实际动作效果仍待真机验收。

不加参数先选择语音交互或导览；`--service conversation` 直接选择原纯语音业务，`--gestures` 为模拟动作。
原有目录与 LocalVQE v1.2 → AGC2 语音完整保留。
详细适配与验证见 [fork逻辑接入](test/experiments/reports/fork-logic-preserved-layout-20261124.md)。

## 导览服务

```bash
python test/tools/tour/prepare.py --dry-run
python test/tools/tour/prepare.py  # 注册已确认的豆包录音与离线动作，不播放
python main.py --service tour
```

当前正式导览使用豆包同款音色、语速0和连续开场。真机完整语音/动作入口为
`bash test/tools/tour/run.sh`；说“小创小创”打断，问答后按句续讲。
只提供人工到达确认，不启动自主导航。详见 [当前导览说明](test/docs/tour-versions.md)。

实验室地图与雷达定位使用[原仓库 RViz＋标准 AMCL](test/docs/rviz-navigation.md)，支持录制回放和按 Enter 启动实时定位。当前为只读定位验证，尚未接通自主行走。

## 共享M260C语音前端

唯一正式入口为根目录 `main.py`。普通对话静息时固定 DPDFNet → SeACo，两秒窗、一秒步长，不加VAD门控或AGC；唤醒并问候后开始聆听。普通对话回复期间不打断、不运行AEC。

聆听问题默认DPDFNet→AGC2→Qwen云端自动判停，普通对话与导览被打断后的提问使用同一M260C前端。固定20ms/640字节处理与分包，Qwen原生16kHz上传、24kHz回复（播放前正确重采样）。StepFun备用入口上行连续重采样24kHz。没有SenseVoice校验或本地VAD强制提交；默认`--no-force-submit`。等待回答时关闭麦克风处理与上传，不额外运行语音唤醒。

导览实际播放时，成功提交的播放参考进入LocalVQE v1.4，再送SeACo识别“小创”；空回车也可打断。播放打断分支不加降噪、AGC或VAD门控。问答结束由本地控制器续讲，预录讲解不重新生成，动作/点位/片段续播逻辑保留。

普通对话与导览均默认`--voice-provider qwen`。Qwen使用原生联网搜索；显式`--voice-provider stepfun`保留用户新版web_research。Qwen音色、语速、判停和搜索开关见`GuideBot/conversation/providers/qwen/config/realtime.json`，语速`speech_rate`为0.5—2.0，改后重启会话；不改变已录制导览讲稿。显式`--voice-provider doubao`仍保留豆包原声聆听；AEC线程配置仍见`GuideBot/conversation/config/frontend/audio.json`。模型、SDK、凭据与录音在Git外。现场命令与验收见[默认链路验收](test/docs/qwen-default-acceptance.md)。

实时测试显式提交：`python main.py --service conversation --voice-provider stepfun --force-submit`。按Enter授权、说“小创”，问候播完再提问。前端处理后的音频实时上传，本地Silero VAD检测到人声后连续约500ms静音提交；StepFun关闭server_vad，依次发送`input_audio_buffer.commit`、`response.create`。**回车始终只作发言标记，不控制提交**。用`--no-force-submit`回到云端自动判停（默认）。豆包开启时仅发送commit，不发送response.create，也不关闭其云端判停；不能保证强制出答。

本地VAD使用已有sherpa-onnx与外部模型`~/.local/share/guidebot/deps/seed-duplex-models/silero_vad.onnx`，可用`GUIDEBOT_VAD_MODEL`覆盖；缺失时明确报错，不自动下载。阈值0.5、最短人声250ms、静音500ms、连续人声最长30s分段。弱语音可能漏检；旧7段默认阈值离线片段测试漏掉#5，之前已知句尾的7/7回复不能当作实时VAD成功率。

## 可调参数与配置

| 参数 | 用途 |
| --- | --- |
| `--service conversation/tour` | 自由语音交互或离线讲解＋在线问答；省略时显示菜单 |
| `--voice-provider qwen/stepfun/doubao` | 云端服务商；普通对话与导览均默认Qwen |
| `--force-submit` / `--no-force-submit` | 本地VAD判停后显式提交／云端自动判停，默认关闭；回车仍只记日志 |
| `--vad-energy 0..5000` | StepFun 服务端 VAD 能量阈值，默认 4999 |
| `--voice NAME` | StepFun 音色，未指定时沿用 STEP_VOICE 或服务默认 |
| `--sync-knowledge` | 启动前同步知识库 |
| `--diagnose-audio` / `--no-diagnose-audio` | 保存/不保存音频，默认保存 |
| `--timestamps` | 纯语音可选 FP32 字级时间戳；动作模式自动启用 |
| `--gestures` | 动作规划；模拟执行，同样经ROS2管理 |
| `--gesture-backend simulated/unitree` | 模拟/真实动作 |

豆包密钥读取 `~/.config/guidebot/conversation.env` 中的 `SEEDUPLEX_API_KEY`，或 `SEEDUPLEX_APP_ID`＋`SEEDUPLEX_ACCESS_TOKEN`；普通StepFun读取 `STEP_SECRET`。
可通过 `GUIDEBOT_CONFIG_FILE` 指定配置文件。现有环境变量 `STEP_VOICE`、
`G1_PLAY_CHUNK_MS`（默认 1000）、`G1_SPEAKER_GAIN`（默认 1.5）继续支持。
不改动本机既有密钥文件。普通对话StepFun模型为 `stepaudio-3-realtime-preview`；导览豆包为 `seeduplex-1.2.6.1`。

## 音频与日志

会话输出位于 `~/.local/state/guidebot/ros2/foxy-*/session`。
豆包默认保存原始麦克风、静息降噪、导览播放期AEC、实际上传原声及扬声器提交音轨。未运行的处理轨可能为空；聆听不再产生AGC输出。
各轨按样本拼接；精确收包/SDK 提交时间见 `audio-index.jsonl`。采集小缺口（≤64ms）补等长静音，大缺口重建窗口；补入时长见 `capture.gap` 事件。上传轨包含这些静音，原始采集轨不伪造缺失录音。StepFun的实际线上PCM见microphone-uploaded-24k.wav及stepfun-uplink-index.jsonl；原16k上传轨表示重采样前输入。
扬声器参考可能含中断时尚未实际播出的部分，不能视为实际声学输出。

`--no-diagnose-audio` 禁用音频轨和音频索引，仍保存 `events.jsonl`、`result.json`；
启用动作或时间戳时也保留其日志。不会因关闭录音关闭语音前端。

## 仓库结构

- `runtime/app/`：本机Foxy进程引导、独立环境和资源工作进程管理。
- `runtime/ros2/`：节点、launch 和 ROS 适配；契约位于 `runtime/interfaces/`。
- `GuideBot/conversation/`、`gesture/`：语音和动作业务，与节点适配分离。
- `GuideBot/task/guide/`：导览状态机、离线注册及人工导航；共享语音归入 `GuideBot/conversation/`。
- `developer/`：对话 prompt、知识库、动作选择 prompt 和导览配置，见 [配置说明](developer/README.md)。
- `test/`：统一单测、集成、诊断、工具、仿真和实验入口。
- `GuideBot/robot/`：G1 设备接口；音频处理与时间戳位于 `GuideBot/conversation/`，模型权重在 Git 外。
- `assets/motions/`：轨迹、位姿、序列、元数据及动作目录。
- `test/archive/`：豆包 demo、历史豆包 provider 和旧运动示例，不参与正式运行。

运动入口见 [驱动说明](GuideBot/robot/motion/README.md)。
仅真实动作模式在 Enter 后自动启动运动服务；纯语音和模拟模式不接管上肢。
目录与依赖说明见 [仓库结构](test/docs/repository-layout.md)，归档范围见 [归档清单](test/archive/README.md)。
实验依据保留在 `test/experiments/reports/`，不将历史方案作为当前默认。

继续开发先读 [Agent 续接文档](test/docs/AGENT_HANDOFF.md)。
知识文本仍需运营方核实，不把示例或待确认信息当成场所事实。

### ROS2统一运行

正式入口只有main.py。本机Foxy与GuideBot Python3.8，ROS launch管理四个核心节点；宿主保留音频、模型与宇树SDK，接受ROS会话管理器控制。旧直连入口已归档。

```bash
# 语音＋模拟动作；需按Enter，使用真实语音API
python main.py --gesture-backend simulated
# 真机上肢；先开运控，不要另外启动运动服务；仍需按Enter
python main.py --gesture-backend unitree
```

[本机Foxy迁移方案](test/docs/plans/foxy-local-runtime-migration.md)；[结构和运行关系](test/docs/repository-layout.md)。

迁移已通过离线测试；真实语音与真机效果仍需按Enter人工验收。

本机迁移验证与时间戳性能限制见 [实施报告](test/experiments/reports/foxy-local-migration-20261124.md)。

时间戳已采用 FP32，保留1线程、预测器复用和完整前缀策略。对照见 [复测报告](test/experiments/reports/timestamp-runtime-retest-20261125.md)。

### 四个核心节点

- Session Manager：会话激活、健康检查和停止协调。
- Conversation：语音事件、转写和Runtime资源入口。
- Gesture：可信上下文、Planner和Scheduler；内部函数调用，不再有规划ROS Action。
- Motion：动作执行、取消、控制权与硬件保护边界。

GestureService保留调度线程、输入队列和规划线程池；ROS回调不执行阻塞式模型请求。
StepFun仍提供端到端实时语音，音频16ms流水线留在隔离的Runtime资源进程。
四个ROS节点不代表系统只有四个进程。结构与验收见[四节点收敛](test/experiments/reports/four-core-nodes-20261125.md)。

### 文本语义动作协议（DeepSeek）

当前模型仅接收固定指令和至少10字的标点分段原文，返回动作与原文引用。本地完成时间戳匹配和固定截止规划，来不及则丢弃；动作模式自动加载时间戳，仍需 Enter 开始。实现、日志判断与验收见 [语义协议实施报告](test/experiments/reports/semantic-action-implementation-20261125.md)。

### 豆包半双工普通问答

使用 GuideBot 的 Python 3.8 环境启动，按 Enter 启用机器人音频，再说“小创小创”开始。
播报期间麦克风只供本地唤醒检测，重复说唤醒词可停止旧回复并提问。
回复实际播完后自动恢复收听。加上 `--gesture-backend unitree` 可走实时手势链路。

```bash
python main.py --service conversation --voice-provider doubao
```

在外部 `conversation.env` 配置 `SEEDUPLEX_API_KEY`，或配置
`SEEDUPLEX_APP_ID` 和 `SEEDUPLEX_ACCESS_TOKEN`。静息识别使用外部SeACo模型及DPDFNet；模型目录和唤醒词见共享M260C前端说明。唤醒词和热词在 `GuideBot/conversation/config/frontend/`。
普通语音交互默认阶跃，导览默认豆包。豆包普通问答和导览使用
`developer/conversation/knowledge/` 中的园区资料。园区事实优先按资料回答，天气等实时问题使用已配置的联网搜索。

豆包导览真机入口：

正式导览已替换为豆包音色、语速0和连续开场，100个动作已对齐。
2026-12-05已启用用户确认的46句独立续讲切点，取消固定前取0.25秒及缺句跨句回退。
原StepFun导览及切回入口已移除。推荐 `bash test/tools/tour/run.sh`，
也可在Python3.8环境中使用下面的入口。详见[当前导览说明](test/docs/tour-versions.md)。

```bash
python main.py --service tour --voice-provider doubao --gesture-backend unitree
```

按 Enter 启动，输入 `0`、`1` 或 `2` 可切换点位。讲解中说“小创小创”，
等终端显示“正在听”再提问。回答播完后从被打断的句子的开头继续播报。
播报中也可直接在启动终端按空回车，代替唤醒词打断；回答中回车可重新提问，
收听中回车不会重复开轮。运行中输入 `stop` 并回车才是退出导览。
开始收听后 10 秒无人开口，或回答播完后，从被打断的句子的开头续讲。豆包在回答前读取当前导览状态，并根据续讲开头衔接话题。输入 `stop` 并回车停止导览。

真机联调时，使用 `GUIDEBOT_DOUBAO_GREETING=0` 可让“小创小创”唤醒后直接收听，用于排查额外的开场声音。启用手势时可用 `GUIDEBOT_DOUBAO_PLAYBACK_LEAD_MS=500` 对照测试，首包音频进入队列后最多预留 500 毫秒，再按播放器原有节奏提交。默认缓冲为 0。会话日志记录首帧上行、识别、首段回复文本、首包回复音频和播放事件。

### 本机共享鉴权与实时动作开关

API配置默认位于 `/opt/api_keys/conversation.env` 和 `/opt/api_keys/qwen.env`，本机所有用户可读，无需各自填写密钥；详细规则见[安装说明](test/docs/setup.md)。

`python main.py --service conversation --gesture-backend unitree --no-motion` 仅禁用实时回答的LLM手势规划，不禁用导航、预录讲稿的预规划动作或云端语音回复。
