# Qwen Audio 回答文本转 Kiki 合成：离线可行性验证

## 功能与触发

用户授权以已保存的粤语提问验证「当前 Qwen Audio 生成回答文本，再由 Kiki 合成」。运行以下离线命令，不启动麦克风、扬声器、导航或动作：

```bash
conda activate GuideBot
python test/tools/qwen/replay_answer_language.py --source <原咨询场次> --prompt GuideBot/task/consultant/providers/qwen/prompt.md --output <新实验目录>
python test/tools/qwen/synthesize_kiki_answers.py --source <新实验目录>
```

本轮没有修改正式问答链路。全局 Prompt 保持用户要求回退后的版本。Kiki 只为实验结果生成新 WAV，不替换现有运行素材。

## 受影响链路与实验方法

原咨询场次 `consultant-conversation-20261214-204453-a82a51` 的两问，852 / 356 帧完整上传音频按原帧间隔复放。语音起止与 ASR 提交由原日志驱动，不重跑本地 VAD。真实 Qwen-ASR 两轮均判为 yue；主问答使用 `qwen-audio-3.1-realtime-flash`、现有园区提示和事实路由，原生音色仍为 `longanqian_v3.1`，语速 1.2。

本轮取主问答音频配套的回答转写作为待合成文本，并不是纯文本模式。将文本逐字传入 `qwen3-tts-flash`，`voice=Kiki`、`language_type=Chinese`，无人工改写、额外文字模型或固定答案。参数与已验收 Kiki 等待提示一致。保留原生合成 WAV，再以 librosa 保持音高加速到 1.2 倍并转 16 kHz 单声道 PCM16。两条 TTS 请求在主问答复测完成后并发执行；这是整段离线串联，没有实时分句播放。

## 本轮结果

| 提问 | Kiki 时长（1.2 倍） | TTS HTTP | 含下载 | 后处理 |
| --- | --- | --- | --- | --- |
| 香洲创港中心整体规模几大？ | 6.33 秒 | 2.10 秒 | 3.12 秒 | 9.16 秒 |
| 园区人才居住配套点样？ | 11.80 秒 | 3.17 秒 | 4.20 秒 | 0.15 秒 |

2/2 云端回答生成与 Kiki 合成成功；提问 PCM 哈希与之前复测一致，TTS 输入与模型回答文本逐字一致，输出非空、非静音、格式与哈希校验通过。首条后处理耗时包含本进程首次处理的开销，未单独拆分；以上是组件耗时，不是在线首音延迟，不能据此宣称低延迟可用。

原始数据与请求 ID 在仓库外：`~/.local/state/guidebot/experiments/qwen-audio-kiki-proof-20261214/`。其中 `result.json` 保存主问答结果，`kiki-result.json` 保存合成文本、模型、请求 ID、耗时、格式和哈希；未保存临时签名下载 URL 或鉴权信息。

## 已有验收、本轮验证与待验证

- 已有验收：用户接受 Kiki 粤语等待提示；原 Qwen 主音色在此前两轮中仍被用户确认为普通话发音。
- 本轮验证：真实云端串联、两问输入一致性、文本原样传递、WAV 格式和文件哈希均通过；git diff --check 通过。当前命名 GuideBot 实际为 Python 3.10，未安装或更改依赖。
- 待验证：本轮 Kiki 回答的粤语发音、数字读法和听感需用户试听；正式运行时的语言分支、分句流式合成、首音延迟、取消和播放均未实现或验证，Python 3.8 与整机也未复测。

已重新确认本机 Tailscale IPv4 `100.101.36.77`，HTTP 端口 `18765`。试听页 `http://100.101.36.77:18765/kiki-answer-proof/` 保留主音色与 Kiki 对照播放器及时间线，另含提问与 Kiki 原生语速。页面与八条音频均实际返回 HTTP 200，下载字节与本地一致。页面音频是数字输出，不是机器人现场声学录音。
