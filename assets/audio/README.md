# 静态音频

`tour/` 保存当前正式导览的3份已确认原录音（point_0、point_1、point_2），纳入Git；manifest.json记录SHA256、大小与点位。动作锚点和分段配置仍维护于developer/tour/motion_plans/，不复制一份。

音频按原始字节保存，不重新合成或转码。注册优先使用规划的原路径；该路径不存在时，按SHA256从仓库音频清单查找，仍严格校验哈希。原路径字段保留，避免改变已发布bundle身份。

克隆后在项目根目录运行：

```bash
python test/tools/tour/prepare.py --gestures
python test/tools/tour/check_versions_flow.py
```

生成的11段播放资源及动作缓存保存在`${XDG_DATA_HOME:-~/.local/share}/guidebot/tours/`，不重复提交。模型和凭据仍需按docs/setup.md配置。现场麦克风录音、实验素材和按钮录音继续留在Git外；只有tour目录允许提交WAV。
