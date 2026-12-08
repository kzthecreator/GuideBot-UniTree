> 2026-12-08 整合后的正式入口、配置位置与验收以[三任务整合验收](competition-acceptance-20261208.md)为准。本页保留对应诊断与历史行为说明。

# Qwen普通对话与导览控制

正式入口统一为根目录main.py，普通对话与导览均默认Qwen，共用M260C六麦前端。激活GuideBot Python3.8后：

导览播放期打断已采用验收方案：LocalVQE v1.4 200K（delay=0、无自动校准）→SeACo（2秒窗/1秒步长），当前识别“小波／小波小波”；也可按Enter打断。

```bash
python main.py --service conversation
```

按Enter授权后说“小创”，问候播完看到“正在听”再提问。以后播完直接问下一句。普通对话播放时不支持语音或终端wake打断；聆听时空回车仅标记发言起止；stop回车或Ctrl+C停止整个会话。

导览：

```bash
python main.py --service tour
```

选择点位并回车启动。讲解与Qwen回答播放时，说“小创”或空回车均转入提问；正在聆听时空回车只标记发言开始/结束，不改变问题。标记未结束时，等待回复期间的回车也只结束标记；没有未结束标记时，等待回复期间仍可回车取消。不会另开语音唤醒。stop回车退出。看到“正在听”后再提问。

收听问题默认DPDFNet降噪→AGC→Qwen smart_turn_v2云端自动判停，20ms分包，原生16kHz发送、24kHz回复。普通对话与导览提问共用M260C前端，默认无本地VAD强制提交或SenseVoice。Qwen原生搜索开启；StepFun备用入口保留用户web_research。Qwen语速在`GuideBot/conversation/providers/qwen/config/realtime.json`的`speech_rate`设置，默认1.0、范围0.5—2.0，重启生效；不改变离线导览讲稿音频。完整测试见[Qwen现场验收](qwen-default-acceptance.md)。

显式提交实测：`python main.py --service conversation --voice-provider stepfun --force-submit`。不需要按键提交：本地Silero VAD用前端输出检测人声，连续约500ms静音后，在对应音频已发出后发送commit与response.create，随后暂停上传等待回复；下一轮重置VAD。StepFun此模式关闭server_vad，`--vad-energy`不生效。回车仍仅标记，不改变VAD或上传。`--no-force-submit`（默认）保留原来的云端自动判停。

`--voice-provider doubao --force-submit`同样本地判停，但仅commit，云端自动判停仍保留；这不等同于StepFun显式请求生成。旧7段已知句尾的7/7回复结果不保证实时VAD成功率，默认VAD阈值0.5在离线片段中漏掉弱语音#5。查看events.jsonl中的`stepfun.local_vad_ready/start`、`stepfun.explicit_submit`、`stepfun.cloud.input_audio_buffer.committed`及首回复日志，可区分未判停、已提交和未出答。


## 发言复盘标记

看到“正在听”后，按一次空回车标记开始说话，再按一次标记结束。若忘记按结束键，收到云端首段回复文本或音频时自动结束，并记录回复ID。手动结束不触发提交、静音、判停、打断或停止；即使完全不按回车，对话仍按原有逻辑运行。

事件保存在session/events.jsonl：speech_marker.start、end、asr、reply、unanswered、ignored。每段有mark_id，marked_elapsed是按键读取时相对会话启动的秒数；日志elapsed是写入时刻。可结合audio-index.jsonl定位原声和上传片段。若多次标记后只收到一次云端回复，reply记录所有候选mark_ids，不把每句话都判成已回答。

停止会话或取消问题时，未结束标记会以相应原因关闭；没有收到回复的候选另记unanswered。原始事件保留，不因为失败自动重传音频。终端独立读键线程不等待主循环的ROS健康请求；标记RPC失败时本次回车不会退化为控制命令。

普通StepFun／豆包对话的空回车不再停止会话；非聆听且无未结束标记时只记ignored。导览播放期的回车打断仍保留。普通StepFun也使用同一标记入口。


## 历史：StepFun原声回放结果（非当前默认）

普通对话现在默认StepFun：`python main.py --service conversation`。显式加`--voice-provider doubao`可切回豆包。导览默认保持豆包，不重做音频/动作缓存。

仅更换云端协议，保留M260C、静息DPDFNet→SeACo、两秒窗一秒步长、原声聆听、缺口分级及回车日志。StepFun输入要求24kHz，发送端从16kHz做连续重采样；不加降噪、AGC或本地VAD判停。20ms包保持实时，重采样首包可能少1个输出采样点。实际线上音频见microphone-uploaded-24k.wav，stepfun-uplink-index.jsonl与16k前端上传轨一一对应。默认VAD门槛沿用4999，可显式用--vad-energy测试；未依据单段失败擅自改参数。

本机ob43l12_七个已标记原声片段独立回放，服务端自动判停5/7回复；#1水煮牛肉与#5第一遍三平台未触发回复。诊断性关闭自动判停、显式commit+response.create后7/7回复，但该方式没有进入正式链路，也不由回车触发。每段使用独立会话和真实停顿背景循环，不能直接当作原整场会话或稳定成功率。证据在Git外 ~/.local/state/guidebot/experiments/stepfun-ob43l12-replay/。

## Prompt启动校验

prompt文件存在即可，允许空内容；不要求固定“## 知识库”标题或非空knowledge目录。有可选资料时仍会读取，未提供则不阻止启动。缺文件仍报FileNotFoundError。本规则只放宽prompt/资料内容校验，不取消凭据、模型资源等配置检查。
