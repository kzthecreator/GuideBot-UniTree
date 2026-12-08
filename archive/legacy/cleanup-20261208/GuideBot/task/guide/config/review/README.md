当前状态：用户已确认接入正式point_1；人工计划为GuideBot/task/guide/config/motion_plans/point_1.json，7个正式续讲片段，保留18段细分审阅。正式音频逐字节、43动作起止时刻与独立演练一致。重建入口test/tools/tour/narration/publish_point1.py，然后运行test/tools/tour/prepare.py。

# 沙盘前审阅稿与统一语音

正式points.json未改动。point_1.review.json为18个语义片段、43次动作调用的审阅提案，每批最多3次，保留原文与跨段姿态衔接。不是运行时手势缓存。原始用户稿保存在point_1.source-plan.md。

音色/语速唯一配置为GuideBot/task/guide/config/speech.json：jingdiannvsheng、1.0。STEP_VOICE不覆盖，冲突的显式参数拒绝。实时接口接受配置但未回显speed；不同模型的自然停顿与听感不保证逐毫秒一致。

试听：http://127.0.0.1:8778/opening-unified/ 与 http://127.0.0.1:8778/point1-review/ 。源音频、时间戳保存在~/.local/share/guidebot/tours/sources/，不进入Git。开场旧稿备份在opening-unified-female-v1/previous-plan.json。

重建工具：rebuild_opening.py（开场语音及动作重算）、prepare_point1_review.py（第二段语音和时间戳，可复用缓存）、render_review.py（网页与时间线）。

## 本次新增或修改的文件

- `GuideBot/speech.py`
- `GuideBot/conversation/session.py`
- `GuideBot/conversation/providers/stepfun.py`
- `GuideBot/conversation/providers/stepfun_tts.py`
- `GuideBot/task/guide/assets.py`
- `GuideBot/task/guide/manual.py`
- `runtime/app/services.py`
- `GuideBot/task/guide/config/motion_plans/point_0.json`
- `GuideBot/task/guide/config/review/point_1.review.json`
- `GuideBot/task/guide/config/review/point_1.source-plan.md`
- `GuideBot/task/guide/config/review/README.md`
- `developer/README.md`
- `test/tools/tour/narration/prepare.py`
- `test/tools/tour/narration/README.md`
- `test/tools/tour/narration/prepare_point1_review.py`
- `test/tools/tour/narration/rebuild_opening.py`
- `test/tools/tour/narration/render_review.py`
- `test/unit/conversation/test_speech_policy.py`
- `test/unit/tour/test_tour_registration.py`
- `test/docs/tour-service.md`
- `test/docs/AGENT_HANDOFF.md`
