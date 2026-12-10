# Qwen 在线声纹注册

Qwen 任务一的咨询阶段按 Enter 启动后默认启用声纹。注册窗口按单访客场景运行。换访客时结束当前咨询并开启新会话。多人或人员交接时停止咨询，清空本次注册窗口和上下文。系统缺少经过验证的重叠语音检测和说话人一致性验证，现场需控制环境。声纹增强只用于改善目标说话人的拾取。

## 配置与启动

在 Qwen 的 `GuideBot/conversation/providers/qwen/config/realtime.json` 中设置下列字段。其余字段沿用现有配置。正式 Qwen 咨询首轮使用 `server_vad`，首轮播报完成后同步首轮问答并切换到 `smart_turn_v2`。M260C 混音经 DPDFNet 降噪和 AGC 后上传。声纹注册和自动判停默认开启，正式入口默认关闭音频诊断，独立 Qwen 测试默认在本机私有目录保存音轨。携带声纹 URL 的候选会话使用 `smart_turn_v2`。手动提交或最终 ASR 后回答会关闭声纹注册。独立 Qwen 测试可同时保存音轨与验证声纹。

```json
{
  "voiceprint_enrollment": {
    "enabled": true,
    "single_visitor": true,
    "min_valid_turns": 2,
    "max_enrollment_turns": 4,
    "min_turn_speech_seconds": 1.2,
    "max_turn_speech_seconds": 8,
    "min_total_speech_seconds": 4.5,
    "max_urls": 3,
    "min_rms": 200,
    "max_silence_ratio": 0.55,
    "max_clip_ratio": 0.01,
    "registration_timeout_s": 30,
    "candidate_ready_ttl_s": 60,
    "history_turns": 10,
    "url_ttl_s": 900
  }
}
```

| 环境变量 | 值 |
| --- | --- |
| `GUIDEBOT_VOICEPRINT_OSS_ENDPOINT` | Qwen 可达的阿里云 OSS HTTPS Endpoint，例如 `https://oss-cn-beijing.aliyuncs.com` |
| `GUIDEBOT_VOICEPRINT_OSS_BUCKET` | 预先配置的私有 Bucket 名称 |
| `GUIDEBOT_VOICEPRINT_OSS_ACCESS_KEY_ID` | 有该前缀所需权限的 AccessKey ID |
| `GUIDEBOT_VOICEPRINT_OSS_ACCESS_KEY_SECRET` | 对应密钥 |
| `GUIDEBOT_VOICEPRINT_OSS_PREFIX` | 可选，默认 `guidebot-voiceprint` |

在机器人上用 `sudoedit /opt/api_keys/qwen-voiceprint.env` 一次性配置上述 OSS 字段，每行使用 `变量名=值`。同机拥有读取权限的账户会自动复用。环境变量可覆盖文件中的同名字段，`GUIDEBOT_VOICEPRINT_CONFIG_FILE` 可指定配置文件路径。存储适配器仅在可注册时加载当前 requirements 中已固定版本的 `oss2`。通过已有任务一入口启动 Qwen，人工 Enter 触发照旧。缺 SDK 或存储配置时记录 `qwen.voiceprint.storage_unavailable` 并继续问答。

首次实测可使用任务一独立咨询入口。在 GuideBot Python 3.8 环境运行：

```bash
python 'tools/task1:consultant/test_conversation.py' \
  --hybrid-endpointing --verify-voiceprint
```

按 Enter 开始收音。每题开口前按一次空 Enter 标记开始。结束后用同目录的 `audio-index.jsonl` 对齐原始收音、实际上传、播放音轨和 `events.jsonl`。验收入口收到切换后的完整回复并等待预计播报结束后提示 `voiceprint_verified`，随后继续收听。测试结束时输入 `stop` 或按 Ctrl+C。正式入口直接按常规流程启动。仅查是否启动注册时，先查看 `capture_started`，再区分 `registration_completed` 和 `switch_committed`。注册窗口最多四个已提交轮次。达到至少两个合格样本、累计有效语音 4.5 秒后立即后台注册。样本不足或注册失败时，正式流程继续普通问答。

## 单独测试背景人声干扰

在单独的终端运行以下命令。由已同意注册的目标说话人按 Enter 开始，前四轮采集窗口内由该说话人单独提问。

```bash
python 'tools/task1:consultant/test_voiceprint_interference.py'
```

看到 `switch_committed` 后，先让目标说话人单独问一题作为对照。接着分别测试旁人单独说话、旁人在侧边说话时目标说话人提问。每轮观察转写和回答是否跟随目标说话人。整个测试沿用同一条声纹会话，问完一轮可以继续提问。输入 `stop` 结束。如果声纹连接断开，验收入口会报告失败，重新启动会开启新的注册流程。

## 运行链路

1. A 的咨询聆听链路将 M260C 混音经 DPDFNet 降噪和 AGC 后上传，退出词检测使用降噪后、AGC 前的音频。A 从实际上传的 16 kHz mono PCM16 帧收集素材。按收听 phase 区分缓存，以云端音频 committed 和最终 ASR 使用的同一个 item ID 配对。缓存限制为前四个提交轮次。采集器以 20 毫秒帧的 RMS 估算有效时长，去掉首尾低能量帧，保留中间 PCM 和顺序。筛掉超过八秒的有效音频窗口，同时检查静音比例、削波和有效转写。默认至少两轮，每轮有效语音至少 1.2 秒，入选样本累计至少 4.5 秒。这些是本地工程阈值。
2. 达到有效轮数和时长后，后台在内存中封装 WAV 并上传为随机命名的私有对象。默认最多三个 URL，配置最多五个。签名 GET 默认 900 秒。注册结束、失败或停止时尝试删除临时对象，清理错误写入日志。进程被强杀或 OSS 删除不可达时依靠 Bucket 为该前缀配置的过期规则兜底。
3. B 使用 A 的模型、音色、语速、指令、联网配置和鉴权，首次 `session.update` 携带 URL。记录 `voiceprint_audio_list.in_progress` 的任务 ID，同时等待 `session.updated` 和匹配的 `voiceprint_audio_list.completed`。匹配的 failed、超时或连接失败放弃 B，A 继续问答。
4. B 通过 `conversation.item.create` 按顺序注入已完成的问答。问题用 `input_text`，回答用 `output_text`，每条等待对应 ID 的 `conversation.item.created`。默认保留最近十轮，单条问题和回答分别最多 2048 和 4096 字符。后台先同步快照，切换前补传增量，最终 ASR 尚未到达时延后切换。语音断线恢复走普通 Qwen 会话，重注入最近完整问答。
5. 完整回答结束、播放器已排空且停止播放后，在下一次收听开启前切换。交接前历史补传最多等待 0.5 秒，失败则保留 A。交接取消并等待 A 的 reader，随后将收发切到 B 并关闭 A。麦克风、播放器、动作规划和任务状态沿用原实例。

[阿里云接入配置](https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-user-guides) · [客户端事件](https://help.aliyun.com/zh/model-studio/fun-audiochat-client-events) · [服务端事件](https://help.aliyun.com/zh/model-studio/qwen-audio-realtime-server-events)

## 日志与验收

在会话 `events.jsonl` 中筛选 `qwen.voiceprint.`。正常情况下依次出现 `capture_started`、`capture_completed`、`storage_uploaded`、`registration_completed`、`history_sync_completed`、`switch_committed`。签名 URL、密钥和原始声纹音频不写入声纹日志。查看 `registration_failed`、`switch_failed` 和 `cleanup_failed` 可定位回退阶段。

真机验收时用两到四轮正常问答触发注册，同时继续提问。检查语音播放结束后才出现 `switch_committed`，下一问能引用切换前内容，无重复播报。分别验证 OSS 拒绝、超时、B 断开、主动停止及换访客，确认普通问答、临时对象删除与访客数据隔离。实机还需实测签名 URL 可达性、中文问答中的增强效果和交接停顿。

### 切换后有转写但没回答

`commit_wait_timeout` 表示最终转写到达后等待 4 秒，仍缺少对应语音提交。用 `item_id` 对照原始的 `speech_stopped`、`input_audio_buffer.committed` 和后续 `response.created`。若 `commit_observed.same_item` 为 false，后续提交来自另一个条目，`committed_item_id` 指向新条目。提交后已有 `response.created` 时，再用 `response_id` 对照首包和播报日志。

园区名转写出错时，查看普通会话的 `dialog_ready` 和声纹会话的 `registration_completed` 中的 `hotword_count`、`hotwords_confirmed`。用同一句「香洲创港中心是哪一年正式投入使用的」在切换前后各问一次，对照最终转写和提交条目。该诊断沿用现有事件日志。
