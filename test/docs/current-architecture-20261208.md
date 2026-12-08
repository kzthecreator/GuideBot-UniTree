> 这是整合前的结构快照。当前实现与运行方式见[三任务整合验收](competition-acceptance-20261208.md)。

# 当前仓库组织架构（整合前基线，2026-12-08）

本文记录实际目录、依赖与默认运行路径，不代表拟重构后的目标架构。本轮只梳理，不移动代码，不修改运行行为。厂商SDK/固件/视频保留本机，不追加上传。

## 1. 总体分工

```text
main.py
  └─ runtime/app：参数、启动、Enter授权、服务选择
       ├─ runtime/ros2：session / conversation / gesture / motion 四节点
       ├─ runtime/orchestrator：会话状态和资源生命周期
       ├─ 主机VoiceWorker：构造、运行、停止语音业务
       └─ 可选动作worker / 规划服务
            └─ GuideBot：语音、导览、动作、导航、感知及硬件适配
                 ├─ developer：可编辑业务配置与提示词
                 ├─ assets：正式业务素材
                 └─ Git外模型、SDK、凭据、日志与实验录音
```

ROS2负责跨模块通信和生命周期管理；主机GuideBot环境承担Python语音模型、音频设备和云端连接。两者通过ROS消息/服务/Action以及私有Unix socket IPC衔接。主机会话不会自行启动硬件，仍由Enter授权。

## 2. 根目录与模块职责

| 目录 | 当前职责 |
|---|---|
| main.py | 唯一正式业务入口，选择conversation或tour |
| runtime/app/ | CLI、主机worker、服务路由、资源启动/关闭、终端输入 |
| runtime/orchestrator/ | 与ROS传输解耦的会话生命周期状态机 |
| runtime/ros2/ | 四个正式节点、launch、导航/传感器ROS适配 |
| runtime/interfaces/ | 消息契约及ROS msg/srv/action定义 |
| runtime/ipc/ | Unix socket RPC、主机/ROS桥接、健康检查耗时 |
| runtime/telemetry/ | 事件与音频日志 |
| GuideBot/conversation/ | 云端协议、会话、收听/播放、标记、联网搜索 |
| GuideBot/conversation/processing/ | Frontend、LocalVQE、DPDFNet、AGC、SeACo唤醒、VAD |
| GuideBot/conversation/alignment/ | FunASR字级时间戳能力 |
| GuideBot/task/guide/ | 导览状态机、素材注册、播放器上下文、打断与续讲 |
| GuideBot/actions/ | 动作目录、语义规划、时间调度和诊断 |
| GuideBot/robot/ | M260C、宇树音频SDK、原生动作执行与运动接口 |
| GuideBot/navigation/ | 建图、固定地图定位、Nav2与速度约束 |
| GuideBot/perception/ | 点云只读预览，当前不是统一感知决策系统 |
| developer/ | 提示词、供应商/硬件配置、导览定义、动作计划 |
| assets/ | 音频、动作、姿态、序列及素材索引 |
| test/ | 单元、仿真、集成、实验、诊断和工具入口 |
| archive/、test/archive/ | 历史代码和试验，不是默认运行链路 |
| test/docs/ | 说明、验收、研究和交接记录 |
| environment.yml、requirements.txt | GuideBot Python3.8与单一固定依赖清单 |

本机额外有workspace/旧工作区及tour_audio标注JSON；不在当前Git根目录树中，也不是正式入口。根m260c_adapter/、tools/只余缓存；GuideBot/ros2/为空目录。不能把这些目录当作当前功能实现。

## 3. 正式运行图

固定launch运行四节点：

- session_manager：权威会话状态、健康检查、协调资源启停。
- conversation：语音输入/转录/上下文的ROS桥接与会话服务转发。
- gesture：动作规划/准备动作调度，与动作执行Action对接。
- motion：动作执行接口及状态。

主机VoiceWorker在授权后构造实际语音Session，连接供应商、打开M260C、初始化扬声器；若启用实机动作，MotionRuntime启动原生C++动作服务。未启用动作时，图中有节点不等于机器人会自动做动作。

正式CLI目前只提供conversation和tour两种业务，导航和感知不是第三个完整main业务入口。

## 4. 语音业务与供应商

| 项目 | 当前情况 |
|---|---|
| 默认供应商 | Qwen Audio 3.1 Realtime Flash |
| 备用供应商 | StepFun、豆包，通过--voice-provider选择 |
| Qwen搜索 | 原生联网搜索 |
| StepFun搜索 | conversation/web_search.py内用户版web_research工具逻辑 |
| 豆包搜索 | 配置的原生搜索资源；最近一次连接403，不能视为已恢复可用 |
| 普通对话 | 静息唤醒后连续问答，回复播放时不打断 |
| 导览 | 播放期唤醒词或Enter打断，进入提问，回答后续讲 |

处理路径：

```text
静息：M260C六麦混音 → DPDFNet → SeACo（2秒窗/1秒步）→ 唤醒
Qwen/StepFun收听：M260C → DPDFNet → AGC → 云端自动判停/回答
豆包收听：当前配置默认原声 → 豆包
导览播放期：麦克风＋SDK参考 → LocalVQE v1.4 200K → SeACo → 本地停播/提问
```

导览AEC当前为PlaybackEcho，基于LocalVQEEcho，delay=0、默认1线程、无自动参考校准。AEC仅用于播放期打断，不用于普通问题上传。默认词是小波，热词包含小波小波；读取GuideBot/conversation/config/frontend/wake_words.txt。

--force-submit为可选本地VAD显式提交；Enter在聆听时只记发言标记，不提交。导览播放期的Enter有打断作用。

## 5. 导览组织

```text
GuideBot/task/guide/config/points.json                  点位和完整讲稿
assets/audio/point_0.wav、point_1.wav、point_2.wav   三份完整源音频
assets/audio/point_*.timestamps.json         完整音频字起始标记
        ↓ 正式素材注册
assets/audio/tour/bundles/<bundle_id>/
    audio/                                 当前11段WAV
    manifest.json                          配置/文本/音频完整性
    gestures.json                          当前100个准备动作及恢复标记
        ↓
TourController → 停播/播放/等待到达等效果 → TourSession执行
```

当前3点位：开场、沙盘前、企业墙前。模型回答与预录讲稿是两条音频来源。切换云端供应商不会自动重生成讲稿。

两种续讲路径：

- 默认：本地估算打断游标，选缓存句首；回答播完后本地恢复，有需要时补过渡语。
- --tour-resume-planner：Qwen专用语音实验，直接播放3份完整WAV；tour_resume(context)查询已讲前缀，tour_resume(plan)选择标点边界，回答音频排空后按计划恢复。当前不支持动作和StepFun。

默认TourSession构造ManualNavigator。到下一点位后须人工arrived确认或显式切点；现有Nav2/定位模块尚未默认注入tour，不等于自动导航闭环已完成。

## 6. 动作与导航的关系

动作分为在线语义规划和导览预制动作。在线规划可选DeepSeek或本地Qwen规划服务；这是动作模型选择，不是语音供应商切换。GuideBot/actions处理计划和时间，runtime桥接ROS Action，robot/motion/native的C++服务执行与资源接管。正式动作和限制位于assets/motions及GuideBot/robot/config。

导航模块已包含离线建图、雷达里程计、固定地图跟踪、Nav2适配与带租约的高层速度接口；测试入口主要在test/tools/navigation。导览当前默认只使用手动导航适配。

## 7. 配置和数据位置

| 内容 | 实际位置 |
|---|---|
| 普通对话prompt/知识 | developer/conversation/prompt.md；知识目录可选 |
| 导览prompt/动态模板 | GuideBot/task/guide/config/prompt.md、context_template.md |
| 函数续讲实验prompt | GuideBot/task/guide/config/resume_planner_prompt.md |
| Qwen语速/音色/判停/搜索 | GuideBot/conversation/providers/qwen/config/realtime.json |
| 共享麦克风资源/唤醒词 | GuideBot/conversation/config/frontend/（名称仍带旧供应商） |
| StepFun/TTS声音配置 | GuideBot/conversation/providers/stepfun/config/speech.json |
| 预录导览音频注册配置 | GuideBot/task/guide/config/speech.json |
| 实机参数 | GuideBot/robot/config、navigation |
| 凭据 | ~/.config/guidebot/，不入Git |
| 模型/依赖 | ~/.local/share/guidebot/deps及外部SDK路径 |
| 会话日志 | ~/.local/state/guidebot/ros2/foxy-*/session |
| 录音/评估产物 | ~/.local/state/guidebot/experiments |

当前没有统一的业务Skill注册系统：主要是prompt、具体函数工具和本地控制器。Codex技能与机器人交给云端的工具不是同一层。

## 8. 整合前需要明确的现状

1. 共用会话功能实际集中在conversation/providers/stepfun.py、doubao.py，名称不是清晰的供应商边界。QwenM260CSession和StepFunM260CSession均继承DoubaoSession；后者再继承ServiceRealtimeSession和RealtimeSession。
2. 导览使用多重继承：QwenTourSession结合DoubaoTourSession与QwenM260CSession。共用生命周期、供应商协议和导览行为仍有耦合。
3. Qwen内部仍使用self.provider_options保存共享准备数据，麦克风配置也仍放doubao目录。名称与当前职责不一致。
4. prompt分布在文件、动态模板和Python补充语句；通用规则、知识和实验规则不是单一来源。
5. 正式入口、设备工具、录音入口、评估脚本和网页工具都已存在，主要分布在test/下，尚未形成统一实验管理入口。
6. 导览自动导航、感知决策和默认问答尚未组成完整的自主定位、导航到达和讲解流程；现有模块与默认接线必须分开看。

以上是现状清单，本轮不提出或实施文件迁移与继承重构。
