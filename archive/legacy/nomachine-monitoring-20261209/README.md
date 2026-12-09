# 已退役：NoMachine自动恢复与按用户显示分流

用户决定统一回到手动启动导航栈、SSH X11打开RViz，再启动main.py。此目录保存原NoMachine诊断/恢复/安装脚本、用户平台配置、专属测试及旧初始化代码快照；仅作为历史资料，不是现役入口。

当前main.py只检查已有导航栈与RViz，保留0/1/2/3、y、Enter的初始位置设置。工具tools/navigation/open_rviz.py也要求导航栈已手动启动，不会自行启动定位栈。

本轮没有卸载机器上的NoMachine包、停止其服务、修改GDM或重启用户会话。之前安装到/usr/local/libexec/guidebot的恢复程序及/etc/sudoers.d/guidebot-nomachine可能仍存在，但现役代码不再引用或执行它们。若管理员要清除残留授权，可在确认无需旧恢复功能后移除这两个文件；不应为切换监控方案贸然停止正在使用的图形服务。
