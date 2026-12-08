# 导航人工工具

路径与命令见 [导航集成说明](../../../docs/navigation/README.md)。

- `mapping.sh`：建图、RViz、保存地图、停止建图。
- `setup.sh`：手动检查导航独立环境，按需构建原 Humble 镜像；未自动执行。
- `route_points.py`：宿主标准库工具，采集目标后保存/修改配置目录中的路线。
- `clear_on_capture.py`：宿主工具，仅录点会话清代价地图；不用于运行中的导览。
- `tour_ctl.py`：宿主工具，status/next/stop；沿用原控制通道。
- `bridge_enable.py`：宿主工具，显式 `--enable-file` 管理桥使能。
- `read_amcl_pose.py`、`set_initial_pose.py`、`cancel_preview_goals.py`：在 Humble 容器执行。

已按用户后续要求新增 `next_on_enter.py`：到站按 Enter 放行下一站，仅用于测试；原 runner 必须不带 `--auto-continue`。没有新增自动讲解或比赛菜单脚本。
