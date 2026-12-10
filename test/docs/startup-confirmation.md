# main最后一次初始化确认

适用于 `python main.py`、`--task 1/2/3` 和正式 `--service conversation`。

1. 保留原先授权设备的Enter，提示改为 `Press Enter to initialize`。此时初始化模型、云端、扬声器和采音；不会开放唤醒或开始业务播放。
2. 语音任务必须连续收到至少0.2秒真实M260C原始音频，并保持最新包不超过0.5秒。静音音频也有效，不需要先说“小波”。采集线程启动不再等同于采音就绪。
3. 所需资源通过检查后显示 `初始化检查通过；按最后一次 Enter 开始，Ctrl+C取消：`。按下后仅放行现有链路，立即输出ready；不再加载模型或重开设备。

全流程/任务一等待唤醒时的提示为：

```text
[session][ready] 已就绪，请说“小波”唤醒；普通对话不打断；聆听时空回车标记发言起止，stop停止会话。
```

实际日志仍带原有相对时间前缀。唤醒词按配置读取。独立任务二保留导览提示；独立任务三没有问答云端，扬声器初始化完成后等待最终确认，再开始固定录音和预规划动作，不会误提示需要唤醒。

初始化期间提前输入的Enter不作为最终确认；首次显示最终提示前清空TTY输入缓冲。最后一次Enter只启动业务，不记为发言标记。进入业务后，空Enter仍保留原有发言标记或讲稿打断含义。

等待最终确认期间持续采音并监测；音频过期不能放行，设备失败会在初始化阶段报错。云端关闭或空闲超时会撤销准备状态并恢复连接，恢复前不能确认。已有ROS心跳和退出清理保持生效，EOF/Ctrl+C/stop均不启动业务。

## kadthveb证据

`foxy-kadthveb/session/01-wait-wake/result.json` 显示microphone_packets=0、nonzero_packets=0。17.065秒打印ready，20.253秒报两秒无原始音频。旧逻辑只检查采集线程创建成功，未检查真实数据到达。此次修改防止误报就绪，并未声称修复所有USB或固件断流原因。

## 链路与配置

- `runtime/app/launcher.py`：原Enter授权初始化，再轮询startup_status并接受最后一次Enter；不在按下后重新初始化。
- `runtime/app/workers/voice.py`、`runtime/app/startup_gate.py`：带session/generation隔离的startup_status/startup_confirm，最终确认只放行一次。
- `GuideBot/conversation/core.py`、`m260c.py`：ready等待真实采音；最终确认前保持音频off、暂停上传，处理云端维护事件；随后才启用唤醒/对话/导览。
- `GuideBot/task/runtime.py`：第一语音阶段共享整场确认门；后续任务不重复询问。独立任务三固定音频也在设备准备好后等待该门。
- 内部final_start_confirmation由main启用；现有独立诊断工具不额外加一次Enter，但共同获得真实采音就绪检查。

## 验证范围

12项新增专项测试：无原始包不会ready、静音包可就绪、旧包撤销就绪、最终确认幂等和fence、旧连接撤销状态、初始化期间Enter不启动、初始化失败不出现最后提示、真实dialogue方法在最终Enter前不调用业务、等待期间云端过期重连、独立任务三不提前播放。原采样缺口测试补充构造器状态；浏览器监控测试隔离宿主真实比赛锁，避免碰到其他正在运行的main。

完整888项单测通过 `/tmp/final-startup-gate-final-unit.log`；`main.py --check`、py_compile和diff检查通过。本轮没有打开真实麦克风、播放音频、发运动指令或调用云端API，现场验收需人工按Enter。
