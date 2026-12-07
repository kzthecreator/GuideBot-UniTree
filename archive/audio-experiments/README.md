# 麦克风实验归档

这里保存 XVF3800 全部实验和 M260C 原实验控制台快照。M260C 快照包括旧版唤醒、单麦热词重播、多路 AEC、双麦转写对比、校准、MVDR、LCMV 和旧版动态波束。历史的 Mac 音频安装依赖见 `requirements-macos.txt`。

从仓库根目录执行以下命令进入归档工具目录。归档内的同名模块供历史工具加载，也能访问仓库根目录的依赖。

```sh
repo_root="$PWD"
cd archive/audio-experiments
PYTHONPATH="$repo_root" python -m xvf3800_adapter --help
PYTHONPATH="$repo_root" python -m m260c_adapter --help
```

[当前 M260C 入口](../../m260c_adapter/README.md)

旧版 Sherpa 关键词检测器和词表保存在归档的 `m260c_adapter/`。Jetson 上的 KWS 模型位于 `~/.local/share/guidebot/archive/sherpa-keyword-spotting/`。
