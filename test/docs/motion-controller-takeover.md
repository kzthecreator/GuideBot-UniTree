# main启动时接管已有motion控制器

2026-12-10用户明确要求：其他成员正在用motion时，本次正式任务应覆盖旧控制器，不因占用直接退出。

`MotionRuntime.start()`默认先交接旧实例，再启动本次native服务：

1. 从同一共享锁的设备号/inode查找实际持锁PID，识别现有motion程序及其`--socket-name`，不只检查默认端口。
2. motion_library_server优先经它自己的抽象Unix socket发送退出。该协议会中止动作、完成原有归位/权重释放和退出；跨本地用户也可由旧进程自行退出，不需要给新用户发信号的权限。
3. 控制端口不可用时，仅对已识别、身份未变化的旧motion程序发送SIGTERM，沿用原生程序的退出处理。最多等35秒。无权限、程序不响应、未知持锁进程或持锁者被其他实例替换时，明确失败；不删除共享锁，不SIGKILL，不同时启动两个上肢发布器。
4. 共享锁真正释放后，启动本次native服务，仍从released启动、等待原有站稳门禁后acquire。

motion socket请求新增可选expected_pid校验，使用Linux SO_PEERCRED在发送命令前核对服务端PID。MotionRuntime对本次子进程的请求始终绑定该PID，直到清理完成才清空，避免旧会话的迟到清理误退出替换后的控制器。原生ControllerLock仍保留，作为并发启动的最终互斥。

覆盖范围为使用共享motion锁/控制协议的本机motion程序，不是任意绕开锁的第三方rt/arm_sdk发布器。没有控制端口的其他用户动作工具，且当前账号无信号权限时，需要该用户停止工具；本次没有安装额外sudo权限。

验证：独立Python模拟控制器实际持有临时flock和抽象Unix socket，验证自定义端口发现、服务端PID不匹配不发命令、退出回执后继续等待延迟释放的锁。测试不触碰机器人全局锁或真实SDK。全量814单测通过/tmp/motion-takeover-final-unit.log；之后补持锁者自然退出竞态处理，24项相关回归通过/tmp/motion-takeover-focused.log。main --check通过。没有实际终止成员的控制器或移动上肢。无需重编译C++；下一次main启动时生效。
