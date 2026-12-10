> 本文为整合初期记录；当前导航生命周期与验收以[站定按需导航](stationary-navigation-acceptance.md)为准。

> 2026-12-09 当前流程：NoMachine及自动启动栈/RViz联动已归档。先人工启动地图导航栈，通过SSH X11打开RViz，再运行main.py选择point初始位置。以tools/navigation/README.md为准，下方旧自动化说明为历史记录。

> 2026-12-09 导航初始化更新：main.py比赛任务现在自动启动/复用地图定位栈，并在可访问的NoMachine桌面打开/复用RViz。初始化输入0/1/2/3设置对应位置与朝向，y保留RViz手动设置；Enter默认全流程/任务1→point0、任务2→point1、任务3→point2。定位反馈确认后，再Enter授权任务运动和收音。--check仍纯资源检查；--service conversation不启动导航栈。

> 2026-12-08：旧--service tour、--tour-config和--tour-resume-planner入口已退役，旧配置/制作工具见archive/legacy/cleanup-20261208。当前导览使用main.py --task 2，反复打断测试使用tools/test_tour_wake.py，素材维护使用tools/prepare_assets.py。

# 三任务整合验收

正式入口为 `main.py`。启动仍须 Enter 授权；本轮没有启动实机、ROS、麦克风、播放或云端实验。整合前快照在 `268673f`，共享鉴权和实时动作开关的独立提交在 `da323e3`。

## 供应商目录与单一提示词来源（2026-12-08更新）

任务主prompt和skills.json在GuideBot/task/{consultant,guide}/providers/{qwen,stepfun,doubao}/；实时供应商代码及音色/语速配置在GuideBot/conversation/providers/。当前Qwen导览主prompt已合并先前生效的园区资料与续讲规则，直接编辑guide/providers/qwen/prompt.md即可；不再从任务一、独立knowledge目录或guide/config追加文本。正常问答的最终instructions是此完整文件加技能所需point_id/interruption_id JSON。续播函数的模型可见描述与参数定义同样由各自providers目录的skills.json控制。其他供应商也使用各自完整prompt；StepFun原搜索语音规则已移入其任务prompt，代码不再额外追加。

已讲内容、候选边界与搜索结果仍是技能/供应商产生的动态数据。当前迁移不改变94个候选的续播选择策略，也不自动修改上一轮答非所问/远跳行为；后续约束需另行实现。旧配置中的独立prompt与resume_planner_prompt归archive/legacy/prompts/guide-before-provider-unification-20261208，仅供溯源。

## 先配置尚未确定的业务内容

- `assets/audio/consultant_point0_welcome/text.txt`：任务一唤醒后的欢迎录音，文字已填写，录音及派生文件待prepare_assets生成。
- `assets/audio/elevator_point3_departure/text.txt`：任务三出发提示，文字已填写，录音及派生文件待prepare_assets生成。
- `GuideBot/navigation/config/competition.json`：地图ID和point1、point2、elevator的x/y/yaw/audience_yaw。point0是人工摆放的初始位置，不作为导航目的地。电梯是独立点位。当前已按用户确认复用lab_20261130及云端point1/point2，elevator仍待配置。

旧05实验地图和采点资料在 `assets/maps/lab_20261130`。`GuideBot/navigation/config/lab05.example.json` 给出原p1/p2/p3到逻辑point0/1/2的映射，只适用于原实验现场；elevator仍空。确认仍在原实验地图时可将例子复制为competition.json，再补电梯。比赛现场应重新采点，不能套用实验坐标。

每个录音目录包含text.txt、audio.wav、timestamps.json、actions.json、asset.json。point1已合并旧开场和旧point1，时长208.294秒、49个动作；point2保留原音频和51个动作。两段原件在archive/legacy/audio中。新point1的文本、字级时间戳、动作锚点和哈希已同步更新；任务一欢迎词仍是独立待配置素材。

```bash
conda activate GuideBot
# 只检查，不调用API、不启动设备：
python tools/prepare_assets.py --check
python main.py --check
python main.py --task 2 --check
```

完整流程检查会列出所有缺失资源。单任务只检查本任务需要的录音和行走目的地。当前缺项会在启动ROS和设备前拒绝执行。

填好文本后，由操作员显式准备素材：

```bash
python tools/prepare_assets.py
```

缺音频时使用当前对话供应商、相同音色和语速；StepFun走文件TTS，Qwen/豆包使用各自实时模型的文本朗读接口，不换音色。缺时间戳时本地对齐；缺动作时用现有动作规划器预先生成。后者选DeepSeek时仍调用API；“离线”是运行前准备，并非一定不联网。未变化素材复用；依赖变化需显式 `--rebuild-derived`。工具不偷偷改已有音频或增加前导静音。未知音色、权限错误、无音频或无效时间戳均报错，不发布为就绪素材。

本轮没有调用三家TTS API验证；同音色的服务端支持、长文本朗读保真和账号权限仍需实际准备时验收。短录音新对齐成功不代表所有新录音都已验证；NaN会明确拒绝发布。

## 运行配置

共同配置：`GuideBot/conversation/config/conversation.json`。

- provider：qwen / stepfun / doubao，当前qwen。
- endpointing.mode：cloud_auto（默认）或local_vad（本地判停后显式提交）。
豆包显式提交仍与其云端判停并存；Qwen/StepFun显式模式会关闭server VAD。

- vad：silence_s、max_speech_s、threshold、min_speech_s；配置默认为连续1秒静音。
- listen_denoise："dpdfnet"或false。
- listen_agc：true或false。

音色/语速：Qwen在 `GuideBot/conversation/providers/qwen/config/realtime.json`；StepFun在 `GuideBot/conversation/providers/stepfun/config/speech.json`；豆包在 `GuideBot/conversation/providers/doubao/config/realtime.json`（SEEDUPLEX_VOICE环境变量仍可覆盖）。StepFun保留已验证的speed=1.0约束。任务prompt与工具白名单在 `GuideBot/task/{consultant,guide}/providers/{qwen,stepfun,doubao}/`。

静息唤醒继续降噪→SeACo 2秒窗/1秒步。任务一沙盘聆听时并行识别唤醒词：使用降噪后、AGC前音频；云端仍接收配置后的聆听音频。任务二只在预录讲稿播放时使用LocalVQE v1.4 200K→SeACo；回复、导航阶段不接受唤醒打断。回复音频排空后依函数规划的标点边界立即恢复录音。

API默认读取 `/opt/api_keys/conversation.env`、`/opt/api_keys/qwen.env`。已迁移，root维护，所有本机用户可读。环境变量及GUIDEBOT_CONFIG_FILE/QWEN_CONFIG_FILE显式文件可覆盖。密钥不入Git。共享鉴权免去重复填密钥，Python环境、模型、ROS构建和导航容器仍须可用，见[安装说明](setup.md)。

## 实机验收顺序

先完成离线预检，再使用05导航环境；导航容器须从当前checkout的runtime/navigation/g1_nav2启动，使生成路线能挂载到同一个/work/routes。原02未改，05源提交记录在runtime/navigation/SOURCE.json。导航依赖系统ROS/Python，语音依赖GuideBot Python3.8。导航启动脚本仍显式由现场操作员管理，不会在资源准备工具里启动。

```bash
# 第一阶段可先使用模拟上肢，导航仍会实际移动：
python main.py --task 2 --gesture-backend simulated --no-motion

# 正式完整流程，Enter授权后自动衔接三个任务：
python main.py

# 只关闭实时回复的LLM手势规划：
python main.py --no-motion

# 独立任务：
python main.py --task 1
python main.py --task 2
python main.py --task 3
```

`--no-motion`不是“禁止运动”：导航、预录动作、姿态交接、音频处理和任务流均保持。模拟上肢也不模拟导航。所有模式均默认机器人已在所选任务起点：任务一point0、任务二point1、任务三point2。完整流程也不会先导航到point0。

1. 任务一：默认已在point0；等待唤醒→欢迎录音→去point1→问答。普通问题不切任务；聆听时说唤醒词进入任务二，回答播放中不打断。
2. 任务二：point1讲稿→去point2→point2讲稿。录音播放时用唤醒词或Enter打断。模型先查询已讲前缀、回答并规划合法标点续播点，回复播放排空后续播。缺计划保持暂停；旧打断ID和错误边界不生效。回答时Enter不打断，聆听时Enter只标记发言。
3. 任务三：出发录音→去elevator→结束。没有按电梯动作。
4. 每个 `--task` 完成本任务后退出，打印下一任务但不执行它。导航失败、设备故障或stop不跳下一任务。
5. 对比开关前后预录动作和导航一致；`--no-motion`下不应出现实时gesture.planner_started或启动本地动作LLM。

日志仍在 `~/.local/state/guidebot/ros2/foxy-*/session`。task-events.jsonl记录任务顺序和预录播放；分阶段子目录保存各次唤醒/问答/导览的原始音频、处理音频、上传音频和会话日志。Enter发言标记仅用于复盘。

显式保留 `--service conversation` / `--service tour` 用于现有诊断脚本兼容；不带service的正式入口执行比赛任务，而不再弹旧服务菜单。

## 正式音频与旧tour目录

正式任务二直接读取assets/audio/guide_point1_sandbox/audio.wav和assets/audio/guide_point2_company_wall/audio.wav，通过各自audio_paths播放，不读取assets/audio/tour。tour目录包含旧11段讲稿的bundles/cache/prepare.lock，是显式--service tour兼容诊断入口使用的本机生成缓存，不作为新任务的素材源。旧--tour-resume-planner诊断读取归档的原point0/point1及原point2，保留旧实验口径。新流程测试请使用--task 2。
