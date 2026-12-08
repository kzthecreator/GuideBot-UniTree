# 实时语音供应商

- `qwen/`：Qwen实时协议、会话和`config/realtime.json`。
- `stepfun/`：StepFun实时会话、搜索、TTS和`config/speech.json`。
- `doubao/`：豆包实时会话和`config/realtime.json`。

这里负责云端协议与供应商参数，不再抽取或拼接业务知识库，也不在初始化/搜索续答时追加自然语言规则。

业务指令来自对应任务的`GuideBot/task/<任务>/providers/<供应商>/prompt.md`。
导览续播函数的说明与参数定义也在对应任务供应商目录的`skills.json`中。
导览额外附带技能所需的点位/打断标识JSON；工具定义、用户音频和工具返回数据仍通过协议发送。
正式任务与`tools/test_tour_wake.py --mode real`读取相同的任务Qwen prompt和技能白名单。

修改prompt、音色、语速、搜索开关后重启会话。凭据继续读取外部`/opt/api_keys`，不放进供应商代码目录。
