# point1转向时TF超时：foxy-sttewag6

## 已确认

运行目录`/home/fk/.local/state/guidebot/ros2/foxy-sttewag6`，导航run为`25a4682c0813461fb5023c1205616458`。

- 恢复导航耗时3.646秒；此后至故障没有再次standby/pause的事件。宿主relay保持连接，mapping_inputs仍持续输出扫描和里程计。
- 转向开始monotonic 24697.214，速度桥输出角速度0.8；约2.49秒后，worker报告`navigation telemetry became unhealthy: tf_ns_missing`。
- 首次拒绝TF年龄0.500050秒；保存故障时年龄0.510744秒，超过既有0.5秒门槛。此时odom年龄0.138365秒、scan年龄0.291001秒、AMCL pose年龄0.290993秒，协方差有效。
- worker于24699.704记录finishing，桥于24699.713归零，约9毫秒响应。停车保护本身按现有规则工作。
- TF/扫描/里程计0.5秒门槛及健康采集代码在本轮性能整合前即存在，没有新收紧门槛。基线Git提交d7407d3已有相同规则。

## 尚不能证明

日志只保存该消费者缓存中`map→base_link`合成TF的时间戳，没有当时`map→odom`和`odom→base_link`各自的最新时间戳与接收轨迹。因此不能从0.511秒直接断言雷达断流、AMCL停止、某条TF发布线程停止，或认定最近某一项常驻/并行改动是唯一根因。

旧日志显示AMCL仍在请求/处理更新，扫描/里程计总体也持续输入，证据不支持“行走时误切待机关闭所有感知”。但5秒汇总不能排除瞬间上游延迟。共享执行器消费积压是已验证的代码风险，尚不是本次现场的唯一确定归因。

## 本轮修复

此前NavigationHealth的TF、odom、scan、AMCL订阅与导航执行器共用节点/执行器，依赖业务循环逐次spin。转向、文件/规划/几何等处理较慢时，健康消息也不能及时消费。

`navigation_health_turn09.py`现在为健康订阅创建独立节点和SingleThreadedExecutor，独立线程消费，使用同一ROS上下文、命名空间及源时间戳。未把收到消息的时刻当作源数据生成时间。共享健康状态加RLock；executor异常或退出会清掉历史健康证据，立即不健康。worker清理时关闭该executor并join后销毁节点，避免跨段残留。

并发采样后，调用侧先获取snapshot，再取time.monotonic做年龄判断，避免把新线程刚更新的采样与稍早的now比较而误判为“未来时间”。原TF/scan/odom门槛、桥联锁与首次异常停车/退出语义不改。

错误日志新增`tf_edges`（两段TF源时间戳与年龄）、`monitor_error`及`monitor_thread_alive`。AMCL的map→odom通常会按transform_tolerance后移时间戳，因此该分段诊断年龄可以为负；它仅作诊断，不用来放宽合成TF门槛。

## 可复现实验

`test/diagnostics/navigation/resource_study/verify_health_executor.py`在隔离ROS93真实Humble运行，合成TF/odom/scan/AMCL消息，没有速度发布器、SDK、现场传感器或机器人运动。

1. 传感器持续发布，导航控制节点故意0.65秒不spin。
2. 旧实现：合成TF过期被剔除，TF日志年龄约0.664秒，其他健康消息也过期。
3. 新实现：相同控制停顿后，TF年龄约0.030秒，仍健康。
4. 真正停止传感器0.65秒：新实现仍判odom/TF过期，拒绝继续。
5. 恢复数据后停止健康executor：新实现立即判localization_unconfirmed，不复用此前健康数据。

这是对“控制调度影响健康消费”的A/B测试，不是本次现场负载的精确重放，也不能证明实机下一次必不超时。真实上游若延迟，保护仍将停车。

证据`~/.local/state/guidebot/diagnostics/health-executor-20261210/{baseline,fixed}.json`及日志。现场原始worker/bridge和选定run历史已备份在该目录`source-sttewag6`。817项单测通过`/tmp/health-executor-all-unit.log`，main --check与diff检查通过，实验容器已清理。

## 下次确认

按原流程重新启动导航栈、main.py并手动Enter授权，重测point1转向。无需改阈值或TF tolerance。若再触发，查看`session/leg-1/navigation.log`中的新health_detail：可区分哪段TF旧、整个源数据都旧、或监测线程故障。实机转向尚未由本轮自动执行。
