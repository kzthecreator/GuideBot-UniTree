# 导航现场工具

在仓库根目录、`GuideBot` Conda 环境运行。`--help`不启动任何设备。工具复用已验证的05导航栈、传感器桥和运动保护，不安装新依赖。

## 1. 录制并替换地图

先结束正在运行的比赛任务，并在导航栈终端Ctrl+C；不能让旧定位与SLAM同时运行。在NoMachine桌面终端：

```bash
python tools/navigation/record_map.py --rviz
```

第一次Enter启动建图；使用原有遥控方式移动机器人，尽量覆盖所有路线并回到起点闭环。第二次Enter保存地图。只有map_saver成功且文件可读才替换；Ctrl+C或q放弃，不发布新地图。

- 当前地图：`assets/maps/current/`，默认名称`competition`（可用`--name`修改）。
- 旧地图：`assets/maps/archive/<时间>-<编号>/`，仅归档地图YAML和图片，不归档点位。
- 当前地图绑定：`assets/navigation/map.json`。
- 建图日志：`~/.local/state/guidebot/navigation/tools/`。
- 此工具不发送运动命令，需要操作者自行移动机器人。

## 2. 按顺序录点或覆盖一个点

```bash
python tools/navigation/record_points.py
# 仅调整企业展示墙点位：
python tools/navigation/record_points.py --point 2
```

工具启动或复用当前地图的定位栈，**不会启用底盘运动**。如果尚未打开导航RViz，在NoMachine另一个终端运行工具打印的`rviz`命令；在RViz确认定位和朝向，必要时用2D Pose Estimate校正。

每次提示后按一次Enter就读取此刻的新鲜`map → base_link`变换并保存，没有额外的开始/结束标记：

1. 录入point0（接待位）
2. 录入point1（沙盘前）
3. 录入point2（企业展示墙）
4. 录入point3（电梯）

点位覆盖保存到`assets/navigation/points.json`，不创建历史文件。完整重录在第一次成功保存point0时清空旧点，之后逐个保存；中途退出会保留已录点。指定`--point`只修改该点，保留同地图其他点。地图换过后必须完整重录，不能把旧地图的坐标混入新地图。

到达朝向和讲解朝向均使用录入时的朝向。正式任务优先读取这份素材，point3就是任务三的电梯目的地；没有新素材时仍兼容原`GuideBot/navigation/config/competition.json`。

## 3. Enter逐点导航

```bash
python tools/navigation/test_route.py
```

默认第一次Enter先前往point0，后续每次Enter只走下一站：point1 → point2 → point3。到达确认后才出现下一次Enter提示，不自动连续前进；q或Ctrl+C退出并撤销本轮导航。

如果确认机器人已经在point0，使用以下选项，第一次Enter直接前往point1：

```bash
python tools/navigation/test_route.py --already-at-point0
```

此时顺序为point1 → point2 → point3。如果定位不对，先退出工具，通过RViz校正实际当前位置和朝向，再用默认命令先走point0。工具不会把当前位置强行设置为point0，也不会绕过定位、避障和控制权检查。

定位栈在录点/导航工具退出后保留，方便继续用RViz。需要停止时：

```bash
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh stop
```

试走日志在`~/.local/state/guidebot/navigation/tools/route-*/navigation.log`。

正式main.py比赛任务已自动启动/复用同一定位栈并打开RViz，无需另开终端启动。初始化选择0/1/2/3设置已录点为当前位置；y保留手动定位；Enter按task默认point0/point1/point2。定位与RViz在任务结束后保留用于观察，可用上面的stop命令结束。
