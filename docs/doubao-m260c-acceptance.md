---
title: 豆包 M260C 统一入口验收
file: doubao-m260c-acceptance
template: doc
---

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
python main.py --service conversation
```

1. 按 Enter 授权，等待提示说“小创”。
2. 先保持安静，确认没有自动问候或回复。
3. 说“小创”或“小创小创”，确认播放固定问候。
4. 看到“正在听”后问“园区重点发展哪些产业？”。
5. 确认不等待本地两秒校验，问题由豆包识别并回答。
6. 回答中说“小创”，确认不会中断或打开新问题。
7. 回答播完，直接问下一句，无需再次唤醒。
8. 空回车停止整个会话，确认设备和任务退出。

判据：静息固定 DPDFNet→SeACo，无VAD门控和AGC。收听默认原声→AGC→豆包，20ms一包，无本地VAD/SenseVoice。普通对话不创建AEC处理链。

程序启动时会显示本次收听降噪和AGC开关状态。实际延迟仍包含云端判停与推理；这里不保证豆包立即回答。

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
python main.py --service conversation --gesture-backend unitree
```

普通对话仍不支持打断。空回车停止整个会话，包括音频和动作清理。

## 降噪与AGC独立开关

默认值在 `developer/config/doubao/audio.json`，可在启动时覆盖：

| 降噪 | AGC | 前置环境变量 |
|---|---|---|
| 关闭 | 开启，默认 | GUIDEBOT_DOUBAO_LISTEN_DENOISE=0 GUIDEBOT_DOUBAO_LISTEN_AGC=1 |
| 开启 | 开启 | GUIDEBOT_DOUBAO_LISTEN_DENOISE=1 GUIDEBOT_DOUBAO_LISTEN_AGC=1 |
| 关闭 | 关闭 | GUIDEBOT_DOUBAO_LISTEN_DENOISE=0 GUIDEBOT_DOUBAO_LISTEN_AGC=0 |
| 开启 | 关闭 | GUIDEBOT_DOUBAO_LISTEN_DENOISE=1 GUIDEBOT_DOUBAO_LISTEN_AGC=0 |

例如同时启用两项：

```bash
GUIDEBOT_DOUBAO_LISTEN_DENOISE=1 GUIDEBOT_DOUBAO_LISTEN_AGC=1 python main.py --service conversation
```

每次退出旧会话后再切换。开关只影响收听问题，不改变静息唤醒或导览AEC。

## 诊断产物与判据

会话目录在终端显示，通常位于：

`/home/fk/.local/state/guidebot/ros2/foxy-*/session/`

| 文件或字段 | 核对内容 |
|---|---|
| events.jsonl | frontend.mode、ASR文字、云端识别、打断来源和参考校准 |
| audio-index.jsonl | 音轨样本位置、采集序号与实际发送位置 |
| microphone-16k.wav | 原始六麦混音 |
| microphone-denoise-16k.wav | 实际运行的降噪片段 |
| wake-input-16k.wav | 静息或导览AEC送给唤醒识别的音频 |
| microphone-aec-16k.wav | 导览有效播放期AEC输出 |
| aec-reference-16k.wav | 实际送入AEC的参考 |
| microphone-uploaded-16k.wav | WebSocket成功发送的上行PCM |
| result.json | 处理开关、模型统计、丢包、队列与错误 |

上传音轨按片段拼接，不能直接当作整场时间轴。精确位置要结合audio-index与事件；发送完成不等于云端接收确认。

普通对话应没有AEC处理样本。导览等待回答阶段应无上行或唤醒处理；实际播放期才有AEC。上行每包应为320样本/640字节。注意唤醒漏检、误触发、队列丢包，以及旧回复是否污染新轮。

## 已完成检查与仍待验证

已完成518项全仓单元回归、四种收听开关组合、真实模型离线串联、ROS接口检查和原生运动程序编译。导览11段音频与100个动作已离线注册并核验，没有重新调用TTS或动作模型。

完整证据保存在 Git 外的 `~/.local/state/guidebot/experiments/doubao-unification-20261206/`。未修改远端已确认的动作轨迹或动作提示词。

未完成现场云端对话、麦克风/扬声器与真实动作验收。已知iyzifod4的17秒、29秒呼叫漏检没有被宣称修复。云端如报告认证或额度错误，保留服务错误码；不能把云端错误误判为M260C采集或AEC失败。
