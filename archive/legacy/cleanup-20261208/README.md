# 2026-12-08 历史链路归档

本目录为历史证据，不是可直接运行的工具包；原脚本中的路径、导入和模型参数保留历史含义，不保证可执行。manifest.json记录搬移与快照。

- GuideBot/task/guide/config：旧分段讲稿、TTS参数、发布记录、动作与审阅资料。
- GuideBot/task/guide/qwen_resume_experiment.py：旧独立Qwen续播实验。
- test/tools/tour：旧讲稿准备、审阅、版本实验。
- test/diagnostics/audio：旧20题回放、修复、报告工具。
- test/unit：这些旧流程的专属测试。
- snapshots：部分仍有现役功能的文件修改前快照，不会由活动测试集收集。

旧--service tour、--tour-config、--tour-resume-planner入口退役。当前使用python main.py --task 2；重复打断测试使用python tools/test_tour_wake.py --point 1 --mode simulate或real。素材工具为tools/prepare_assets.py。collect_wake_during_tour.py诊断基线仍保留。

共享播放/控制器/动作验证/音频工具仍由正式链路调用，因此不整文件搬走。当前assets/audio素材、导航点位、地图、供应商prompt和API外部凭据保持原位。
