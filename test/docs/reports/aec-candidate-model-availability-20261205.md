# AEC 候选模型公开可运行性核查（2026-12-05）

本页核查 DiffVQE / DiffVQE2 与 LMPAN 的论文、作者仓库与公开推理资产，并收录主任务的 DeepVQE 核查结果。本页子任务只做网络读取，未安装依赖、改动 GuideBot 环境、录放音或上传本机录音；主任务另行执行 DeepVQE 第三方实现离线验证。

## 结论

截至本次检查，未找到这三组模型的**作者发布预训练权重加可执行推理实现**。因此不能诚实地给出它们处理本机既有录音的试听结果，也不能仅凭论文的因果性/运算量声称已兼容本机 Python 3.8、Torch 2.0、CUDA 11.4。阻碍首先是模型资产公开可获得性，而非已经验证过的环境冲突。

| 模型 | 一手资料核实 | 公开运行资产 | 本机离线试听 |
|---|---|---|---|
| DeepVQE | 已发现第三方 GGML AEC 实现及对应 GGUF 权重 [7]；不能称为微软官方发布 | `richiejp/deepvqe-ggml` 加 `richiejp/deepvqe-aec-gguf`；已在本机完成 CPU 离线推理 | 已生成试听，见下文 |
| DeepVQE-S | 本次未找到可确认的官方预训练 AEC 权重 | 不以 NS-only checkpoint 替代 AEC 模型 | 缺可确认权重，不能开展 |
| DiffVQE / DiffVQE-S | 非因果；5.13M / 3.43M 参数；首版 2026-05-05，v2 2026-06-17 [1] | 官方补充仓库仅样例 WAV、SVG、HTML 和 README [2] | 缺权重与推理代码，不能开展 |
| DiffVQE2 / DiffVQE2-S | 因果低延迟版本；5.1M / 0.7M 参数；无额外前视时算法延迟 32 ms；首版 2026-09-19 [3] | 未检出独立官方模型仓库；作者实时演示框架明确不含展会模型 [4] | 缺权重与推理代码，不能开展 |
| LMPAN | 首版 2026-07-02；0.48M 参数、126M MACs；16 kHz，STFT 窗 32 ms、步长 16 ms [5] | 作者机构仓库公告论文，但 AEC 仍标 Developing；完整树无 LMPAN 实现/权重 [6] | 缺权重与推理代码，不能开展 |

## 易混淆事项

- DiffVQE-S 是 **3.43M**，DiffVQE2-S 才是 **0.7M**，不能混用体积。初代 DiffVQE 的论文明确写 “still non-causal”；不能把第二代的流式能力套用到初代。
- DiffVQE2-S 的额外前视为 1/2/3 帧时，论文表 1 的算法延迟分别为 40/48/56 ms；32 ms 是零额外前视版本。算法延迟不等于本机每帧计算耗时，也不等于端到端交互延迟。
- LMPAN 摘要的 “126 MACs” 漏写量级；正文及表 1 一致写 **126M MACs**。它结合传统 LAEC、参考轨和麦克风轨，不是已发布的可直接替换双输入端到端模型。WavLM-Large 的链接是训练损失用特征提取器，不能作为 LMPAN 推理权重。
- LMPAN 摘要声称实时能力，但本文未找到明确的因果性说明或固定算法延迟数值；32-ms STFT 窗本身不能证明整个网络只产生 32-ms 延迟。
- 论文能按拓扑/训练数据重现，与作者已经发布 checkpoint 是两件事；只有演示音频也不能处理新的本机录音。
- `Xiaobin-Rong/deepvqe` 的 README 说明删除 Align Block，并在 DNS3 上训练降噪；该 checkpoint 不能作为有参考轨输入的 AEC 结果 [8]。第三方 GGML AEC 模型须独立记录代码/权重版本及音频试跑结果，不能从名字推断其与原论文等价。

## 检索边界与直接证据

GitHub API 搜索 `DiffVQE`、`DiffVQE2`、`DiffVQE2 in:readme`、`LMPAN in:name`、`LMPAN in:readme` 及论文完整标题，并检查作者机构仓库。`DiffVQE-Demo` 完整树未截断，共 112 项：55 WAV、55 SVG、1 Markdown、1 HTML；Releases 为空。`alibaba/unified-audio` 完整树未截断，共 479 项，无含 LMPAN 的路径，Releases 为空。

作者 IFN 的实时演示仓库开头直接说明：**“Enhancement models presented at IWAENC are currently not included. We might add some in the future.”** Quick start 又说明 **“No models are bundled”**。这提供了比搜索不到更明确的缺资产依据。

Alibaba 官方仓库 2026/07/01 公告 LMPAN 获 Interspeech 2026 接收；其任务表把 AEC 列为 **“Developing”**、说明 **“upcoming in next release”**。这不等于所有未来/私有渠道均无模型，仅表示此次一手公开渠道未提供可复现试跑包。

Hugging Face 搜索 API 本次连接被重置，未把它算作“搜索无结果”证据。未联系作者、未发外部消息。论文 PDF 仅下载到 `/tmp/aec-source/` 供文字核验，未纳入 Git。

## 来源

1. [DiffVQE arXiv 2605.08189](https://arxiv.org/abs/2605.08189)，摘要、表 1；[PDF](https://arxiv.org/pdf/2605.08189)。
2. [作者 DiffVQE-Demo 仓库](https://github.com/ifnspaml/DiffVQE-Demo)、[补充试听页面](https://ifnspaml.github.io/DiffVQE-Demo/)、[完整文件树 API](https://api.github.com/repos/ifnspaml/DiffVQE-Demo/git/trees/main?recursive=1)。
3. [DiffVQE2 arXiv 2609.31703](https://arxiv.org/abs/2609.31703)，摘要、因果改造、表 1；[PDF](https://arxiv.org/pdf/2609.31703)。
4. [IFN Speech-Enhancement-Demonstrator README](https://github.com/ifnspaml/Speech-Enhancement-Demonstrator/blob/main/README.md)。
5. [LMPAN arXiv 2607.02062](https://arxiv.org/abs/2607.02062)，作者机构、模型架构、实施细节、表 1；[PDF](https://arxiv.org/pdf/2607.02062)。
6. [Alibaba unified-audio README](https://github.com/alibaba/unified-audio/blob/main/README.md)、[完整文件树 API](https://api.github.com/repos/alibaba/unified-audio/git/trees/main?recursive=1)。
7. [第三方 deepvqe-ggml，代码版本 6d0e85f](https://github.com/richiejp/deepvqe-ggml/tree/6d0e85f7dd8a950956a9e59db8d98ef272808d2d)、[第三方 AEC GGUF 权重，版本 0c4075e](https://huggingface.co/richiejp/deepvqe-aec-gguf/tree/0c4075ecbfe87f5fb7c1beede564ed28e9713464)；版本和下载情况由主任务核验。
8. [Xiaobin-Rong/deepvqe README](https://github.com/Xiaobin-Rong/deepvqe/blob/main/README.md)。


## DeepVQE 第三方 AEC 实录离线验证

使用 GuideBot Python 3.8.20，不安装或替换 Python 包。源码、模型和构建均在 `~/.local/share/guidebot/deps/DeepVQE-ggml/`。固定代码版本和权重版本见来源 7；F32 权重 SHA256 为 `8f8e339e6aea95b231c2249223234a701fbdf50925c11c18f53d4e53986cf93f`。GGML 子模块复用本机同一提交 `c044a8eeae2591faa0950c8b5e514cbc4bbfc4ca`；KissFFT 使用上游指定的 `1e56ac81667d53363a8483a9e53afdbdf49ddfab`。旧编译器不支持所有 ARM 变体，外部源码的 CMake 改为关闭 CPU_ALL_VARIANTS、打开 NATIVE；没有改动业务实现。

输入为 `recordings/m260c-wake-iyzifod4/raw-mix.wav` 和实际进入原 AEC 的 `aec-reference-input.wav`。按原 `capture.processed` 事件抽取播放期帧，保留 5 个原校准重置点及播放 token 切换重置，16kHz/256 样本逐帧处理。未追加 DPDFNet、AGC 或输出归一化。`deepvqe-active.wav` 为 41.904 秒，保持原 `localvqe.wav` 的播放期拼接时间轴；两处试听截取为 15–19 秒、27–31 秒。`deepvqe-full-raw-timeline.wav` 保留 44.992 秒原始录音轴，非播放期保持原声。

双 CPU 线程：帧耗时 p50 26.59 ms、p99 148.03 ms、max 229.45 ms，RTF 1.94；无非有限输出、无输出削波。该 RTF 是顺序离线流式调用计算耗时，不含串口、SDK 或队列模拟；只能说明本次配置慢于实时，不能外推 GPU 表现。

用原 SeACo 与原热词提示复核 6 个原窗口：

| localvqe 音轨窗口 | DeepVQE 输出 ASR | 是否含“小创” |
|---|---|---|
| 15.840–17.840 秒 | 哦我的这个家伙小创 | 是；原 LocalVQE 窗口不含 |
| 16.840–18.840 秒 | 啊没没啊没有都直接在 | 否 |
| 21.648–23.648 秒 | 行哎不是手机要操这么就 | 否；原 LocalVQE 的成功窗口 |
| 27.984–29.984 秒 | 我的动作可真实没有 | 否 |
| 28.984–30.984 秒 | 是十时生逢我的 | 否 |
| 29.984–31.984 秒 | 广告的我的 | 否 |

这不是全段在线唤醒计数，也不能把 17 秒附近出现关键词直接视作召回全面改善。29 秒附近仍未检出，原成功窗口也失去命中。音质及用户近端语音保留需结合试听，未将混合能量衰减冒充 ERLE。

脚本、模型校验、构建日志、结果 JSON 和音频保存在 Git 外：`~/.local/state/guidebot/experiments/m260c-iyzif-deepvqe/`。复现：

```bash
PYTHONPATH=/home/fk/GuideBot-UniTree /home/fk/.conda/envs/GuideBot/bin/python /home/fk/.local/state/guidebot/experiments/m260c-iyzif-deepvqe/run.py
PYTHONPATH=/home/fk/GuideBot-UniTree /home/fk/.conda/envs/GuideBot/bin/python /home/fk/.local/state/guidebot/experiments/m260c-iyzif-deepvqe/check_asr.py
```

未播放扬声器、采音、调用云端语音 API 或启动机器人；运行配置与固定 requirements.txt 未修改。
