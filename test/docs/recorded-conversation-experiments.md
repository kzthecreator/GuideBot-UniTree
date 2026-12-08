# 使用实机会话做离线流式实验

默认样本为 `~/.local/state/guidebot/ros2/foxy-wo5jq702/session`：4轮完整回复、137条原始文本增量、300条音频到达事件。输入与音频保留在Git外，不依赖手动下载的recordings目录。

在仓库目录执行：

```bash
conda activate GuideBot
python test/experiments/gesture/replay_session.py prepare
python test/experiments/gesture/replay_session.py replay
python test/experiments/gesture/replay_session.py replay --wall-clock
python test/experiments/gesture/replay_session.py align
```

- `prepare`：校验并导出fixture.json和4份16kHz WAV，默认到 `~/.local/state/guidebot/experiments/wo5jq702-stream`。文本增量必须能重建最终原文，音频长度必须匹配全部云分片，否则失败，不伪造或填补。
- `replay`：读取相同流式文本/PCM、已解析动作与已记录锚点，通过当前真实Scheduler验证下发序列和跳过原因，默认虚拟10ms时钟，几百毫秒完成。
- `replay --wall-clock`：保留原始到达节奏，包含两轮之间的停顿，但仍不播放音频。
- `align`：按原始到达节奏向当前GPU标点窗工作进程发送文本、PCM和done，重算真实时间戳；不使用记录中的锚点作为输入。

以上命令不调用任何API，不使用麦克风/扬声器、不连接ROS或机器人。可用 `--session /path/to/session --output /path/to/fixture` 更换输入和输出。不要将输出目录置于Git内。

## 测试新动作Prompt

```bash
python test/experiments/gesture/replay_session.py plan
```

这一步**显式调用DeepSeek动作API**，读取当前 `GuideBot/actions/prompts/prompt.md`；StepFun仍被录制的输入流替代。真实GestureService消费录制文本和播放事件，使用录制时间锚点，运动完成用模拟定时回执。无机器人或音频设备。每次结果写入独立deepseek-*目录，含使用的完整Prompt、fixture摘要和手势日志。只需DeepSeek密钥，不要求StepFun密钥。

本轮未实际联网运行plan；接线测试使用假动作模型。若要比较时间戳算法，使用独立align实验；plan不会自动替换为上一次align输出。`stream_inputs`是可复用输入接口，按事件顺序提供text_delta/text/audio/done及记录的播放/锚点事件，audio含16kHzPCM bytes，可用于下一轮策略实验。

## 绘制与生成HTML

业务与GPU实验均运行在GuideBot Python3.8。绘图仅使用本机已有的系统Python3.8/matplotlib，不新增依赖或改变requirements：

```bash
/usr/bin/python3 test/experiments/gesture/session_timeline.py \
  --fixture "$HOME/.local/state/guidebot/experiments/wo5jq702-stream" \
  --output "$HOME/.local/state/guidebot/experiments/wo5jq702-stream/timeline"
python test/experiments/gesture/session_report.py
node /home/fk/.agents/skills/answer-me-with-html/scripts/am.mjs render \
  "$HOME/.local/state/guidebot/experiments/wo5jq702-stream/timeline/report.md" --no-open
```

生成4张同轴时间图、timeline-data.json和HTML草稿。网页嵌入完整图片；每轮附完整回复、请求原文/开始/首动作可用/批次返回、动作计划起止/目标帧/下发/拒绝结果。橙色显示轨迹占用交集，含0.1秒截止余量。新规划实验的可视化另行接入，不将历史时间轴标成新模型效果。

## 保真与证据边界

保存的speaker-16k.wav已经经过重采样、固定增益与限幅，正是原时间戳链路接收的PCM。没有保存原始24kHz网络base64；按原始分片长度恢复16kHz分片，包含连续采样游标处理。文件摘要在每次消费时验证。

原始DeepSeek SSE字节未保存，默认回放使用已校验/绑定后的关键帧意图，因此不能用于重新评价Prompt；plan才是新模型实验。历史轨迹图优先使用最后调度记录；无调度记录的拒绝候选，按最终锚点和导出时资产重建，并在timeline-data标注basis。已下发不等于实测关节轨迹，播放范围也是SDK无设备回执情况下的估计。

## Prompt文件说明

| 文件 | 使用位置 | 作用 |
|---|---|---|
| GuideBot/actions/prompts/prompt.md | SemanticPlanner默认stream | 正式在线，纯原文引用，每批最多3条 |
| GuideBot/actions/prompts/preplan_prompt.md | SemanticPlanner(mode='preplan') | 正式离线讲解片段，最多100条 |
| GuideBot/actions/prompts/reference_stream_prompt.md | Catalog.messages → 实验reference_planner | feature旧结构化输入在线对照 |
| GuideBot/actions/prompts/reference_preplan_prompt.md | Catalog.messages → 实验reference_planner | feature旧结构化输入离线对照 |

四份不会同时输入正式模型。两份正式Prompt的完整规则/协议/示例均可见，只有动作库后台追加。reference留在developer下是选择性迁入feature时保留的对照路径，容易混淆，后续可迁入实验目录；本轮未移动或修改任何Prompt。

## 可编辑HTML时间轴

运行 `python test/experiments/gesture/html_timeline.py`，生成默认fixture目录下的 `html-timeline/index.html` 与 `data.json`。页面完全离线、自包含，模板为 `test/experiments/gesture/session_timeline.html`。每轮共用播放起点为0的秒轴，分为语音句子、DeepSeek请求、动作计划、下发或拒绝四组；支持缩放、详情、精确表及JSON/CSV导出。原始数据路径和两时钟换算公式在页面底部。

测试：GuideBot Python运行 `-m unittest test.unit.gesture.test_html_timeline test.unit.gesture.test_recorded_stream`，7项通过；四轮脚本冒烟与Firefox headless渲染通过。生成HTML中的数据与导出JSON一致，原文中的HTML终止标签被安全转义。

## 锚点宽限策略回放

`python test/experiments/gesture/replay_session.py replay --anchor-grace` 使用相同录制候选、文本和音频到达节奏，启用当前1.5秒句域宽限；输出在fixture的 `anchor-grace` 子目录，不覆盖历史基线。普通replay显式关闭宽限，继续断言历史5下发/7跳过。宽限回放的完成回执按新命令期限估计，不能复用旧时间表回执；结果明确标记 `estimated_completion=true`，不是设备实测。

四轮录制候选回放：12候选、6模拟下发（其中2个容错）、6跳过（宽限耗尽1、句域不足2、冲突3）。成功下发净增1；其中容错动作占用改变后续冲突，不能把2次容错视为净增2。没有调用StepFun/DeepSeek，没有播放音频或连接机器人，也没有重新评价新Prompt效果。

## 录制StepFun流实机播放验收

在GuideBot环境运行：

```bash
python test/experiments/gesture/play_recorded_stream.py --gesture-backend unitree
```

默认读取 `~/.local/state/guidebot/experiments/wo5jq702-stream` 四轮已导出录音。`--round 4`只回放第4轮长回复，`--fixture PATH`换fixture。`--dry-run`仅验证录音哈希与分片，不启动ROS/GPU/API/设备；省略backend或使用simulated时仍真播音频，但手势模拟。

按Enter之后才启动ROS、GPU标点窗、机器人扬声器和可选真机运动出口。文本和16kHz处理后参考音频按录制到达间隔输入；当前DeepSeek Prompt重新生成动作，时间戳由当前GPU重新计算。忽略历史计划、时间戳、播放时钟和完成回执；播放起点与结束来自当前播放器回调。不开麦克风，不调用StepFun；仍读取现有conversation.env中的DeepSeek配置并调用其API。原24kHz网络PCM未保存，音频使用原16kHz固定增益扬声器参考，不再次加增益或重采样。

Ctrl+C停止回放并释放本工具的运动资源。结果在打印的ROS会话session目录：recorded-playback.jsonl、recorded-provenance.json、recorded-result.json，以及当前对齐和动作日志。只经过无硬件适配/流程测试与dry-run，需现场Enter验收；不会在交付命令前自动运行真机。

### 启动进度与ROS资源端点修复

2026-11-27的两次用户回放在GPU模型加载/预热时被Ctrl+C中断，尚未到扬声器初始化。独立测量本机模型初始化20.446秒（CUDA预热2.124秒）；现在逐阶段显示started/ready并每2秒显示等待时长，结果保存status与phase，中断标记interrupted。

另经真实ROS图验证发现原入口漏了受管会话必需的resources.sock；已补RecordedResources端点，按session/generation校验activate/deactivate/health/heartbeat，ROS仍负责会话生命周期。停止/故障使回放stop事件置位。真实图已验证规划代理启动成功，证据 ~/.local/state/guidebot/ros2/foxy-pfkpu2h9。此验证没有提交文本/音频，不调用模型或硬件。此前仅mock流程的14项通过不能当作真实ROS接线已验收；本次用实际图补齐验证。

## 整句宽限更新与本次实机候选回放

用户授权取消保持必须原句内结束、多锚点启用宽限、以整句替代固定1.5秒。新策略以“启动时首锚点所属句尚未结束”为准，完整核心与保持可跨句；平移保持帧间比例与完整时长，保护后续已可编译且原本按时的窗口。Anchor消息新增has_end/end以保留GPU已有末字结束时间；本机ROS两个接口包已重建并验证实际消息往返。

对foxy-pkou7q4h的新实机候选按历史到达节奏重放：旧业务下发逐轮0/2/1/8，新策略模拟下发1/3/2/8。第3轮两锚点候选启用宽限，但仍因完整窗口会挤占后面的节拍而被保护规则拒绝，符合用户“不冲突才继续”的要求。回放不重新请求模型，沿用历史start-only锚点、估计完成回执；不是新增真机成功数量。证据 ~/.local/state/guidebot/experiments/wo5jq702-stream/sentence-grace-pkou7q4h/{result,events}.json。
