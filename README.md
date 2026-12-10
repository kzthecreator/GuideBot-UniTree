> Mac浏览器监控：[当前说明](test/docs/browser-rviz-current.md)。先人工启动导航栈，再python tools/navigation/browser_rviz.py start，Mac通过SSH隧道浏览，最后main.py选择point。现有Windows X11流程保留。

# GuideBot-UniTree

宇树G1三任务导览系统。正式入口统一为main.py；默认Qwen、M260C采音、聆听DPDFNet→AGC、云端自动判停。导览录音播放期间用LocalVQE v1.4旁路识别完整“小波小波”打断，回复期间不打断。

```bash
conda activate GuideBot
python main.py --check
python main.py                 # 任务1 → 2 → 3；Enter授权后启动
python main.py --task 2        # 单独任务2，默认已在沙盘前
python main.py --service conversation
python main.py --task 2 --voice-provider stepfun
```

正式任务前仍人工启动导航与RViz。运行main.py选择初始point并核对激光后，确认关闭监控、保存实际位姿并让导航常驻待机；最后Enter才授权任务音频和运动。站定时保留地图、AMCL、扫描标定和Nav2进程，暂停输入与高频计算；移动前恢复新数据、注入保存位姿并验证0.5秒稳定，到点后再次待机。M260C软件采集块为16ms（256样本），原生串口帧不变。整场复用语音权重和扬声器SDK，会话结束退出自己的导航栈。更新代码后须先重启旧导航进程。[现场验收与日志](test/docs/stationary-navigation-acceptance.md)。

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
