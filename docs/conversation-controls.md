# 豆包实时对话：终端打断

正式实时对话默认使用豆包；如需StepFun，显式添加`--voice-provider stepfun`。

从方案A根目录启动：

```bash
/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python main.py --service conversation --gesture-backend unitree
```

启动就绪后按Enter激活，看到“正在听”即可直接说话，无需说“小创小创”。当前临时关闭语音关键词唤醒和打断，保留程序内voice_interrupt_enabled=True的恢复入口。

- 输入`wake`再回车：打断当前回答（包括音频和动作）或取消正在等待的模型回答，重新收听。
- 已在收听且没有等待中的回答时，`wake`仅提示，不清掉正在收听的问题。
- 空回车或`stop`再回车：停止整个会话，释放设备。
- Ctrl+C：取消或退出，沿现有清理流程释放资源。

命令在启动会话的同一个终端输入。生效需要重启已有会话。此规则只针对豆包conversation；tour继续沿用空回车打断、stop退出。StepFun未增加终端唤醒能力。

终端命令经现有资源RPC进行session/generation与active状态检查，再由豆包传输线程取消回答并切换收听；不从终端线程直接操作音频或机器人。实时动作0.7秒过渡及原截止策略保持。
