# 本地一键打开监控

默认SSH别名unitree，机器人仓库~/GuideBot-UniTree。无需填写IP，不需要XQuartz、X Server或NoMachine。脚本要下载到本地电脑运行，不是在机器人SSH终端运行。

## Mac

在Mac本地终端下载一次：

```bash
scp unitree:~/GuideBot-UniTree/tools/navigation/clients/Open-GuideBot-Monitor.command ~/Desktop/
chmod +x ~/Desktop/Open-GuideBot-Monitor.command
```

以后双击桌面Open-GuideBot-Monitor.command。SSH如需密码就在弹出的终端输入。脚本自动准备机器人导航/浏览器监控、建立SSH隧道并打开网页。Mac隧道在独立SSH ControlMaster中保留，关闭启动脚本终端不影响监控。

需要换仓库时从Mac终端运行：

```bash
~/Desktop/Open-GuideBot-Monitor.command --repo GuideBot-live-A-7933f83
```

停止本脚本创建的Mac SSH连接（不停止机器人导航/监控）：

```bash
ssh -S "$(cat "$HOME/.guidebot-monitor/unitree/control-path")" -O exit unitree
```

## Windows

只看 `fk` 已打开的界面时，将同目录的 `Watch-GuideBot-Monitor.cmd` 保存到 Windows 桌面，一次下载后即可双击使用。它用 `kwx@100.101.36.77` 将机器人上的 6080 转发至本地 16080，检测到 noVNC 页面后以旁观模式打开浏览器。保留 SSH 窗口，在浏览器输入当前 VNC 会话密码。看完关闭 SSH 窗口。

双击后如果看到 `Could not resolve hostname unitree`，请在 Windows 本地 PowerShell 运行 `ssh.exe -G unitree | Select-String '^(hostname|user) '` 检查 Windows OpenSSH 实际使用的地址和账户。若输出仍是 `hostname unitree`，检查 Windows 用户目录下的 `.ssh\config`，以及 VS Code 是否使用了单独的 SSH 配置文件。也可以从桌面运行 `.\Open-GuideBot-Monitor.cmd -SshHost 用户名@机器人地址 -Repository 仓库目录名`，显式传入 SSH 地址和已包含 `tools/navigation/prepare_monitor.py` 的仓库。

在本地PowerShell下载两个文件到桌面：

```powershell
$desktopPath = [Environment]::GetFolderPath('Desktop')
scp unitree:~/GuideBot-UniTree/tools/navigation/clients/Open-GuideBot-Monitor.ps1 $desktopPath
scp unitree:~/GuideBot-UniTree/tools/navigation/clients/Open-GuideBot-Monitor.cmd $desktopPath
```

以后双击Open-GuideBot-Monitor.cmd；它调用同目录.ps1，脚本执行策略只对本次进程生效，不修改全局设置。也可在PowerShell运行.ps1。需要密码时先完成监控准备的SSH认证，再在新打开的SSH隧道窗口输入密码；该隧道窗口保持打开/最小化。已有SSH密钥时通常无需输入密码。重复打开时验证自己的隧道PID和启动时间并复用，不误用任意占用端口。

更换仓库：

```powershell
.\Open-GuideBot-Monitor.ps1 -Repository GuideBot-live-A-7933f83
```

## 看到地图后

在VS Code机器人终端：

```bash
cd <同一仓库目录>
conda activate GuideBot
python main.py
```

仍由main询问初始point，再由最后Enter授权任务运动和音频。启动脚本从不运行main、设置初始位置、发送导航目标或启动速度桥。

远端准备工具为tools/navigation/prepare_monitor.py；显式启动/复用导航栈和当前用户的浏览器监控。地图不符或导航容器挂载另一份checkout时拒绝替换，提示人工确认，不打断别人的栈。现有正确栈和监控会复用。默认HTTP端口fk6080、kwx6081、lxy6082，优先复用已有监控的实际端口；本地端口冲突时另选，不误连其他服务。

本地URL包含会话VNC密码，脚本只在内存传给浏览器，不打印密码、不写入隧道状态。SSH别名和仓库可用参数覆盖；未配置SSH别名或机器人账户GuideBot环境时明确失败。

机器人账户仍须已经安装浏览器依赖。若首次报缺少组件，可在该账户GuideBot环境显式执行一次`python test/tools/navigation/browser_rviz.py setup`（这里只用旧工具的依赖准备动作，不能用旧start启动另一套导航）。准备完重试本地启动器。脚本不自动安装系统软件或修改SSH服务。

Mac的SSH socket放在当前用户专属的短路径 `/tmp/gbm-<UID>/`，避免用户名、HOME路径和OpenSSH临时后缀导致路径过长。已经手动占用的本地6080不会被停止，脚本会选择其他空闲端口；再次运行脚本会复用自己创建的隧道。

Mac脚本已用Linux Bash+模拟ssh/nc/open覆盖复用、失败与shell引用；机器人bootstrap已真实复用现有监控并验证私有连接信息。Windows脚本尚未在Windows/PowerShell实机执行。
