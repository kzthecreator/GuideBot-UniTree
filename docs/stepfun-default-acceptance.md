---
title: StepFun默认回复链路现场验收
file: stepfun-default-acceptance
style: off
---

## 当前默认

conversation与导览（CLI名称tour）均默认StepFun＋M260C＋DPDFNet＋AGC＋云端自动判停。新版web_research由用户提供，正式文件为GuideBot/conversation/web_search.py，包含“不超过100字”规则；原样采用，不再叠加旧固定分类、强制补查或固定兜底。

```flow
静息麦克风 -> DPDFNet唤醒前端 -> SeACo唤醒
SeACo唤醒 -> 聆听
导览播放参考 -> LocalVQE v1.4 -> SeACo打断唤醒
SeACo打断唤醒 -> 聆听
导览回车 -> 聆听
聆听 -> DPDFNet -> AGC -> StepFun: 20ms分包，16k转24k
StepFun -> 云端自动判停 -> 回答
回答 -> 导览本地续讲: 仅导览
```

唤醒仍不加AGC、不加VAD门控。AEC只在导览需要打断的播放期使用；聆听不做AEC。普通对话播放时不打断。默认不启用本地VAD强制提交或SenseVoice校验。降噪和AGC采用固定20ms输入帧，适配M260C的16ms采集包；监听处理状态独立于唤醒降噪状态。

## 测试普通对话

```bash
conda activate GuideBot
python main.py --service conversation
```

按Enter授权启动；说“小创”，问候播放结束、看到“正在听”后问：“园区人才居住配套怎么样？”接着问：“请查一下珠海今天下午会不会下雨？”

启动应显示StepFun、M260C、DPDFNet→AGC、新版联网搜索，以及“云端自动判停（未开启强制提交）”。frontend.ready应显示DPDFNet降噪和AGC开启。停顿后由云端自动回应，不要按Enter提交。聆听时Enter仅记发言起止；输入stop并回车退出。

## 测试导览

```bash
python main.py --service tour
```

选择点位并按Enter启动；保持现有预录讲解音频，不重新生成。播放中先按Enter打断，看到“正在听”后提问；回答播放结束，应从被打断片段的确定续讲位置继续。再试说“小创”打断，并问同一个问题。

导览回复也应为StepFun、DPDFNet＋AGC、自动判停。输入点位编号切换；切点后旧问题不能恢复旧点位。输入status查看状态，输入stop并回车结束。需要原有真实动作时，按此前操作加--gesture-backend unitree，本次先验收纯语音命令。

## 复盘位置

会话结束会打印日志根目录。session内microphone-16k.wav是原声，microphone-denoise-16k.wav为降噪轨，microphone-agc-16k.wav为AGC轨；microphone-uploaded-16k.wav记录实际上行前端音频，microphone-uploaded-24k.wav为StepFun线上采样率。默认保留录音；具体文件以前端audio-index.jsonl为准。

联网调用看stepfun.search.started/completed；正常自动模式不应出现stepfun.explicit_submit。Enter标记仍只用于复盘，不控制提交。若未回应，先保留完整目录供检查，不因回复内容自动改代码重跑。

## 已完成的离线检查

604项无硬件单元测试通过，含两种服务默认路由、共享StepFun工厂、server_vad、工具回传、导览打断/续讲/切点隔离、前端降噪→AGC顺序和关闭清理。真实2秒录音的32000个输出采样逐字节等于原实验DPDFNet＋AGC链路，验证了16ms采集分包与20ms处理的适配。

现场收音、机器人扬声器、唤醒距离和同时运行性能仍由以上Enter验收确认。本次未自动启动硬件、未重跑云端问答实验、未安装依赖或重生成导览音频。
