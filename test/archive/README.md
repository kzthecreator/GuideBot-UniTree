# 历史归档

保留旧实现以供协议参考和回归验证，不作为正式启动入口。当前入口为仓库根目录的 `python main.py`，当前豆包实现位于 `GuideBot/conversation/providers/doubao.py` 和 `GuideBot/task/guide/doubao.py`。

| 路径 | 用途 |
| --- | --- |
| `doubao-demo/` | Mac 上验证的原始实时对话 demo，仅供协议参考 |
| `doubao/` | 旧 provider、多 provider CLI 快照及历史事件测试 |
| `anchor_planner/` | 旧锚点规划器；仍被现有测试及开发工具引用，必须保留 |
| `gesture/` | 历史手势 prompt |
| `layout/` | 目录迁移前的文件快照 |

豆包历史测试可从仓库根目录手动运行（不连接云端或设备）：

```bash
conda activate GuideBot
python -m unittest discover -s test/archive/doubao/tests -p 'test_*.py'
```

`conversation_legacy.py` 仅为历史快照，旧相对路径和参数不得作为当前使用说明。配置与密钥留在本机，不将 demo 本机配置加入 Git。

2026-12-04 按用户确认清理了 Docker Humble、ROS2 管理迁移前入口、旧 execution_v1 和旧 Unitree 手柄运动归档。历史报告中提到这些目录时，描述的是当时状态，不表示文件仍存在。未卸载 Docker、镜像或外部依赖。
