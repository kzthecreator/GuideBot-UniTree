# 当前导航配置

由 `tools/navigation` 的现场工具生成；此目录不保存点位历史。

- `map.json`：当前地图ID、YAML路径及YAML+图片SHA256。
- `points.json`：绑定当前地图的point0（接待位）、point1（沙盘前）、point2（企业展示墙）、point3（电梯）；每点包含map坐标x/y和朝向yaw（弧度）。

地图位于 `assets/maps/current`，历史地图位于 `assets/maps/archive`。地图改变后必须重新录点。
正式比赛任务自动优先读取本目录；没有生成文件时兼容原导航配置。

命令见 [导航工具说明](../../tools/navigation/README.md)。
