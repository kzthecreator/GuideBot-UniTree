# 导览动作库：Pose / Motion / Sequence

## 当前只需两步

在机器人稳定站立、硬件急停可用、现场有人监护且没有其他 `rt/arm_sdk` 发布进程时，从项目根目录运行：

```bash
./build/teach_with_name
```

按 Enter 记录关键帧，输入 `q`，然后输入清单中的动作名。`neutral` 只需一帧；动态动作可以只录一帧目标手势，也可以录多帧核心轨迹，不用额外录入 neutral。

录制完成后打开[动作库验收网页](http://100.101.36.77:8781/)，只设置“最短核心时长”。

```bash
python test/tools/motion/motion_timing_ui.py --host 100.101.36.77 --port 8781
```

验收先用0.5秒准备到已验收的中性姿态，随后演示“中性 → 按相邻姿态用0.5～1秒进入第0帧 → 设置的最短核心时长 → 按相邻姿态用0.5～1秒回中性”。核心帧间等分，无末帧保持；单帧姿态核心为0。演示为核心+进入时间+返回时间，含中性准备再加0.5秒，接管与释放另计。成功后直接释放，不沿动作原路倒放；取消或失败仍执行停止和释放清理。

完成当前配置的真机试播后才能“确认可用”；离线演练不可确认。确认只更新验收时间要求和版本，不修改录制关节数据。旧timing_profile仅作兼容存储；实时业务固定0.7秒入口，离线业务按相邻姿态用0.5～1秒入口、批准核心下限和独立关键词锚点，无库级最低末帧保持。低层显式Sequence/total_ms参数属于手工轨迹接口，不作为业务自动规划规则。

正式导览、实时对话、在线容错、回中性姿态及缓存回放共用`GuideBot/gesture/core_timing.py`中的实时0.7秒/离线0.5～1秒规则。两个已锚定姿态之间未锚定的帧等间隔插值，核心总时长不得低于验收下限；动作间空档保持末姿态，不自动回中性。实际执行沿用线性插值及已有位置、状态和跟踪检查，离线通过不代表现场运动效果已验收。

## 源码基线与兼容性

- `teach_with_name` 原来按 Enter 记录双臂 14 关节姿态，把每一行写成 `0.3秒 + 14角度`，保存于 `motions/<类别>/<名字>.dat`。它本身从未自动补 neutral，但旧录制说明建议手工补首尾 neutral。
- `play` 使用独立的 `arm7_action.dat`，线性插值播放，L2 时倒序返回起始姿态；它不是导览动作库播放器。
- `play_with_motions` 是旧拳击示例，读取平铺 `motions/*.dat`，线性插值并依赖 guard 姿态；不读取导览元数据。
- 旧四段 JSON 标签仍把 a/b/c/d 当作四个独立文件，以目标总时长缩放每个文件的全部行。此接口保持兼容，但首帧仍计入旧接口时长；新的过渡和核心时长语义只由 Sequence 提供。

旧 `.dat` 的两行文件头和 14/15 列动作点格式未变；旧文件可通过 `init-meta` 导入。新版用元数据 `schema_version=3` 表达首尾锚点和时间信息，旧 v2 已批准动作仍可用于四段接口，但 Sequence 要求 v3。

## 三层目录

| 层 | 目录 | 内容 |
| --- | --- | --- |
| Pose Library | `poses/basic/` | 手动录制的 `neutral`，恰好 1 帧 |
| Motion Library | `motions/<类别>/` | `greet_open` 等动态动作，每个至少 2 帧 |
| Sequence Library | `sequences/*.yaml` | 以姿态、手势、过渡、保持时间组合流程 |

22 个合法名称、类型和优先级在 `config/motion_catalog.json`。录制器只接受清单内的名称。`metadata/<名字>.json` 统一保存审批记录和 SHA-256；不存在默认的 neutral 入口或出口。`neutral` 是你自己录制并验收的静态姿态，不从宇树运控自动抓取，也不等同于交还控制权。

## 录制一个新动作

从项目根目录运行 `./build/teach_with_name`，确认机器人稳定站立，硬件急停可用，并关闭其他 `rt/arm_sdk` 发布进程。程序只控制双臂 14 关节并保持腰部，不接管下半身。先把手臂摆到该动作的**真实入口姿态**，按 Enter 记录首帧；移动到关键姿态依次按 Enter；在**真实出口姿态**按 Enter 记录末帧，再输入 `q` 和清单动作名。录错时输入 `c` 并按 Enter，程序会释放控制并丢弃本次全部录制帧，不创建或覆盖动作文件及元数据；Ctrl+C 或输入中断也不会保存。

静态 `pose` 恰好记录一帧。动态 `motion` 可以只记录一帧目标手势：播放时从当前手臂姿态线性过渡至该帧，不需要额外录入 neutral；它没有帧间比例，元数据标称核心时长为 0。多帧 `motion` 的首尾帧是核心轨迹锚点；帧间比例初值为等比例，每段在 `.dat` 中暂记 0.3 秒。按 Enter 的实际间隔不影响比例。第一行的 0.3 秒只用于旧播放器兼容，Sequence 不把它算入核心动作时长。旧动作仍按原有时间比例读取。保存时自动写 v3 `draft` 元数据；如果覆盖旧文件，会增加版本并清除验收状态。

录制 `neutral` 时只按一次 Enter，输入 `q` 后命名为 `neutral`；保存到 `poses/basic/neutral.dat`。录制器本身会接管双臂并锁定腰部，只能在机器人稳定站立时运行，录制完成后会释放控制。导览服务运行时才使用下面的 `acquire` / `release` 流程。

元数据包含动作名称/类型、14 关节顺序、关键帧时间戳、标称时长、首尾关节角、循环与中断策略、standing 模式、速度/加速度上限及关节限位配置引用。录制器自动生成，试播确认后自动更新；当前无需手工管理。`loopable` 默认为 false，`interruptible` 默认为 true。

## 验收与关节限位

真机试播完成后，在终端确认动作可用即可。程序自动记录本机用户名与带时区的确认时间，播放失败不会自动确认。

Sequence 会额外要求 `config/arm_joint_limits.json` 中逐关节边界和验收记录为 `verified=true`。仓库模板故意留空且未核定；必须由 G1 EDU+ 实机资料和现场人员核对后填写。未核定时服务端拒绝 Sequence。软件保留关节位置及命令跟踪检查，动作播放不按速度或加速度自动扩时；不会证明避碰、站立稳定、行走兼容或按键接触安全。当前服务端仅用于静止站立，下半身继续交给宇树原有运控。

### 未批准动作的单次试播

试播是独立于正式播放的入口，接受 `draft` / `tested` / `approved` 的 v3 动作，并校验清单、文件摘要、首尾锚点和速度/加速度。如果关节限位配置已核定，试播还会检查逐关节范围；未核定时允许由现场操作员监督试播，但状态会显示 `joint_limits_verified=false`，此时**没有逐关节范围校验**。`--check` 只从动作首帧姿态离线规划，不连接机器人：

```bash
python3 test/tools/motion_ctl.py preview neutral --check
```

当前仓库的 `config/arm_joint_limits.json` 仍是未核定的空模板。上述命令可以通过，但会提示未做关节范围校验；正式 Sequence 仍要求按 G1 EDU+ 资料核定 14 个关节的 `min_rad`、`max_rad` 后才能运行。不要按录制轨迹的极值反推机械限位。

确认机器人稳定站立、硬件急停可用、现场有人监护且无其他 `rt/arm_sdk` 发布者后，在项目根目录运行**一条命令**：

```bash
python3 test/tools/motion_ctl.py preview neutral
```

命令会先做离线校验，再自动启动专用服务端、观察至少 500 ms 有效 lowstate、渐入接管、试播、回到本次接管前姿态、释放控制权，然后退出。与原始 `play` 一样，这种有人监护的单次试播不根据腿部和机身瞬时速度自行判断是否停稳；操作员须先确认机器人没有行走。仍会检查 lowstate 时效、遥控退出和关节跟踪。无需另开终端或输入 `PREVIEW`。按 Ctrl+C 会请求取消和释放；硬件急停仍须可用。只想检查数据或演练完整通信流程时分别使用：

```bash
python3 test/tools/motion_ctl.py preview neutral --check
python3 test/tools/motion_ctl.py preview neutral --offline
```

每次命令只试播**一个**动作。已保存完整时间配置时，可用 `python3 test/tools/motion_ctl.py preview greet_open --total-ms 6000` 按两层比例试播；省略总时长默认请求已保存的最短总时长。没有完整时间配置时保留旧接口：多帧 motion 默认按标称核心时长播放，可传入 `--duration-ms`、`--weights-json`，单帧可用 `--transition-ms`、`--hold-ms`。显式指定这些旧参数会使用旧规划方式，不能与 `--total-ms` 混用。入口默认300 ms，使用原版线性插值且不扩时；旧接口末帧默认保持0.5秒。完成后自动返回并释放控制。只有真机单命令试播完成并输入 `y`，程序才会记录确认；`--check`、`--offline` 和 `--send` 不会自动确认。

## Sequence 与播放

### 网页组合试播

在原时间轴网页下方的“组合试播”区域，可添加动作、设置每步总时长、上移／下移或移除步骤。默认组合为 `neutral → greet_open → neutral → present_right → neutral`，默认请求分别为1000、3000、1000、3000、1000 ms，可自行修改。每步使用该动作已保存的完整比例、核心帧间比例和最短总时长；未保存配置时先在上方保存。页面会显示每步及全组的请求／规划时长，低于各动作最短值时按该下限执行，不再因速度或加速度扩时。

“校验组合”检查所有动作和配置；“离线组合演练”完整模拟通信流程，不连接机器人；“真机组合试播”一次接管后连续执行整组，中间不释放控制权。运行时显示当前步骤，并可用“取消组合”中止。组合结束或取消后，用2秒线性轨迹直接返回本次接管前姿态，再释放控制权，不倒放整组动作。接管、返回及释放不计入组合规划时长。组合试播接受 draft/tested/approved 动作，不会自动批准或改写任何动作元数据。网页编辑的组合会保留在当前浏览器，可下载为 Sequence JSON。

也可从命令行试播预置组合：

```bash
python3 test/tools/motion_ctl.py preview demo --sequence-file sequences/neutral_greet_present_demo.json --check
python3 test/tools/motion_ctl.py preview demo --sequence-file sequences/neutral_greet_present_demo.json --offline
# 真机整组试播（有人监护并确认机器人静止后执行）
python3 test/tools/motion_ctl.py preview demo --sequence-file sequences/neutral_greet_present_demo.json
```

下载的 JSON 同样可作为 `--sequence-file` 输入；正式高层接口仍使用 `{"序列": ...}` 和 `motion_ctl.py sequence --file <文件>`，并保留已批准动作和已核定关节限位的要求。组合试播本机请求使用 `{"组合试播": ...}`，仅由 `--allow-preview` 专用试播服务接收。

### 完整动作总时长接口

先在网页保存动作的完整比例与最短总时长，再由高层下发 `total_ms`，单位毫秒：

```yaml
sequence_name: greet_timed
steps:
  - type: motion
    name: greet_open
    total_ms: 6000
```

对应本机 Socket JSON 为 `{"序列":{"sequence_name":"greet_timed","steps":[{"type":"motion","name":"greet_open","total_ms":6000}]}}`。高层不必重复下发比例。`total_ms` 范围为1到600000 ms，每次表示一次完整动作，不能与旧的 `duration_ms`、`transition_ms`、`hold_ms` 或 `repeat>1` 混用；未保存完整配置的动作会被拒绝。单帧 pose/motion 也支持这一接口，核心比例须为0。

完整时间配置保存在动作元数据中，例如三帧动作：

```json
"timing_profile": {
  "phase_weights": {"transition": 1, "core": 4, "hold": 1},
  "minimum_total_ms": 12000,
  "frame_weights": [1, 3]
}
```

入口和多帧核心权重须大于0；保持可为0。单帧、两帧的 `frame_weights` 为 `[]`，仅三帧及以上设置各帧间段的相对权重。权重无需加起来等于1或100。修改完整配置会清除原验收状态，需重新试播确认。完整配置使用元数据中的精确权重；旧播放器继续使用 `.dat` 自身的时间，不读取完整配置。

### 旧分段时间接口

示例：[greet_guest.yaml](../../../../assets/motions/sequences/greet_guest.yaml)。YAML 由 PyYAML 安全解析，依赖见 `requirements.txt`。

```bash
python3 test/tools/motion_ctl.py sequence --file sequences/greet_guest.yaml --check
./build/motion_library_server
python3 test/tools/motion_ctl.py acquire
python3 test/tools/motion_ctl.py status
python3 test/tools/motion_ctl.py sequence --file sequences/greet_guest.yaml
python3 test/tools/motion_ctl.py status
python3 test/tools/motion_ctl.py release
python3 test/tools/motion_ctl.py status
```

`--check` 不连接机器人，从首个步骤的入口姿态离线规划；仍要求动作已批准且关节限位已核定。正式服务端读取当前实测双臂姿态；若与当前命令姿态偏差不超过 0.03 rad，会先用一段0.5秒线性轨迹接到实测姿态，再进入步骤首帧，偏差更大则拒绝序列。多帧 motion 的 `transition_ms` 控制进入首帧，`duration_ms` 控制首帧到末帧的核心轨迹总时长；单帧 motion 的 `transition_ms` 控制进入目标姿态，若设置 `duration_ms` 则以它覆盖该过渡目标时长。`hold_ms` 是末帧保持。每段均使用参照 `./play` 的线性插值，严格按请求时长规划，不再提供五次平滑模式；关键帧处不保证速度连续。`repeat>1` 仅适用于已标记 `loopable=true` 的动作。

服务端默认以 `ownership=released` 启动，不发布上半身关节指令。机器人停稳后发送 `python3 test/tools/motion_ctl.py acquire`，确认 `status` 中 `ownership=owned`，再播放 Sequence 或单个动作。行走前发送 `python3 test/tools/motion_ctl.py release`，它先取消动作并减速、回到本次接管前的双臂和腰部姿态，再将 `arm_sdk` 权重降为零；确认 `status` 中 `ownership=released` 后才启动导航。`neutral` 只在需要静止展示的 Sequence 里调用，不承担行走过渡姿态。重新停稳至少 500 ms 后才能再次接管。若接管末端实测姿态偏差过大，控制器会退回 `released`；若拥有控制权时检测到腿部关节速度超限，会立即将权重设为零并退出服务端，需人工检查后重启。此流程尚未联调机器人原生运控的走动/静止模式切换，不能仅凭关节速度判定所有运控模式；导航端还需遵守上述状态握手。

`interrupt` 减速后暂停并记录当前 Sequence 步骤/关键帧；`resume` 从未完成部分重新规划；`stop` 取消并清除断点。不可普通中断的步骤会拒绝 `interrupt`，但 `stop` 仍可安全取消。若短减速轨迹不满足约束，控制器会走到当前步骤的零速边界后暂停，响应时间可能延长。讲解文本、TTS 与导航断点仍由上层系统管理，机器人硬件急停必须独立可用。
