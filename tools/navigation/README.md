> 正式任务采用导航常驻待机：初始化确认后关闭RViz，保留地图、AMCL和Nav2进程，停输入及高频计算；移动前恢复新数据和定位检查，到达后再次待机。任务期间不要重新打开监控。更新代码后须停止旧导航栈并重新start一次。详见[现场验收](../../test/docs/stationary-navigation-acceptance.md)。

# 日常打开监控：Windows / Mac

先手动启动导航栈，再打开监控，最后运行 `main.py`。以下使用本地已经配置的 SSH 别名 `unitree`；各用户应连接自己的机器人账户，并使用自己的仓库路径。

## 两个平台共用：启动导航栈

在机器人终端（SSH 或 VS Code 远程终端）运行：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130
```

保留该终端。`lab_20261130` 是当前地图；换地图后以 `assets/navigation/map.json` 中的 `map_id` 为准。如果提示已有 `guidebot-nav-guard`，先确认是当前仓库和地图的栈；不要直接停止别人正在使用的栈。

## Windows：SSH X11 打开 RViz

本地使用启用 X11 转发的 MobaXterm，或者已配置 WSLg / X Server 的 WSL 终端：

```bash
ssh -X -C unitree
```

在这条 SSH 会话中执行：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
xdpyinfo >/dev/null && echo 'X11连接正常'
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh rviz
```

保持 SSH 和本地 X Server 开启，确认 RViz 实际显示地图后，再按下方步骤运行任务。`xdpyinfo` 成功只代表 X11 连通，不代表 RViz 已渲染成功。

## Mac：浏览器打开 RViz

当前 Mac 的 XQuartz 间接 OpenGL 实测为 1.4，无法满足当前 RViz 的要求，因此采用机器人端渲染、浏览器查看；不需要 XQuartz 或 NoMachine。

在机器人另一个终端执行：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
python tools/navigation/browser_rviz.py start
```

然后在 **Mac 本地终端** 建立隧道：

```bash
ssh -N -o ExitOnForwardFailure=yes -L 6080:127.0.0.1:6080 unitree
```

成功时没有输出，保留这个终端。在 **Mac 另一个本地终端** 打开浏览器：

```bash
open "$(ssh unitree cat .local/state/guidebot/navigation/rviz-monitor/current/url)"
```

如果建立隧道提示 `Address already in use`，可能已有先前的隧道；先直接执行 `open`，如果网页实际显示 RViz 地图，就复用现有隧道，无需重复建立。`open` 命令成功本身只说明已打开浏览器。若页面连不上，在 Mac 检查端口占用，不要直接结束未知进程：

```bash
lsof -nP -iTCP:6080 -sTCP:LISTEN
```

浏览器监控已取消 VNC 密码，只监听机器人本地地址，经 SSH 隧道访问；SSH 仍需正常认证。其他人可通过自己的 SSH 账户转发同一个端口，共享这套 RViz，无需再启动导航栈。机器人端可检查或关闭自己的浏览器监控：

```bash
python tools/navigation/browser_rviz.py status
python tools/navigation/browser_rviz.py stop
```

`stop` 只关闭该浏览器监控，不停止导航栈。浏览器组件必须已在当前机器人账户安装；缺少时工具会明确报错，不自动安装。

## 看到地图后：运行正式任务

在机器人终端或 VS Code 远程终端运行：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
python main.py
# 仅运行任务二：python main.py --task 2
```

首次定位仍需人工启动导航与监控；main从第二次导航起自动管理每段启停。初始化时输入：

- `0` / `1` / `2` / `3`：将对应 point 的已录位置和朝向设为当前位置估计，不是移动到该点。
- `y`：保留已经在 RViz 用 `2D Pose Estimate` 设置的初始位置。
- 直接 Enter：全流程 / 任务一默认 point0；任务二默认 point1；任务三默认 point2。

核对 RViz 中机器人位置、朝向和激光与地图是否吻合；初始位置尚未设置时，激光缺 TF 不一定是监控故障。完成初始化后，仍需最后一次 Enter 才开始任务音频和运动。多人可以监控，但不要同时运行机器人任务控制。

---

# 导航与RViz：统一手动启动、SSH X11监控

所有用户使用同一任务生命周期；NoMachine不再联动。main.py不自动打开RViz；首次定位人工启动导航，后续移动自动按段恢复。

## 正式任务前的三个步骤

Mac先打开XQuartz，从本地终端连接：

```bash
ssh -Y -C -o XAuthLocation=/opt/X11/bin/xauth <用户>@<机器人IP>
```

Windows从已配置X Server/WSLg的WSL或启用X11转发的MobaXterm连接：

```bash
ssh -X -C <用户>@<机器人IP>
```

**第一步：人工启动定位导航栈。** 在机器人终端进入本次运行main.py的同一份仓库：

```bash
cd <仓库目录>
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130
```

保留该终端运行。当前绑定地图为lab_20261130；重录地图后使用assets/navigation/map.json指定的map_id，不要继续硬编码旧地图。已有栈时先确认它使用的地图及仓库；不要擅自停止其他人的导航。

**第二步：在另一条带X11转发的SSH会话人工打开RViz。**

```bash
cd <同一仓库目录>
conda activate GuideBot
xdpyinfo >/dev/null && echo 'X11连接正常'
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh rviz > /tmp/guidebot-rviz-${USER}.log 2>&1 &
```

看到RViz在自己电脑上正常显示后再继续。也可用python tools/navigation/open_rviz.py显式打开窗口；该工具不会自动启动缺失的导航栈。RViz使用当前用户的显示认证和独立监控容器，不发送导航目标。

**第三步：启动正式任务并发送初始位置。**

```bash
python main.py
# 或
python main.py --task 2
```

main先验证已有栈地图和AMCL、已有RViz窗口，然后询问：

- 0/1/2/3：把该point的已录位置和朝向作为当前位置估计，不是移动到该点。
- y：保留已在RViz用2D Pose Estimate设置的位置，检查新鲜定位反馈。
- Enter：全流程/任务1默认point0，任务2默认point1，任务3默认point2。

反馈确认后仍需最后一次Enter才开始任务运动/音频。--check只检查文件资源，不要求启动这些服务。多个用户可以分别监控，但机器人任务控制不能并发。

## XQuartz与VS Code

xdpyinfo通过只证明X11连通，不保证RViz的OpenGL可用。GLX失败时，在Mac本地执行defaults write org.xquartz.X11 enable_iglx -bool true，完全退出/重开XQuartz并重新SSH连接。当前终端没有DISPLAY时，可接用同用户唯一有效的SSH环回转发；多条有效转发不随机选择。请保持原SSH连接和本地X Server开启。

## 日常导航工具

```bash
python tools/navigation/record_map.py --rviz
python tools/navigation/record_points.py
python tools/navigation/record_points.py --point 2
python tools/navigation/test_route.py
python tools/navigation/test_route.py --already-at-point0
```

录点与试走也要求先手动启动当前地图的定位栈，不再自动拉起。建图是显式启动SLAM的独立操作；建图前先停止旧定位栈，按Enter开始和保存；保存新地图会归档旧地图到assets/maps/archive。录点依次point0接待位、point1沙盘前、point2企业展示墙、point3电梯；--point 0/1/2/3只覆盖指定点，点位不保存历史。地图改变后须重新录点。

试走默认首次Enter先到point0，然后逐次Enter到point1/2/3；--already-at-point0跳过point0。到达后才接受下一次Enter，q/Ctrl+C退出。地图定位应先在RViz核对，不强行把实际位置当成point0。

```bash
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh stop
```

仅在确认无人使用该共享栈时停止。日志见~/.local/state/guidebot/navigation/tools/和正式任务日志中的navigation.log。

### 比赛点位交接时延（只读日志）

```bash
python tools/navigation/report_transitions.py --logs /home/fk/.local/state/guidebot/ros2/foxy-本次日志
```

输出到达确认→Qwen首包上传，以及出发请求→硬件桥首非零/首平移指令，含阶段耗时。缺失显示null；固定导览未提问、任务三结束后无收音阶段时不制造0秒结果。需要本版main生成的monotonic日志。硬件桥发指令不等于机器人已发生物理位移，完整现场验收口径见`test/experiments/reports/flow-overlap-20261210.md`。

### 单独测试原地转向与TF超时

无需运行`main.py`。先按原方式启动导航栈，在RViz设置当前位置；可把机器人放在此前point1出现问题的位置。工具不会前往任何点位，也不播放讲稿、不采音、不连接Qwen。

```bash
python tools/navigation/test_turn.py
```

默认相对当前朝向向左转150°，沿用正式版的`align()`、转向guard、0.8rad/s速度桥和0.5秒新鲜度保护。会先询问Enter授权；q取消，运行中Ctrl+C停止。授权后会安全退出已有motion上肢控制器，再确认站稳并开始原地转向。

```bash
# 向右转150°
python tools/navigation/test_turn.py --angle -150

# 旧版共用执行器的对照；仍使用同样的保护规则
python tools/navigation/test_turn.py --angle 150 --health-mode shared

# 只检查参数，完全不连接ROS、设备或云端
python tools/navigation/test_turn.py --check
```

角度绝对值支持10～170°，正数向左、负数向右；`--timeout 30`控制转向本身的超时，准备/站稳等待另计。默认`--health-mode independent`是正式修复版，`shared`仅供定位问题；对照时尽量保持相同位置与起始朝向。保持RViz监控即可，测试结束保留导航栈。

终端会打印本轮日志目录，默认在`~/.local/state/guidebot/navigation/tools/turn-*`：

- `turn-trace.jsonl`：执行器TF缓存的两段及合成时间戳、独立观察节点实际收到的TF/odom/scan/AMCL时间与数量、TF发布节点、采样间隔和系统负载。
- `bridge.jsonl`：实际请求的速度、归零和故障原因。
- `navigation.log`：正式转向执行器及健康检查日志。
- `experiment.json`、`result.json`：本轮参数和完成/停止原因。

默认约10Hz记日志，健康状态变化时额外记录。AMCL的map→odom可能有约0.3秒未来时间戳，这是原配置的transform_tolerance；分段负年龄是诊断值，不用来放宽合成TF的0.5秒门槛。机器人原地转向时可能有脚步调整；本工具不发送导航目标或非零平移速度请求。
