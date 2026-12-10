# Agent entry point

Read `test/docs/AGENT_HANDOFF.md` when taking over this project. Its opening summary
contains current progress, validated limits, and links to detailed evidence.
This timestamp optimization round is closed; follow the user's next task.

The user restores downloaded audio manually at `~/GuideBot-UniTree/recordings`.
Use `test/docs/AGENT_HANDOFF.md` as the authoritative handoff, independently of that folder.

Keep runtime audio manually triggered by Enter. Use the named GuideBot Conda
environment; store SDKs/models outside business code and credentials/recordings
outside Git. For installation or dependency changes, read `test/docs/setup.md` and use
the Python 3.8 environment and the single pinned `requirements.txt` for this
JetPack 5.1.1 / CUDA 11.4 host.
## 开发交付记录

每次开发在交付说明中写清两项：

1. 功能：说明用户可见行为、触发方式和预期结果。
2. 受影响链路：写明入口、经过的模块或服务、涉及的配置或设备，以及最终输出或状态。逐条记录验证方式与结果，明确已有验收、本轮复测和待验证项。
