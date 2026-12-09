# 任务一问答测试

```bash
conda activate GuideBot
python 'tools/task1:consultant/test_conversation.py'
# 临时更换服务商，不修改全局默认：
python 'tools/task1:consultant/test_conversation.py' --voice-provider stepfun
```

VS Code直接运行也可，解释器使用GuideBot环境。首Enter授权后才连接云端和启动录音播放；直接进入任务一沙盘问答阶段，不需要先说唤醒词。聆听时识别到配置的唤醒词（当前小波）即正常退出，不进入任务二。回复播放期间不打断，沿用正式任务对迟到唤醒识别结果的处理。

后续空Enter仅标记发言起止，不提交语音或触发退出。stop或Ctrl+C可手动结束。

读取GuideBot/conversation/config/conversation.json的供应商、降噪、AGC和判停设置，以及GuideBot/task/consultant/providers/<供应商>/的prompt.md和skills.json；复用正式TaskConversation._options和同一个会话实现。可用--force-submit/--no-force-submit临时覆盖判停策略。

测试不启动ROS、导航栈、RViz、预录欢迎语或上肢动作，不能替代完整任务的系统验收。真实云端请求会产生API用量。日志、阶段录音、prompt/技能快照位于~/.local/state/guidebot/experiments/consultant-conversation-*；experiment.json记录wake_detected正常结束原因及识别时刻，result.json为会话汇总。可用--output指定新的实验目录，不覆盖已有目录。
