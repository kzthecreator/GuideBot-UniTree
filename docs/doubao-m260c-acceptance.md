---
title: 豆包 M260C 统一入口验收
file: doubao-m260c-acceptance
template: doc
---

> 当前默认已改为StepFun＋DPDFNet＋AGC＋云端自动判停，conversation与tour共用新版用户搜索。请先看[当前现场验收](stepfun-default-acceptance.md)。以下保留此前豆包/原声链路的历史验收说明。

## 本地VAD显式提交验收（2026-12-06）

在GuideBot环境运行`python main.py --service conversation --voice-provider stepfun --force-submit`，按Enter授权，喊“小创”，问候播完看到“正在听”后提问，停顿约500ms。**无需回车提交；空回车只标记发言起止**。应看到本地VAD人声检测、显式提交、首回复日志，回复播完可继续下一问。原声20ms流式上传不变，未加降噪/AGC；StepFun适配器仅重采样16k→24k。

对照运行同一命令并改为`--no-force-submit`（默认），此时StepFun使用云端server_vad，不应有本地VAD提交日志。`--voice-provider doubao`切换豆包；豆包force仅commit，保留其云端判停，无response.create，不保证强制出答。导览豆包被打断后的提问也支持force；旧StepFun导览不支持该开关，会明确报错。

事件：`stepfun.local_vad_ready`记录判停参数；`stepfun.local_vad_start`证明检测到人声；`stepfun.explicit_submit`证明本地判停并发送commit+response.create；`stepfun.cloud.input_audio_buffer.committed`是云端提交确认；`stepfun.first_text/first_audio`才是可见回复。豆包事件前缀为doubao。没有start时先查本地漏检，没有回复时区分提交确认和实际出答。默认阈值0.5、最短人声250ms、静音500ms、最长连续人声30s分段；VAD原声判停仍可能漏掉弱语音，旧7段隔离片段+最多2s数字静音的离线验证漏#5，不能把已知句尾的7/7实验证据当成自动判停成功率。

VAD模型默认`~/.local/share/guidebot/deps/seed-duplex-models/silero_vad.onnx`，`GUIDEBOT_VAD_MODEL`可覆盖，缺失明确报错、不自动下载。`--vad-energy`只控制StepFun云端自动模式。当前prompt已内置“## 知识库”时可直接读取，无需恢复已删除的独立knowledge目录。

## 整合结果与本地保存

当前工作分支为 `codex/doubao-m260c-unified`，底座为远端豆包分支 `d53ab0f`。
原代码保存节点为 `19641a0`，分支为 `codex/local-before-doubao-unification-20261206`。
完整工作目录备份位于 Git 外：

`/home/fk/.local/state/guidebot/backups/doubao-unification-20261206/`

凭据已从本机旧 workspace 配置迁到 `~/.config/guidebot/conversation.env` 的豆包字段。已有非空字段不会被覆盖，迁移前文件已备份。旧私有文件保留在本地，不进入 Git。

正式入口只有根目录 `main.py`。本轮没有启动云端会话、串口录音、扬声器或机器人动作；以下流程由用户手动启动验收。

## 启动前检查

在现有终端执行：

```bash
cd /home/fk/GuideBot-UniTree
conda activate GuideBot
python test/tools/guidebot_preflight.py --dependencies-only
```

此命令只做本机检查，不初始化DDS或录放音。模型、ROS新接口、原生运动程序和导览缓存已在本机准备。M260C需要接好控制与原始音频两个串口。

自动识别不明确时，通过 `GUIDEBOT_M260C_SERIAL` 与 `GUIDEBOT_M260C_DATA_SERIAL` 指定设备路径。凭据文件仍支持 `GUIDEBOT_CONFIG_FILE` 覆盖。

## 普通对话验收

先使用不带动作的入口：

```bash
python main.py --service conversation --voice-provider doubao
```

1. 按 Enter 授权，等待提示说“小创”。
2. 先保持安静，确认没有自动问候或回复。
3. 说“小创”或“小创小创”，确认播放固定问候。
4. 看到“正在听”后按空回车标记开始，再问“园区重点发展哪些产业？”。
5. 按空回车标记结束，确认问题仍由豆包判停、识别并回答，不由按键提交。
6. 回答中说“小创”，确认不会中断或打开新问题。
7. 回答播完，按回车标记开始再问下一句；本轮不按结束，确认回复到达后日志自动结束标记。
8. 输入stop并回车停止会话，确认设备和任务退出。

判据：静息固定 DPDFNet→SeACo，无VAD门控和AGC。收听固定原声→豆包，20ms一包，无本地VAD/SenseVoice。普通对话不创建AEC处理链。

程序启动时会显示“聆听直接上传原声（不降噪、不做AGC）”。实际延迟仍包含云端判停与推理；这里不保证豆包立即回答。

## 导览语音与回车验收

先用不带动作的导览，单独确认音频交互：

```bash
python main.py --service tour
```

1. 选择一个点位并回车，确认开始讲解。
2. 讲解中说“小创”，确认停止播放并提示“正在听”。
3. 提问并等回答，确认与普通对话使用相同收听路径。
4. 回答播完，确认从原讲解的句首位置继续。
5. 再按空回车打断，确认同样进入提问。
6. 正在收听时按回车，确认不会清掉正在说的问题。
7. 回答播放时分别用语音和回车再次打断。
8. 输入 `stop` 并回车，确认整个导览退出。

等待回答但尚未播放时，不另开语音唤醒或AEC链路；如需取消等待，使用回车。回答再次被打断时，应保留原讲解的续播位置。

导览实际播放时采用 LocalVQE v1.4→SeACo，不叠加DPDFNet、AGC或VAD门控。AEC关闭不缩短原有播放尾音等待。校准不足两秒或相关性低时不会强行应用新偏移。

## 真实动作验收

语音验收通过后，按既有要求开启G1运控，并关闭旧运动服务。使用：

```bash
python main.py --service tour --gesture-backend unitree
```

1. 选择点位并回车，检查讲解与动作。
2. 讲解中语音打断，确认旧音频与旧动作取消。
3. 看到“正在听”后提问，检查回答和动作。
4. 回答中按回车，确认旧回复与动作不会继续。
5. 完成回答，检查按句续讲及剩余动作。
6. stop退出，确认资源释放。

普通对话带动作仍通过同一入口：

```bash
python main.py --service conversation --voice-provider doubao --gesture-backend unitree
```

普通对话仍不支持打断。聆听期空回车只标记发言起止；stop或Ctrl+C停止整个会话，包括音频和动作清理。

## 聆听固定原声上传

普通对话与导览打断后提问均直接上传M260C原始混音，不做降噪、AGC、AEC或本地VAD/SenseVoice校验。保持16kHz、20ms/640字节分包，由豆包判停。

旧 `GUIDEBOT_DOUBAO_LISTEN_DENOISE` 和 `GUIDEBOT_DOUBAO_LISTEN_AGC` 不再生效，即使旧凭据文件中仍设为1也不会开启处理。退出旧会话后重新启动生效。

静息唤醒仍为DPDFNet→SeACo；导览播放期打断仍为LocalVQE v1.4→SeACo。

## 诊断产物与判据

会话目录在终端显示，通常位于：

`/home/fk/.local/state/guidebot/ros2/foxy-*/session/`

| 文件或字段 | 核对内容 |
|---|---|
| events.jsonl | frontend.mode、ASR文字、云端识别、打断来源和参考校准 |
| 上级目录health-checks.jsonl | 终端/ROS转发/逐节点及worker心跳的阶段耗时与结果 |
| audio-index.jsonl | 音轨样本位置、采集序号与实际发送位置 |
| microphone-16k.wav | 原始六麦混音 |
| microphone-denoise-16k.wav | 静息唤醒实际运行的降噪片段 |
| wake-input-16k.wav | 静息或导览AEC送给唤醒识别的音频 |
| microphone-aec-16k.wav | 导览有效播放期AEC输出 |
| aec-reference-16k.wav | 实际送入AEC的参考 |
| microphone-uploaded-16k.wav | WebSocket成功发送的原声PCM（仅收听片段） |
| result.json | 处理开关、模型统计、丢包、队列与错误 |

上传音轨按片段拼接，不能直接当作整场时间轴。精确位置要结合audio-index与事件；发送完成不等于云端接收确认。

普通对话应没有AEC处理样本。导览等待回答阶段应无上行或唤醒处理；实际播放期才有AEC。上行每包应为320样本/640字节。注意唤醒漏检、误触发、队列丢包，以及旧回复是否污染新轮。

## 已完成检查与仍待验证

此前整合已完成519项全仓单元回归、当时四种收听开关组合、真实模型离线串联、ROS接口检查和原生运动程序编译。导览11段音频与100个动作已离线注册并核验，没有重新调用TTS或动作模型。

完整证据保存在 Git 外的 `~/.local/state/guidebot/experiments/doubao-unification-20261206/`。未修改远端已确认的动作轨迹或动作提示词。

未完成现场云端对话、麦克风/扬声器与真实动作验收。已知iyzifod4的17秒、29秒呼叫漏检没有被宣称修复。云端如报告认证或额度错误，保留服务错误码；不能把云端错误误判为M260C采集或AEC失败。


## 唤醒队列与健康超时复测

静息降噪现采用单ONNX线程、不空转等待。离线定时回放输出逐样本不变、队列积压减少；并非实机无丢包保证。关注result.json的capture_packets_dropped（期望0）和capture_queue_peak_packets（应明显低于128）。

若再出现“ROS 健康检查等待超时”，保留上级目录health-checks.jsonl及ros.log。health.first为终端第一次5秒检查，health.retry为2秒重试；conversation/session记录ROS往返和各节点检查。现有foxy-1p30z8n9没有这些分段数据，尚不能判定其ROS超时唯一根因。


## 采集缺口分级处理

连续缺口≤64ms（最多4个16ms包）时，按缺失样本数补入原始零值静音，经当前模式的正常分帧/DSP处理。聆听仍不降噪或AGC，上传保留20ms分包；上传轨可能比原始采集轨多出补入的静音，需结合capture.gap事件映射，不能把补静音误判成用户录到的声音。

缺口>64ms时，清理DSP和未完成的分帧/ASR拼接缓存，重新积累完整两秒窗口。缺口标记按音频队列顺序交给识别线程；不改变当前模式代次，因此完全位于缺口之前的完整ASR任务可以完成并被领取。模式变化、会话停止或导览播放token变化仍作硬隔离，拒绝旧任务。

capture.gap新增missing_samples及policy（silence/reset_window/reset_clock）。result.frontend新增gap_filled_samples、gap_resets。序号倒退属于异常时钟重置，仍走硬重置。

离线复现foxy-1p30z8n9前18秒录音与35次真实缺口：旧策略识别“小创”但没有有效唤醒，新策略成功接受一次。小缺口上限64ms是当前工程取值，不是经过所有噪声场景排名的最佳阈值；填静音不能恢复丢失音节。


## 复盘标记验收

两种豆包模式的聆听期：空回车→speech_marker.start，说话后空回车→speech_marker.end（reason=enter）。若未手动结束而豆包返回非问候/非续讲过渡的首段回复，则自动写end（reason=cloud_reply）和reply。等待云端回复期间若标记仍开启，回车只结束日志标记，不取消问题。

核对events.jsonl的mark_id、listen_id、marked_elapsed、start_elapsed、duration_s、response_id、候选mark_ids。结束会话但未收到回复时应有unanswered；这表示未观察到回复，不是已判断云端的内部失败原因。按键不会改变16kHz/20ms原声上传、云端判停、唤醒或播放状态。

普通对话用stop或Ctrl+C停止；导览播放期的回车打断保留。标记键由独立终端线程读取并记录时间，避免ROS健康检查延后读键。功能需重启后生效。


## 当前默认服务商

本页的豆包对话验收命令现显式带--voice-provider doubao。普通默认已改StepFun，导览默认仍为豆包。两种普通对话共用同一M260C原声、唤醒与发言标记策略；StepFun增加16k→24k连续重采样和对应线上音频诊断。StepFun的显式句尾提交只在离线录音的API诊断实验中使用，不进入正式对话逻辑。
