> 2026-12-08 整合后的正式入口、配置位置与验收以[三任务整合验收](competition-acceptance-20261208.md)为准。本页保留对应诊断与历史行为说明。

---
title: 豆包与StepFun联网搜索配置
file: guidebot-web-search-setup
template: doc
---

豆包可用现有配置开启；StepFun已接入搜索工具及结果回传，可使用现有STEP_SECRET。以下核对日期为2026-12-06；未修改你的密钥。已调用搜索API及实时语音API验证，费用按平台规则计入。

## 当前正式版本（2026-12-07）

conversation与tour默认StepFun＋DPDFNet＋AGC＋云端自动判停。正式web_search.py原样采用用户当前版本（含不超过100字规则，SHA256 322d3ed16f7a60327dd327547c2cce73e491467c086a9e2cd3d582ff3b845ce2）。LLM自行理解问题、生成query并整理回答；不再叠加此前fixed focus、证据摘录、日期改写、强制补查、required_answer等逻辑。搜索接口仍为用户文件的2参数search(secret,query)，共用STEP_SECRET。

STEP_WEBSEARCH仍控制搜索开关，STEP_SEARCH_MAX_CALLS控制适配器每轮实际调用预算；结果数量、HTTP超时和正文截取长度使用用户文件内常量，不使用旧STEP_SEARCH_RESULTS/EXCERPTS/TIMEOUT环境变量。启动时追加用户VOICE_SEARCH_POLICY，搜索结果回传后仍使用同一策略继续生成。详见[默认现场验收](stepfun-default-acceptance.md)。

## 当前状态

| 项目 | 豆包 | StepFun |
| --- | --- | --- |
| 本仓库是否接好搜索 | 已接内置搜索参数 | 已接function工具与搜索API |
| 当前是否开启 | 搜索key已填写并启用 | 已用现有key验证搜索HTTP 200及完整工具回传 |
| 需要准备 | 火山融合信息搜索Custom版API key | 现有STEP_SECRET及搜索API使用权限 |
| 填写后是否直接生效 | 重启豆包会话后可发送开启参数，仍需验收 | 重启后默认启用搜索，STEP_WEBSEARCH=0关闭 |

## 豆包：开通Custom搜索并填写配置

1. 登录[火山引擎豆包搜索控制台](https://console.volcengine.com/search-infinity/web-search?projectName=default)。按照[官方开通说明](https://docs.volcengine.com/docs/87772/2272953?lang=zh)，开通融合信息搜索的 **Custom版**，取得可调用该服务的API key。
2. 当前仓库固定发送`volc_websearch_type=web_custom_api`，所以应开通Custom版；若只开Global版，需要相应修改代码中的搜索类型。搜索key不等于实时语音认证key，不要替换原有`SEEDUPLEX_API_KEY`。
3. 打开本机已有密钥文件，保留其他配置，只新增或更新下面两项：

```bash
nano /home/fk/.config/guidebot/conversation.env
```

```dotenv
SEEDUPLEX_WEBSEARCH=1
SEEDUPLEX_WEBSEARCH_API_KEY=填写火山搜索API密钥
```

4. 保存后退出旧会话，重新启动豆包：

```bash
conda activate GuideBot
python main.py --service conversation --voice-provider doubao
```

5. 按Enter启动、唤醒后问：“请联网查一下珠海今天是否有正在生效的暴雨预警，告诉我信息来源和发布时间。”核对官方来源与时间。仅能回答天气或声称“查到了”不构成搜索已成功的证据；要结合服务响应/工具记录与实际来源验收。

代码`GuideBot/conversation/providers/doubao.py`在搜索key非空、开关不为0时，发送`enable_volc_websearch=true`、`volc_websearch_type=web_custom_api`及搜索key；当前未强制确认服务端搜索已调用，所以“配置发送成功”与“搜索实际成功”须区分。关闭时把`SEEDUPLEX_WEBSEARCH=0`后重启。若同名变量已在启动shell中设置，环境变量优先，须一并检查；不要把密钥粘贴到聊天或终端日志。

## StepFun：沿用现有key，启用已接入的工具

1. 在[StepFun API Key页面](https://platform.stepfun.com/interface-key)准备可调用搜索API的key，确认账户可使用搜索服务。你已有语音key，可优先验证同一个key的搜索权限，不需要先创建第二套凭据。
2. 当前配置仍写入同一文件`/home/fk/.config/guidebot/conversation.env`：

```dotenv
STEP_SECRET=填写StepFun API密钥
```

搜索也使用这项key。当前已接入`STEP_WEBSEARCH`：默认1开启，设为0关闭。重启StepFun会话生效。

3. 官方网页搜索接口为`POST https://api.stepfun.com/v1/search`，以StepFun key作Bearer认证，JSON请求体示例：

```json
{"query":"珠海市气象台 当前生效 暴雨预警", "n":3}
```

返回网页标题、URL、摘要/内容及索引时间。索引时间不一定等于原文发布时间，不能冒充实时路况数据。天气、路况等实时要求还取决于具体数据源，普通网页搜索不保证能查到实时交通。

4. 自动搜索已接入`GuideBot/conversation/providers/stepfun_m260c.py`。

会话先声明搜索function工具。模型请求搜索后，程序调用搜索API。结果附上来源URL与时间，再按调用ID回传。模型随后继续生成语音回复。还需记录搜索调用和错误，以便核实是否执行了搜索。

本次核对的Realtime参数中，工具类型列为`function`和`retrieval`；官方体验页宣传支持联网，不意味着当前仓库已自动启用，也不能把其他Chat API的`web_search`参数直接套进实时接口。适配器已处理函数调用完成、执行搜索、回传function_call_output及response.create；工具前导播报的response.done不会提前结束本轮。握手验证工具回显，失败/来源信息记录在stepfun.search事件。已用真实API验证成功，不再需要额外申请StepFun搜索key。

## 官方依据

- [豆包实时语音协议：内置搜索开关、搜索类型及key](https://docs.volcengine.com/docs/doubao-voice/end-to-end-real-time-voice-full-duplex-version?lang=zh)
- [火山融合信息搜索开通说明](https://docs.volcengine.com/docs/87772/2272953?lang=zh)
- [StepFun Realtime工具参数](https://platform.stepfun.com/docs/zh/api-reference/realtime/chat)
- [StepFun网页搜索API](https://platform.stepfun.com/docs/zh/api-reference/search/search)

## 历史：2026-12-07针对语音的聚焦搜索（现已被用户版取代）

StepFun已接入语音搜索规则（`web_search.VOICE_SEARCH_POLICY`，握手追加），以及当前园区prompt的“联网咨询的语音回答”段。默认先结论、1—3个短句、约120字，必要时保留地区、批次和条件，用户要求详细时可以展开。该长度是生成要求，程序不会截断语音，也不保证模型严格遵守；仍需真实API验证。

工具增加可选`question`与`focus`（截止/天气/路况/住房/预警/其他）。模型应只生成围绕当前缺失信息的query；本地对时效问题补缺少的日期。现场会话使用启动时北京时间日期；历史实验可在instructions明确日期，不能将旧日期回放当成今天的实时验证。

搜索API仍取3条，现不回传每条4000字正文，而是按目标提取最多2段literal evidence，附来源URL、索引时间、可提取的原文时间文本、是否官方域名及回答目标。不调用第二个模型摘要，不生成未经证实的“直接答案”。同等相关时优先官方域名；保留上下文条件；过滤高企辅导会/培训报名与申报截止混淆、园区天气中的机场结果等。珠海查询保留珠海及广东相关材料，此为园区场景启发式，不是通用语义检索或事实保证。对于没有确切截止/实时交通/当前预警的证据，提示明确说明无法确认。

如果模型只给短搜索承诺、未调用工具且可识别为联网主题，程序最多进行一次本地补查，将证据作为明确标注的用户消息注入再请求直接回答（不伪造function_call_id）。补查前发送pending_search事件，使现场会话进入搜索等待预算；不是每题强制搜索，也不能修复云端根本没听到或没开始回应的输入。正常tool调用仍按call_id回传结果。既有一次聆听阶段搜索上限保留，硬上限6，第7次请求抛错避免循环；第4次起是否实际执行取决于配置。

可以在本机`conversation.env`增加以下非密钥配置，重启后生效：

| 配置 | 默认值 | 范围 |
| --- | --- | --- |
| `STEP_SEARCH_RESULTS` | 3 | 1—8 |
| `STEP_SEARCH_EXCERPTS` | 2 | 1—4 |
| `STEP_SEARCH_TIMEOUT` | 20秒 | 1—60 |
| `STEP_SEARCH_MAX_CALLS` | 3 | 1—6 |

`STEP_WEBSEARCH=0`不声明工具、关闭搜索及本地补查。搜索事件保存聚焦query、focus与精简证据；不能把说出“查到了”视为执行过搜索。真正实时路况仍需专用实时数据源，当前未接地图导航API。

验证：2026-12-07按StepFun＋DPDFNet＋AGC＋自动判停开始原20题回放，拟审阅联网题2/8/11/15/19；握手HTTP402，在0音频处失败，未得到新版回复。不得声称缩短了模型回答或改善回答率/时延。使用旧实验保存的5次搜索结果，仅离线比较证据序列化长度，32166→7449字符（减少76.8%）；这不是token数、语音长度或准确率。数据见 `~/.local/state/guidebot/experiments/stepfun-voice-search-20261207-001453/`。


### 账户恢复后的真实验证

用户确认可用后，已在 `stepfun-voice-search-20261207-002014` 完整跑原20题（StepFun+DPDFNet+AGC+自动），5道联网题均有实质回应。首轮5题合计1586→330字符、348.88→77.82秒实际回复音频，不能当作首包更快。首轮仍有市区路况冒充具体路线ETA、预警目标误标weather、住房政策不足的问题；已对路线/预警增加证据不足的明确短句兜底并纠正显式预警目标，最后独立补测实际播报自然的无法确认句，不读内部指令。住房补测虽提条件和入口，仍无证据证明批次当前开放却说正在申请；申报截止复测也未确认，不计任务完整完成。

`required_answer`通过“请原样说”用户文本与既有短播报协议请求，不把程序说明当语音。路况证据候选检查不接受只有市区拥堵/速度的材料；预警要求官方域名、对应日期及预警信号材料，缺少则只说明无法确认。这是保守启发式，不是实时数据接口，也不是事实正确性保证。后续补测是独立片段，不冒充修复后全20题复跑；初始完整回放、各次失败和修复均保留。详见 `test/docs/research/stepfun-voice-search.md`，38项最终相关测试通过。
