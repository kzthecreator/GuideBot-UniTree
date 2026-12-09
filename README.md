> Mac浏览器监控：[当前说明](test/docs/browser-rviz-current.md)。先人工启动导航栈，再python tools/navigation/browser_rviz.py start，Mac通过SSH隧道浏览，最后main.py选择point。现有Windows X11流程保留。

# GuideBot-UniTree

宇树G1三任务导览系统。正式入口统一为main.py；默认Qwen、M260C采音、聆听DPDFNet→AGC、云端自动判停。导览录音播放期间用LocalVQE v1.4旁路识别“小波”打断，回复期间不打断。

```bash
conda activate GuideBot
python main.py --check
python main.py                 # 任务1 → 2 → 3；Enter授权后启动
python main.py --task 2        # 单独任务2，默认已在沙盘前
python main.py --service conversation
python main.py --task 2 --voice-provider stepfun
```

正式任务之前，人工启动导航栈，再通过SSH X11打开RViz并确认窗口正常显示，最后运行main.py。所有用户统一此流程；NoMachine联动已归档。main只验证已有栈和窗口，不自动启动或重启。初始化输入0/1/2/3设置对应point的位置和朝向，y保留RViz手动定位；Enter默认全流程/任务1用point0、任务2用point1、任务3用point2。收到定位反馈后，仍需最后一次Enter授权任务运动和音频。--check不要求启动导航/RViz。具体手动命令见[导航工具说明](tools/navigation/README.md)。

--task接受1/2/3；--voice-provider接受qwen/stepfun/doubao。--no-motion仅关闭实时回复的LLM手势规划，导航及预录动作不变。凭据读取本机共享/opt/api_keys，不提交Git。

## 当前目录

- GuideBot/conversation：共同音频与会话逻辑；providers/<供应商>/存云端协议及音色/语速配置。
- GuideBot/task：consultant、guide、elevator三任务；guide/consultant的providers/<供应商>/存完整prompt和技能清单。
- GuideBot/actions、robot、navigation：手势、硬件、导航。
- assets/audio/<场景>/：text.txt、audio.wav、timestamps.json、actions.json及asset.json；assets/navigation存现场点位。
- runtime：ROS2、进程和导航运行基础设施。
- tools：日常素材、导航和唤醒测试工具；test：测试、诊断、维护与文档。
- archive/legacy：历史实现与配置，不作为现役入口。

## 常用工具

```bash
python tools/prepare_assets.py --check
python tools/prepare_assets.py --help
python "tools/task2:guide/test_tour_wake.py" --point 1 --mode simulate
python "tools/task2:guide/test_tour_wake.py" --point 2 --mode real
python test/diagnostics/audio/collect_wake_during_tour.py --detect-wake
```

唤醒实验首Enter授权，后续Enter仅作时间标记。real模式调用Qwen；simulate模式不调用云端。日常导航工具见[tools/navigation/README.md](tools/navigation/README.md)。

[当前配置与验收流程](test/docs/competition-acceptance-20261208.md) · [安装环境](test/docs/setup.md) · [权威交接](test/docs/AGENT_HANDOFF.md) · [历史归档清单](archive/legacy/cleanup-20261208/README.md)。

旧--service tour、--tour-config、--tour-resume-planner已退役；历史说明不代表当前接口。Qwen完整讲稿维护在guide/providers/qwen/prompt.md，素材变更后需同步该文件；续播点只允许选择已讲位置之前的标点边界。
