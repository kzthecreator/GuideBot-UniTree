# main 全流程转换诊断：foxy-kzztee2h

2026-12-09；未启动设备、导航、播放、云端API或运动。

## 结论

等待是多个阶段相加，并非单纯0.5秒AMCL稳定窗口。冷启动导航约20～22秒；point1出发还有35.5秒几何恢复等待。task3未建立第三段导航，先在释放上肢时遇到本地Unix socket拒绝连接。旧日志没有具体原生安全检查原因，不足以认定是CPU负载或雷达导致。

## 日志时间线

源目录 `/home/fk/.local/state/guidebot/ros2/foxy-kzztee2h/session`。

- task-events：欢迎播报结束52.565秒，开始恢复导航56.864秒，恢复完成78.993秒，point1保存位姿并停栈完成114.793秒，咨询阶段模型借用117.031秒。冷启动恢复22.129秒。
- 第二段：guide播放结束302.086秒（该语音阶段局部时钟），停采音302.242秒，恢复采音403.614秒，point2播报404.074秒；播报间隔101.988秒。
- task-events：第二段恢复494.394→514.666秒，共20.272秒；站定589.400秒。
- 导航历史：第二段checking_departure 47816.563→ready_for_enable 47852.030，35.467秒。重定位五次均invalid_recovery_inputs，最后由stationary_multiscan_confirmed通过，未应用重定位修正。
- bridge第二段：第一条非零输出47852.172，最后一条非零输出47865.672；arrived 47867.367；桥退出47870.425。此后仍有位姿快照、watcher、停容器和上肢接管工作。
- 第二段arrived墙钟1796825623.070，恢复采音1796825636.625，差13.555秒；point2正式narrating1796825637.085，差14.015秒。
- 第一段arrived墙钟1796825148.809，咨询ready1796825162.440，差13.631秒。
- task3：started875.845；recording.started875.871；finished881.149；failed883.398。播报后2.249秒失败，原因ConnectionRefusedError，不是等待几分钟导航超时。session中不存在leg-3日志。

不同源使用task全局elapsed、guide局部elapsed、monotonic与墙钟；只在同一时间基准直接相减。bridge非零输出不等于传感器确认的实际位移开始。

## 确认的代码错误与修复

每段导航现在只有一个目标。tour05用route所有目标初始化corridor path，所以出发前只有一个路径点。drift_recovery0704.RecoverySearch.search要求len(path)>=2，导致大范围恢复请求必定无效。已改为：没有有效走廊时使用既有小范围stationary matcher；有至少两个路径点时仍保留wide matcher。仍需原有验证，不强行放行，也不伪造直线路径当作可行走廊。没有保证本次实际几何不匹配在新版本下一定快速通过。

回归测试提取并执行实际relocalize请求构造器，旧代码在单点测试失败，修改后两个测试通过。保留实际多点走廊行为。

## task3证据与边界

motion-native.log最后为RELEASE、Returning to startup pose in 2 s、Released arm_sdk，缺少正常释放完成行。释放返回动作存在50ms调度超时、300ms低层状态新鲜度、腿速度、腰部误差、手臂跟踪误差等安全退出路径。旧程序这些路径静默return false，因此不能事后区分哪条触发。Released arm_sdk既可出现在正常结束，也可出现在安全失败清理，不能当作成功。

已加CONTROL-EXIT日志，包含返回动作/主循环阶段、调度延迟、状态年龄/ready、腿速度、腰误差或手臂关节误差。安全条件不变；原生目标已编译，未运行。Python在确认子进程退出后会报告Motion server exited及日志提示，不再只展示ConnectionRefusedError；不自动重启或重新接管硬件。

## 已补日志

navigation.phase_started/finished/failed覆盖释放与接管上肢、地图/AMCL就绪、初值稳定、鲜活位姿核实、Nav2就绪、速度桥退出、快照+watcher、停止导航栈。每项记录duration_s，便于下一次分清3秒、8秒分别在哪一步。原有操作顺序不变。

## 下一步速度方案

完整停栈方案的资源收益与冷启动延迟同时存在。若希望显著缩短每站等待，建议把低成本定位层与导航控制层分开：站定保留传感器转发/AMCL/map/TF，暂停或卸载costmap/规划/控制；出发只恢复导航控制层。需要实测这部分常驻CPU/内存与语音队列，不能直接承诺性能。该生命周期改动本轮未实施，当前仍采用用户先前要求的整栈关闭策略。

保留0.5秒稳定/几何正确/新鲜传感器/硬件所有权检查，不以缩短超时或忽略失败换速度。新测试仍需用户通过Enter授权现场全流程复测。

验证：完整790项单元测试通过（/tmp/guidebot-transition-unit-final.log）；main.py --check、Python编译、git diff --check通过。原生motion_library_server编译通过（/tmp/guidebot-motion-exit-build.log）。未做现场全流程复测。
