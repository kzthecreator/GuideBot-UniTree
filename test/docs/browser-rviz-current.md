> 正式任务定位确认后会自动退出整套监控。任务中的导航恢复不打开RViz；人工复查请先停止main，见[验收说明](stationary-navigation-acceptance.md)。

> 当前版本取消VNC密码，仍仅监听127.0.0.1，通过SSH认证和隧道访问。旧版已运行监控需stop/start一次；导航栈不需重启。

> 日常可用一键本地启动器：tools/navigation/clients/README.md。Mac双击.command；Windows双击.cmd（.ps1放同目录），默认unitree。以下分步命令仍可用于排查。

# 当前导航栈：Mac浏览器RViz

用于Mac的XQuartz间接OpenGL仅1.4、不能满足当前RViz/OGRE最低1.5的情况。机器人本地软件渲染，Mac仅浏览器传图；不使用NoMachine，不新建导航栈，不接入旧browser_rviz.py的导航/传感器流程。

## 当前使用

首次使用浏览器监控的机器人账户（包括 Windows 启动器）需要准备本账户的组件。用 SSH 登录实际运行监控的账户，在含有 `tools/navigation/prepare_monitor.py` 的仓库内执行：

```bash
conda activate GuideBot
python test/tools/navigation/browser_rviz.py setup
```

该命令将 Ubuntu 软件包解压到本账户的 `~/.local/share/guidebot/deps/browser-rviz`。看到 `Private desktop dependencies ready` 后即可重试启动器。启动器要求运行中的导航栈与所选仓库一致。

机器人终端一仍按既定流程手动启动当前地图：

```bash
bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start lab_20261130
```

机器人另一终端（普通SSH或VS Code远程终端均可，无需-Y或DISPLAY）：

```bash
conda activate GuideBot
python tools/navigation/browser_rviz.py start
```

Mac本地新终端建立SSH隧道（unitree为用户已有SSH别名）：

```bash
ssh -fNT -o ExitOnForwardFailure=yes -L 6080:127.0.0.1:6080 unitree
open "$(ssh unitree cat .local/state/guidebot/navigation/rviz-monitor/current/url)"
```

若6080已被之前的正确隧道占用，不重复建立；可直接执行open。本地用其他端口时也要对应修改打开URL的端口。当前URL不含VNC密码。

浏览器显示地图后，在机器人终端运行python main.py。main会确认这个已经人工启动的浏览器监控，不要求XQuartz或DISPLAY，再按原样询问0/1/2/3、y、Enter默认point；没有自动导航或语音动作。可在浏览器RViz里手动2D Pose Estimate，再在main选择y。

## 管理与范围

```bash
python tools/navigation/browser_rviz.py status
python tools/navigation/browser_rviz.py stop
```

停止只关闭本工具的私有Xvfb、窗口管理器、VNC、websockify和viewer容器，不停止共享导航栈或NoMachine。启动前要求地图定位栈已存在，失败不会擅自启动。Windows原SSH X11入口保留。

依赖复用本账户已安装~/.local/share/guidebot/deps/browser-rviz/root中的Xvfb/Fluxbox/x11vnc/noVNC/websockify及已有guidebot-nav2:humble镜像；不改系统桌面、SSH服务或requirements。缺组件时明确报错，不自动下载安装。服务只监听127.0.0.1，VNC免密码、私有Xauthority和状态目录均在~/.local/state/guidebot/navigation/rviz-monitor，目录700、秘密文件600，不进Git。

新工具使用与正式导航相同的ROS_DOMAIN_ID42和Cyclone配置，直接显示当前地图、路径、扫描与TF，不创建旧版独立ROS域或额外传感器桥。程序启动不发送键鼠/位姿/导航指令，用户通过RViz交互时仍可设置初始位置等。

已实测：机器人本地OpenGL4.5；RViz地图实际渲染；noVNC RFB认证通过，接收1600×1000完整帧，错误密码被拒绝，探针键鼠事件数0。尚未做Mac浏览器的人机交互或导航移动验收。未设初始位置前，扫描缺TF/Global Status错误是另外的定位初始化状态，不能把浏览器显示成功当作物理定位正确。
