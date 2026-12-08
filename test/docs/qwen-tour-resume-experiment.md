# Qwen函数规划续讲：独立现场实验

## 入口

```bash
conda activate GuideBot
python main.py --service tour --voice-provider qwen --tour-resume-planner
```

选择0/1/2点位，再按Enter授权启动。播放中按Enter，或说`GuideBot/conversation/config/frontend/wake_words.txt`当前词（当前“小波”），打断后等待“正在听”再问。聆听中的Enter仍只记发言起止。输入0/1/2切点，stop停止。实验只测试语音，不接受--gestures或--gesture-backend。未带--tour-resume-planner的入口保留原逻辑。

直接播放assets/audio/point_0.wav、point_1.wav、point_2.wav完整录音，不依赖旧11段发布包。当前旧发布包目录已不在磁盘，本实验未将它恢复；正常tour若仍依赖它需另行恢复，此次不混入修改。

## 数据

相邻的point_0.timestamps.json、point_1.timestamps.json、point_2.timestamps.json有64/841/873个字或英文/数字词单元。通过音频SHA256、讲稿文本、锚点数量和单元偏移校验。

本次尝试重新运行本地FunASR时，特征出现NaN，GPU和CPU都未生成有效结果。因此最后产物**复用已存在且与原音频哈希匹配的离线FunASR字起始锚点**，去掉旧分段插入的静音偏移，换算到完整point时间轴。不是新推理，不生成伪造字结束时间。脚本：test/tools/tour/align_point_audio.py。它只导出已有对齐，不会调用模型API。

## 处理逻辑

1. 打断时，本地冻结point、估计已播时间和唯一interruption_id，停止讲稿播放。
2. 新Qwen问答连接只接收点位名、标识、导览prompt和园区资料。已讲文本通过函数查询。
3. 模型先调用tour_resume(action=context, interruption_id=...)。返回从本point开头到被打断字的spoken_prefix，以及可选标点边界。
4. 模型回答问题并自然衔接，同轮再调用同一函数action=plan，选择boundary_id。模型不能直接提交任意秒数或字偏移。
5. 本地校验本次打断标识、point、前置context调用和合法边界，保存音频偏移。
6. 模型已说完再提交plan时，不再额外请求一轮口头确认。若模型先提交plan再回答，也支持等实际回答播完。
7. 云端回复生成结束且本地回复音频排空后，按已确认偏移播放原WAV；没有原来的1秒额外等待和固定过渡语。

位置以完整文本偏移唯一命名，可区分重复句。候选边界来自逗号、句号、问号、感叹号、分号、冒号、顿号后，以及开头。切点不允许落在这些语义边界之外。时间戳与硬件游标均有估计误差，因此切音是否自然需现场听验。

没有有效计划则暂停讲稿并记tour.planner.no_plan；旧标识和切点前的计划会拒绝，不擅自退回旧恢复点。语音模块、原生搜索和语速配置沿用Qwen设置。动作不在这轮实验范围。

## Prompt与实现

- GuideBot/task/guide/config/resume_planner_prompt.md：本次函数查询、回答、提交和衔接要求，可编辑。
- GuideBot/task/guide/config/prompt.md：导览通用身份与问答要求，保留。
- GuideBot/task/guide/resume_planner.py：上下文截取、标点边界和计划校验。
- GuideBot/task/guide/qwen_resume_experiment.py：完整音频播放、打断游标、函数回调与续播。
- GuideBot/conversation/providers/qwen_realtime.py：可选工具调用协议；普通Qwen不配置工具时保持原路径。

## 建议打断例子

| 点位 | 原录音约秒数/关键词 | 问题 | 主要观察 |
|---|---|---|---|
| 0 开场 | 约6秒，“讲解员” | 你接下来会介绍哪些内容？ | 已讲前缀是否正确，衔接后是否从标点处续播 |
| 1 沙盘 | 约109秒，“2200套人才公寓” | 一免两减具体是什么意思？ | 回答相关问题后是否自然回到配套讲解 |
| 2 企业墙 | 约59秒，“一中心一站点三平台” | 三个平台分别是什么？ | 不从“一站点”或词语中间突然开播 |
| 2 企业墙 | 约141秒，“34位” | 这34位代表的人员构成是什么样的？ | 模型拿到的前缀是否包含正在讲的代表信息 |

以上秒数是原完整WAV时间，不是进程启动时间；已经续播时以实际听到的词为准。可先只用Enter排除本地唤醒延迟，再试“小波”。同一点连续打断两次，并在回复时输入另一点位编号，检查旧计划不会恢复旧音频。

## 验收日志与已验证范围

检查session/events.jsonl的tour.planner.interrupted、tour.planner.function(action=context/plan)、tour.narrating(offset_s)。前缀、候选边界和选定位置均保留；原始Qwen函数事件也记录。缺计划不算通过。

20项无设备离线回归通过：边界/重复文本/旧标识/音频篡改/工具去重/工具轮不提前结束/终结plan不再生成确认/缺计划暂停/默认Qwen回归。实际三份源音频prepare/read_pcm通过，Mock运行实际控制器打断→context→plan→续播→切点隔离通过。

没有启动现场设备，没有调用Qwen API，也未基于模型回答重跑实验。Qwen是否按prompt稳定调用两次工具、衔接是否自然、实际播放是否切字，交由本次现场验收；不宣称已完成这些验证。
