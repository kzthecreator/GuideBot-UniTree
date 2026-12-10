> 当前正式任务会在定位确认后关闭RViz和导航。main运行期间，配套程序会拒绝重新拉起监控；需要人工复查时先停止main。每段移动由main自动恢复导航，到点后再停。详见[验收说明](../../../test/docs/stationary-navigation-acceptance.md)。

# 日常使用：打开导航监控

大家已下载配套程序，下面无需重新下载。默认 SSH 别名为 `unitree`；本地程序在自己的电脑运行，导航命令在机器人 SSH / VS Code 远程终端运行。不需要 XQuartz、X Server 或 NoMachine。

## 1. 自己启动导航栈并监控

### 机器人侧：启动导航栈

进入自己要运行任务的仓库，执行：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130
```

保留该终端。`lab_20261130` 是当前地图，换地图后使用实际地图名。如果提示已有 `guidebot-nav-guard`，先确认是谁启动的、使用哪份仓库，不要直接停止别人的栈；仅想观看时使用下面第 2 种方法。

### 自己电脑：打开配套程序

- **Mac**：双击 `Open-GuideBot-Monitor.command`。
- **Windows**：双击 `Open-GuideBot-Monitor.cmd`，配套 `.ps1` 必须放在同一目录；或者在 PowerShell 中进入程序目录，运行 `./Open-GuideBot-Monitor.ps1`。

程序会复用刚才的导航栈、启动或复用本账户的浏览器 RViz、建立 SSH 隧道并打开网页。提示 SSH 密码时，输入自己登录机器人账户的密码；浏览器无需 VNC 密码。Windows 弹出的 SSH 隧道窗口要保持打开，可最小化。Mac 隧道在后台保持。

如果机器人仓库不在默认的 `~/GuideBot-UniTree`，在本地终端指定实际路径：

Mac：

```bash
~/Desktop/Open-GuideBot-Monitor.command --repo /home/你的用户名/实际仓库目录
```

Windows（PowerShell，进入配套程序目录后）：

```powershell
.\Open-GuideBot-Monitor.ps1 -Repository /home/你的用户名/实际仓库目录
```

Mac 新版程序发现已有导航栈时，会直接观看该栈，允许它来自别人的仓库，并使用它实际加载的地图；有共享浏览器监控就复用，没有则只创建监控。Windows 程序仍要求栈与指定仓库一致，不会停止或替换别人的导航。

只看 `fk` 已打开的界面时，将同目录的 `Watch-GuideBot-Monitor.cmd` 保存到 Windows 桌面，一次下载后即可双击使用。它用 `kwx@100.101.36.77` 将机器人上的 6080 转发至本地 16080，检测到 noVNC 页面后以旁观模式打开浏览器。保留 SSH 窗口，在浏览器输入当前 VNC 会话密码。看完关闭 SSH 窗口。

双击后如果看到 `Could not resolve hostname unitree`，请在 Windows 本地 PowerShell 运行 `ssh.exe -G unitree | Select-String '^(hostname|user) '` 检查 Windows OpenSSH 实际使用的地址和账户。若输出仍是 `hostname unitree`，检查 Windows 用户目录下的 `.ssh\config`，以及 VS Code 是否使用了单独的 SSH 配置文件。也可以从桌面运行 `.\Open-GuideBot-Monitor.cmd -SshHost 用户名@机器人地址 -Repository 仓库目录名`，显式传入 SSH 地址和已包含 `tools/navigation/prepare_monitor.py` 的仓库。

### 看到地图后：按需运行任务

在机器人另一个终端或 VS Code 远程终端：

```bash
cd ~/GuideBot-UniTree
conda activate GuideBot
python main.py
# 只运行任务二：python main.py --task 2
```

按提示选择初始 point，核对位置、朝向和激光与地图吻合，再按最后一次 Enter 开始任务。只监控时不用运行 `main.py`。监控程序本身不设置初始位置、不启动比赛任务或底盘运动。

## 2. 别人已启动：在自己电脑观看同一套 RViz

**不需要再启动导航栈。Mac 更新后的 `.command` 可直接双击**，自动观看已有栈，且不会接管或重启它。Mac 本地旧副本需重新下载一次：

```bash
scp unitree:~/GuideBot-UniTree/tools/navigation/clients/Open-GuideBot-Monitor.command ~/Desktop/
chmod +x ~/Desktop/Open-GuideBot-Monitor.command
```

**Windows 或使用手动连接的 Mac**：按下面步骤通过自己的 SSH 隧道连接对方已有监控，不运行自己的准备程序。

先向启动者确认浏览器监控的**机器人侧端口**。例如 fk 当前通常为 `6080`；kwx / lxy 的启动器默认分别为 `6081` / `6082`，以实际运行状态为准。启动者可在自己的机器人账户运行：

```bash
conda activate GuideBot
python tools/navigation/browser_rviz.py status
```

以下假设对方机器人侧端口为 **6080**。如果不同，只修改命令中**右侧**的端口；左侧 `6080` 是自己电脑使用的端口。

### Mac / Windows：本地建立隧道

在自己电脑的终端 / PowerShell 执行：

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:6080:127.0.0.1:6080 unitree
```

成功时没有输出，保留该终端。SSH 使用自己的机器人账户认证，不需要对方的登录密码。

然后在自己电脑浏览器打开：

```text
http://127.0.0.1:6080/vnc.html?autoconnect=1&resize=scale
```

现在浏览器监控免 VNC 密码。如果仍提示 VNC 密码，说明连接的监控还是旧进程，请启动者确认已加载免密码版本。

### 本地 6080 已被占用怎么办

若已有正确隧道，直接打开上面的网页即可。如果网页不是目标 RViz，或不确定占用者，不要直接结束未知进程，改用本地 `6088`：

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:6088:127.0.0.1:6080 unitree
```

此时浏览器打开：

```text
http://127.0.0.1:6088/vnc.html?autoconnect=1&resize=scale
```

这只改变自己电脑的端口，不影响别人。对方机器人侧端口若为 `6081`，上面隧道应写成 `127.0.0.1:6088:127.0.0.1:6081`。

## 启动时检查与清理

新版配套启动器的远端准备程序会检查已选监控，确认保留对象后，只保留一套 GuideBot RViz，关闭其他旧桌面/重复浏览器 RViz。被关闭的浏览器监控会由所属后台进程清理其 X/VNC/网页服务；不停止导航栈，也不结束无关进程。原来连接被清理端口的人，应重新连接保留的共享端口。不能确认保留对象时会报错，不执行清理。旧版本程序或手动启动额外 RViz 仍可能创建重复实例，请使用新版入口。

## 多人共用的约定

- 导航栈共用一套，SSH 隧道各自建立；浏览器服务仍只监听机器人本地地址。
- 共享 RViz 不是只读：所有观看者都能操作同一桌面。由一人负责 `2D Pose Estimate` 和导航目标，其他人不要同时操作。
- 不要同时运行多个机器人任务控制，也不要为监控而停止别人的导航栈。
- 观看者关闭自己的 SSH 隧道只会断开自己的连接；启动者停止浏览器监控会断开所有观看者，但不停止导航栈。
- 浏览器能显示地图不代表定位正常；任务前仍需检查激光是否持续更新、机器人位置和朝向是否正确。

## 关闭自己启动的监控

机器人侧，在启动监控的账户执行：

```bash
python tools/navigation/browser_rviz.py stop
```

这会关闭该账户的浏览器监控，不停止导航栈。只有确认无人使用导航栈时，才执行：

```bash
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh stop
```

手动建立的本地 SSH 隧道按 Ctrl+C 关闭。Mac 配套程序建立的后台连接可这样关闭：

```bash
ssh -S "$(cat "$HOME/.guidebot-monitor/unitree/control-path")" -O exit unitree
```
