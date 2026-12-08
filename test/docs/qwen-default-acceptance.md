> 2026-12-08 整合后的正式入口、配置位置与验收以[三任务整合验收](competition-acceptance-20261208.md)为准。本页保留对应诊断与历史行为说明。

# Qwen默认入口与语速

conversation和tour默认qwen-audio-3.1-realtime-flash。麦克风M260C、静息DPDFNet→SeACo唤醒、导览播放期LocalVQE本地识别或Enter打断、控制器续讲与动作沿用。聆听DPDFNet→AGC2→原生16k PCM上传，smart_turn_v2自动判停；回复24k PCM，播放前重采样。Qwen原生联网搜索开启，备用StepFun仍使用用户web_research。

配置`GuideBot/conversation/providers/qwen/config/realtime.json`：`speech_rate`默认1.0，0.5—2.0；如1.2加快，0.8减慢。修改后重启会话。两服务的模型回复、问候和过渡语使用此原生语速，已录制导览讲稿不受影响。`voice`配置音色，`turn_mode`默认smart_turn_v2，`enable_search`控制原生搜索。凭据仍为Git外`~/.config/guidebot/qwen.env`。

```bash
conda activate GuideBot
python main.py --service conversation
python main.py --service tour
# 备用供应商
python main.py --service conversation --voice-provider stepfun
```

运行后由用户按Enter授权设备。按`GuideBot/conversation/config/frontend/wake_words.txt`的当前词唤醒，问候播完后提问。日志应有qwen.dialog_ready、speech_rate和native_search字段、前端降噪/AGC开启、云端自动判停。转录完成不截断仍在上传的语音，以commit或response.created判断云端开始生成。聆听时Enter只记发言起止，stop停止。

导览现场检查：选择点位并Enter；播放期用配置唤醒词或Enter打断，提问后应回复并由本地续讲；切点后旧回复不得恢复旧点位。Flash不依赖云端语音打断，取消旧会话并本地停播。正式硬件链路与取消能力仍需此验收，不能用旧20题离线结果代替。

本次推广只跑无硬件离线测试和prepare，不新发模型请求、不重跑20题、不生成导览音频。历史唯一20题回放及原始回复见AGENT_HANDOFF，不因内容满意与否重跑。

## 正式讲稿音频目录

当前发布包已迁至仓库`assets/audio/tour/bundles/<bundle_id>/`，实际音频在其`audio/`子目录，旁边保留`manifest.json`和`gestures.json`。加载与注册默认根目录现为`assets/audio/tour/`。发布包及准备缓存仍是本地生成资源，由.gitignore排除。历史源录音若已删除，不影响现成发布包播放，但重新生成发布包仍需对应来源。

## 播放期唤醒已接入验收方案

导览现在使用PlaybackEcho（直接继承LocalVQEEcho，仅增加诊断），LocalVQE v1.4 200K、delay=0、默认threads=1，无自动参考校准；不在分段切换时重置DSP或清空参考。AEC输出直接送SeACo 2秒窗/1秒步长，当前关键词小波，热词小波/小波小波。此处理仅用于播放期打断，命中会走原来的停播→收听问题→问答→续讲控制流程。默认导览和--tour-resume-planner均生效。

启动日志应出现frontend.tour_wake及“无自动校准”，结果aec_stats含adapter=PlaybackEcho、calibration_enabled=false、reference_delay_ms=0。完整点位的播放源在assets/audio/point_0/1/2.wav，可按原motion_plans裁切重建正式11段缓存，不要求旧源录音manifest仍存在。当前发布包已离线重建并校验100个原动作；不调用TTS或重新规划动作。

46项定向回归通过；原录音前16.176秒经过实际正式Frontend，与实验LocalVQEEcho输出逐字节一致。尚需现场确认识别触发后真正停播、收听和Qwen回复的体验。
