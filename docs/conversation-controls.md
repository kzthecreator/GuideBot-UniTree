# 豆包普通对话与导览控制

正式入口统一为根目录main.py，默认豆包、M260C六麦。激活GuideBot Python3.8后：

```bash
python main.py --service conversation
```

按Enter授权后说“小创”，问候播完看到“正在听”再提问。以后播完直接问下一句。普通对话播放时不支持语音或终端wake打断；空回车、stop回车或Ctrl+C停止整个会话。

导览：

```bash
python main.py --service tour --gesture-backend unitree
```

选择点位并回车启动。讲解与豆包回答播放时，说“小创”或空回车均转入提问；正在聆听时回车不清掉问题。回答等待期仅回车可取消，不另开语音唤醒。stop回车退出。看到“正在听”后再提问。

收听问题没有本地VAD或SenseVoice，默认原声→AGC→豆包云端判停，20ms分包。降噪与AGC各有独立启动开关。完整检查和音轨说明见 [验收流程](doubao-m260c-acceptance.md)。
