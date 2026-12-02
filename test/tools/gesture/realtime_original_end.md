# 实时原结束时间截断策略（已转正式默认）

启动：`bash test/tools/gesture/realtime_original_end.sh`。按Enter才授权硬件。测试进程设置GUIDEBOT_GESTURE_EXPERIMENT=original-end；用户实机验收后，正式main.py的conversation手势入口也默认启用此策略；本脚本保留兼容。正式导览的预编排方案保持原状。

首次获得完整锚点时冻结每个候选的原始动作窗口。超过原end_s跳过；迟到但尚未结束时，只使用剩余窗口，保持原动作速度，不加速核心。在原end_s发停止请求；静态姿态也到点停止，后续动作不占用被后移动作窗口。原生停止包含制动，ROS轮询为5ms，IPC与制动均有延迟，因此不能承诺物理运动在绝对时刻零误差停止；实机尚未验证。

测试模式从模型可见库移除B_Lateral_Beat，调度层再次拦截；全局actions.json未改。语音音频不改、不等待动作。此实验允许动作未走完即截断。

事件：original_end_test、original_end_expired、experiment_disabled_action、gesture.cutoff（deadline/observed）。未完成的截断结果为original_end_cutoff_stop_requested，不表示完整动作完成。

验证：4项实验测试含生产motion_node execute的确定性时钟到点停止测试通过；原anchor_grace回归通过。相关执行器测试存在既有32!=29动作数量断言失败，其余通过。未启动机器人或播放音频。
