> 当前：实时动作与实时回中性固定0.7秒；正式导览按相邻姿态在0.5～1秒内计算过渡。关键词、核心和录音保持；新包`3985f917fcfb18f5f172f8294d12d6bf483facadabbd97ce9fecc82d621f896f`。已有会话需重启。
>
> [新规则对照、音频和时间线](http://100.101.36.77:8778/adaptive-transition-20261205/) · [编辑与演示](http://100.101.36.77:8780/) · [动作验收](http://100.101.36.77:8781/)

# 当前正式导览

已确认的豆包语音和动作现已替换原StepFun导览，直接读取 `GuideBot/task/guide/config/`。
连续开场14.52秒、沙盘段193.78秒、企业段208.55秒，合计11个播放片段、100个动作。
音色 `zh_female_vv_uranus_bigtts`，豆包原生语速0；打断问答也绑定相同音色和语速。

## 启动

```bash
cd /home/kwx/GuideBot-live-A
bash test/tools/tour/run.sh
```

脚本使用命名环境 `GuideBot-timestamps-gpu` 的Python3.8。选择起播点位并回车启动，
直接回车从开场开始。旧命令 `bash test/tools/tour/run_version.sh new` 兼容指向当前正式导览。
普通 `main.py --service tour` 也默认选择豆包；普通实时对话也默认选择豆包，显式`--voice-provider stepfun`仍可选择StepFun。

## 播放、打断与续讲

- 导览播放中说“小创”或空回车均可打断，看到“正在听”后提问。等待回答时不另开语音唤醒，只可用回车取消等待；stop退出。普通对话先语音唤醒，回复期间不打断，空回车停止。见[统一语音控制](conversation-controls.md)和[验收流程](doubao-m260c-acceptance.md)。
- 播报中在启动终端直接按空回车，进入同一套打断/问答/按句续讲流程。
  看到“正在听”后再开口。回答播放中按回车会取消旧回答并重新收听；已经收听时再次回车不会重复开轮。
  启动前选择起播点位的空回车仍表示从开场开始；运行中退出请用 `stop` 并回车。
- 回答实际播完后，从被打断句子的开头续讲；已经过去、准备窗口不足的动作不会追赶补做。
- 回车打断后10秒不说话会恢复导览；回答中再按回车可重新提问。
- 按提示人工到达下一点位，输入 `arrived point_1`、`arrived point_2`。没有启动自主导航。
- 输入0/1/2并回车切换点位；`pause` / `resume` 暂停/继续，`status` 查看状态，`stop` 退出。

ASR文字确认方案暂未接入，仍是本地关键词命中后打断、再开放豆包问答。
离线回放发现纯播报直接送关键词模型仍有误命中，现场可靠性需继续核验；
[阈值对照与录音](http://100.101.36.77:8778/wake-threshold-002-20261204/)。

## 当前正式续讲切点（2026-12-05已确认启用）

采用用户试听确认的完整逐句切点版本。46句均有独立切点，不再固定提前0.25秒，
也不再因缺少当前句切点而退回前一句；重复打断保留当前续讲句。
原录音、100个动作及原文字时间锚点保持与确认版一致。
35处段内句界已用离线ASR开头文字交叉检查，另外8处沿用独立音频片段起点。
ASR只用于离线审阅，没有接入或改变运行时唤醒词方案。

[已确认切点试听与波形时间线](http://100.101.36.77:8778/sentence-resume-complete-20261205/)
提供全部43处句间边界、原7处漏检位置、独立短片与自由试听。
[正式发布与离线验证](http://100.101.36.77:8778/tour-official-20261204/)

直接使用原启动命令，不需要额外的候选配置参数。
正式配置为 `GuideBot/task/guide/config/`，release.json记录音频包和续讲表版本。
运行时日志记录句ID、PCM采样切点、音频SHA及播放进度估算方式。

## 配置与检查

- `GuideBot/task/guide/config/speech.json`：正式导览的模型、音色及原生语速。
- `GuideBot/task/guide/config/points.json`：讲解点和完整原文。
- `GuideBot/task/guide/config/motion_plans/`：与当前音频对应的文字时间锚点及动作。
- `GuideBot/task/guide/config/release.json`：当前发布状态、音频包ID和点位统计。
- `GuideBot/conversation/providers/stepfun/config/speech.json`：独立的StepFun普通问答/素材工具配置，与当前导览分开。

无需生成新语音即可检查或从已对齐的录音重新注册：

```bash
bash test/tools/tour/run_version.sh --check
/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python test/tools/tour/prepare.py --dry-run
/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python test/tools/tour/prepare.py --gestures
/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python test/tools/tour/check_versions_flow.py
/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python test/tools/tour/check_versions_flow.py --terminal-wake
```

以上检查不播放、不启动机器人，也不调用TTS或重新选择动作。
修改文案或语音参数后，需要重新生成录音并对齐，不能只改配置后沿用旧音频。
运行使用已注册的音频包，原始录音与API凭据均在Git外。

## 已移除的原方案

原StepFun导览配置已被当前方案替换，6个旧音频包、68个不再引用的缓存、
4个旧录音源目录、3个明确标记StepFun的旧演练目录以及原方案留档已清理。
原 `original` 切回入口已退役，不再恢复旧资源。历史实验报告作为记录保留，不用于正式导览。

## 网络与启动准备

本地模型用于现场问答的实时动作对齐；导览的录音与100个动作不在启动时重算。
日志分别记录前端、对齐模型加载/预热、动作服务、握手、云端会话与音频初始化耗时。
豆包连接使用单连接TCP MSS=1200，保留TLS和证书校验，未修改系统网络。
建连最多3次临时故障重试，成功即继续；权限类4xx直接报错。

只检查云端连接，不启收音、播放或机器人：

```bash
/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python test/diagnostics/audio/probe_doubao_connection.py --tour-config GuideBot/task/guide/config --start-point 1 --count 2
```

## 克隆仓库后的资源恢复

Git包含配置、动作规划、发布清单及`assets/audio/tour/`中的3份正式原录音；生成音频包、模型、凭据和现场录音不提交。
克隆后执行`python test/tools/tour/prepare.py --gestures`，从已确认原录音离线生成11段播放资源并校验动作，不调用TTS。
规划中的原机器路径不存在时，自动按source_sha256从仓库音频清单查找，保持音频字节与已发布bundle身份。
随后运行`python test/tools/tour/check_versions_flow.py`验证；输出仍在`${XDG_DATA_HOME:-~/.local/share}/guidebot/tours/`。
详见`assets/audio/README.md`。
唤醒模型、凭据的外部位置见根 README；主机依赖安装见 `test/docs/setup.md`。

编辑器草稿位于 `~/.local/share/guidebot/tours/action-editor/`，不会自动写入正式配置。
维护者发布前应将确认的动作计划应用到 `GuideBot/task/guide/config/motion_plans/`，重新注册并执行
音频/动作校验，更新 release 清单，再进行现场验收。
