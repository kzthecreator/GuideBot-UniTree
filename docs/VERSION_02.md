# 集成02修订版：回位、P1讲解与唤醒

## 2026-12-06 当前回位更新

使用`deps-doubao-02-settle/motion/build-guidebot-layout`独立二进制。
回位途中腿速达到.18时，先冻结回位轨迹并保持上一手臂目标；低于.18持续.2秒后续行。
一次暂停最多3秒、累计最多5秒。腿速>=.25、机身角速度>=.15及原有状态/跟随/急停保护
仍退出。暂停时间不会计入轨迹进度，恢复时不会追赶丢失时间跳到后续姿态。
released确认及下一站导航放行不变，不能在上肢仍持有时继续走。
备份：/home/lxy/guidebot_backups/02_before_return_settle_20261206_102241.tar.gz。
保护测试覆盖实录.183415短时输入的暂停/稳定恢复、持续异常超时、明显运动、旋转、
无效状态和重复暂停累计预算。实机效果仍待用户复测。下方是此前修订记录。

---

本次更新前备份：`/home/lxy/guidebot_backups/02_before_p1_adjust_20261205_233148.tar.gz`。
01版未覆盖。使用新导航脚本`tour_integrated_02.py`/`arrival_latency_02.py`和
独立二进制`~/.local/share/guidebot/deps-doubao-02-fixed/motion/build-guidebot-layout/motion_library_server`。

已确认`foxy-wf3fy6ln`回位1.293秒后因腿关节速度0.130276超过旧上限0.12而退出；
状态、腰部误差、控制周期正常。02将回位腿速上限设为0.18，与站立接管一致，
同时新增机身角速度<0.15要求。急停、状态有效性、循环超时、关节跟随检查保留。
清理时先让已关闭socket的子进程自行完成降权，最多等3秒后再考虑终止。
不能据此声称CycloneDDS清理断言的独立根因已经修复。

KWS增益1.2->1.5、阈值.02->.01；P2/P3仍score3/paths8，P1缓存开场用score5/paths16。
问答回复回到常规检测器。仍使用AEC后输入，不启用原始收音唤醒。
本次P1录音旧参数检出0次，新开场参数检出2次；已确认无人唤醒的旧P2片段仍0次。
其余片段没有独立人工标注，不能宣称实际零误唤醒。模型增益只用于KWS，不改扬声器。
证据：机器人docs/p1_wake_audit.json、p1_wake_gain_audit.json、p1_wake_opening_audit.json。

P1转身后4次重定位只找到2~4厘米的微小改善，都未应用，最终等待约20秒。
02允许转向完成、原0.85米到点范围、3帧新鲜静止扫描、足印安全、>=120点、
score<=1.5/inliers>=.85/unknown<=.15时先静止讲解，记录arrival_position_verified=false
和localization_deferred=true。这沿用已有行走几何监控边界，不能用于位姿重置或批准行走。
下一段出发前仍执行原严格verify_departure_geometry；失败就停等，不能直接移动。
超出到点范围、足印不安全、缺帧或转向未完成仍走严格恢复路径。

验证：78项导览、15项相关语音/上肢测试通过；release_guard原生测试覆盖实录0.130276、
越界、旋转和NaN拒绝；Humble镜像只做语法/策略导入，无ROS节点或硬件操作。
实际3点11段缓存音频/动作模拟流程通过。软件验证不是实机验收。

运行：`bash /home/lxy/GuideBot_full_flow_doubao_02/start_full_tour.sh`，人工Enter出发。

---

以下为修订前诊断版历史，不代表当前状态。

# 集成02版：上肢释放退出诊断（历史）

本目录由01复制，01未覆盖。01完整备份：
/home/lxy/guidebot_backups/01_before_02_20261205_232050.tar.gz

唤醒参数和01的到点优化保持不变；使用独立原生二进制：
~/.local/share/guidebot/deps-doubao-02/motion/build-guidebot-layout/motion_library_server

新增原生[RETURN-FAIL]/[CONTROL-FAIL]日志，记录低状态过期、遥控停止、
控制循环延迟、腿部速度、腰部误差和手臂跟随误差；没有放宽保护阈值。
Python已经记录释放请求后等待状态回执时的连接错误和调用位置。

已确认foxy-y5nhz6h2没有唤醒打断也会在P1释放时失败，故不能归因于打断。
尚未确定是哪一项底层保护导致退出，02不能宣称已修复，需人工启动现场复测。
离线原生服务通过3轮接管/释放协议测试，不代表真实return_home动作验证通过。

运行：bash /home/lxy/GuideBot_full_flow_doubao_02/start_full_tour.sh
Enter启动，stop回车停止。部署过程没有发出真实运动、收音或播放请求。
