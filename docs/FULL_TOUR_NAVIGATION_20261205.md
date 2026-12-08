# 豆包三点导航集成（2026-12-05）

机器人项目：`/home/lxy/GuideBot_full_flow_doubao_20261205`。
基线：feature/doubao-half-duplex 提交962aad717ae2aef88b21d60637c5f0ba573a3f06。
导航沿用原集成项目的070401运行链，只使用新增tour_integrated入口。

## 操作

从电脑终端运行：

```bash
ssh -t lxy@100.101.36.77 bash /home/lxy/GuideBot_full_flow_doubao_20261205/start_full_tour.sh
```

入口先检查音频、动作、环境、豆包建连及DeepSeek认证，不启动设备。
通过后，现有导航容器不存在时启动只读传感器桥与Nav2预览栈；已有容器必须挂载匹配。
仍需按原导航手册确认当前定位正确，不把路线点坐标直接当作当前位置。
主程序准备完成后，Enter明确授权真实底盘、上肢、麦克风和扬声器。
到点后说“小创小创”或空回车打断，看到“正在听”后提问。
回答结束按最新版句首恢复方式继续当前点，全部讲完才前往下一点。
输入stop并回车或Ctrl+C停止；最后一点讲完自动结束。
该入口启动的导航栈随其退出清理，复用的既有导航栈保留。

路线：enter_test_05.json。映射：p1→point_0开场，p2→point_1沙盘前，p3→point_2企业墙前。
人群方向来自现有激光动态簇估计，未检出时使用采点记录的audience_yaw。
到达、转向和位置复核完成前不播放；行走和结束阶段屏蔽语音/终端问题。
自动导览禁止手动跳点和人工arrived，避免绕过导航结果。
导航失败、语音失败或软件停止会结束当前任务；行走时pause按故障停车处理，不能原地resume。

## 已完成验证

- lxy Python3.8.20，固定依赖及两项Sherpa包，官方中文KWS模型已安装。
- 32动作资产、LocalVQE、AGC2、时间戳模型、SDK、ROS消息和原生二进制预检通过。
- 新ROS安装：~/.local/share/guidebot/ros2/foxy-core-v2/install。
- 新原生二进制：~/.local/share/guidebot/deps-doubao-20261205/motion/build-guidebot-layout。
- 69项导览单元测试通过。
- check_navigation_flow.py：实际11段PCM/动作，模拟导航/播放/问答，3点顺序、旧事件隔离、
  各段打断后续讲、末点等待导航清理均通过。
  证据：/home/lxy/guidebot_integrated_doubao_flow_20261205.json。
- 真实localhost ROS与原生离线模拟执行器验收通过：
  /home/lxy/.local/state/guidebot/ros2/foxy-tgnsiw4g/acceptance.json。
- 豆包组合凭证session.create成功；DeepSeek模型列表HTTP200。没有上传麦克风或请求生成回答。
- 凭据在lxy本账户conversation.env，权限600；未复制或回显其他账户密钥。

音频bundle：3985f917fcfb18f5f172f8294d12d6bf483facadabbd97ce9fecc82d621f896f，
3点11段、100动作。源WAV在assets/audio/tour，经manifest的SHA256逐文件校验。

未执行正式硬件会话；真实定位、行走、转向、音频/动作同步和唤醒效果仍待现场验收。
SDK无设备播放结束回执，沿用预计排空；回静息沿用动作服务，不新增关节物理回执。
语音插话采用本地唤醒词，不是任意人声立即打断；终端回车保留确定入口。

兼容修复：源音频原路径属于kwx私有目录时捕获PermissionError并使用仓库音频清单回退。
实现修改位于tour/controller、session、doubao、integrated_navigation、app/services、launcher。
原主分支候选保留，不能与此豆包版的音频或ROS消息混用。

## 行走不动修正（待现场复测）

集成会话的上肢服务在启动时保持released，到点停稳后才acquire；讲完释放后才放行下一点。
71项导览、5项运动生命周期测试及三点11段模拟交接通过。
转向有输出但8秒里程计无进展时停车报错，并持续更新转向进度状态。
此次没有重新启动真实导航；需用户确认定位后运行同一入口复测。
