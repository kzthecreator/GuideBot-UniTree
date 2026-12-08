下面严格只调用你给的动作库（32 个已验收动作），按字级别规划。规则：**每批最多 3 个动作、串行不并行、左右同时姿态只能走 `B_` 条目、专名与数字用 `B_Single_Emphasis`/`L_Single_Arm_Beat`/`R_Single_Arm_Beat` 做节拍、抽象关系用库内双臂描摹动作**。库内没有的动作不虚构，用最接近的条目承载。

---

### 第一段：项目定位与区位

**“各位领导”** → `L_Greeting_Wave`，frame=0 对齐“各位”。左臂抬起挥动迎宾，hold_s 设 0.3 秒。

**“所处的位置”** → `R_Center_Present`，frame=0 对齐“位置”。右臂抬至体前中线附近，指向所在位置。

**“最大型产业创新综合体”** → `B_Open_Hold`，frame=0 对齐“最大型”。双臂向两侧舒展，用开放宽幅描摹“最大型/规模”。

> 本批 3 个：`L_Greeting_Wave` → `R_Center_Present` → `B_Open_Hold`。

**“香洲创港中心项目”** → 不另配动作，由 `B_Open_Hold` 保持覆盖。

### 第二段：区位优势

**“坐落于香洲主城区”** → `B_Tier_Stack`，frame=0 对齐“坐落”。双前臂一低一高静态分层，示意“位于某片区/层级”。

**“交通便利、配套完善”** → `B_Upright_Pair`，frame=0 对齐“交通”。双前臂左右竖立并列，左承载“交通”、右承载“配套”。

**“港珠澳大桥口岸、澳门和横琴”** → `R_Short_Nudge`，frame=1 对齐“港珠澳”，再次调用对齐“横琴”。右臂连续前送标记目的地列举。

**“香港、深圳、广州”** → 再次 `R_Short_Nudge`，frame=1 对齐“香港”，再次调用对齐“广州”。延续递出节拍。

**“区位优势十分突出”** → `B_Forearm_Slant_Up`，frame=1 对齐“突出”。双前臂斜向上扬，强调“突出”。

> 本段拆两批：第一批 `B_Tier_Stack` + `B_Upright_Pair`；第二批 `R_Short_Nudge` ×2 + `B_Forearm_Slant_Up`。

### 第三段：产业高地

**“核心区域”** → `B_Forearm_Converge`，frame=1 对齐“核心”。双前臂向中线汇合，表达“核心/集中”。

**“不到全市 1% 工业用地”** → `B_Single_Emphasis`，frame=1 对齐“1%”。双臂屈肘体前，左臂小幅摆动一次，标记第一个比例数字。

**“近四分之一的工业增加值”** → 再次 `B_Single_Emphasis`，frame=1 对齐“四分之一”。第二次节拍标记第二个比例。

**“8 平方公里”** → `B_Lifecycle_Sweep`，frame=0 对齐“8”。双前臂横向扫移起势，承载土地范围。

**“1300 亿工业产值”** → `B_Open_Hold`，frame=0 对齐“1300”。双臂大幅舒展，描摹“1300 亿”规模。

**“亩产水平位居全国领先”** → `B_Forearm_Slant_Up`，frame=1 对齐“领先”。双前臂斜向上扬，强调“领先”。

> 拆两批：第一批 `B_Forearm_Converge` + `B_Single_Emphasis` ×2；第二批 `B_Lifecycle_Sweep` + `B_Open_Hold` + `B_Forearm_Slant_Up`。

### 第四段：人大代表联络站

**“设立于此”** → `L_Front_Hold`，frame=0 对齐“此”。左前臂屈伸至腹前，指向所在位置。

**“服务产业发展、助力企业成长”** → `B_Support_Cradle`，frame=1 对齐“服务”。双前臂汇合上抬，表达“承托/服务”。

### 第五段：总体规模

**“8.7 万平方米”** → `B_Single_Emphasis`，frame=1 对齐“8.7”。节拍标记第一个面积数字。

**“近 50 万平方米”** → 再次 `B_Single_Emphasis`，frame=1 对齐“50”。第二次节拍标记第二个面积。

**“不同发展阶段”** → `B_Tier_Stack`，frame=0 对齐“不同”。双前臂一低一高分层，表达“不同阶段”。

**“5 种全生命周期”** → `B_Lifecycle_Sweep`，frame=0 对齐“5 种”，frame=1 对齐“全生命周期”。双前臂从左前向右前横扫一次，表达“全周期覆盖”。

### 第六段：5 种产业载体

**“初创型科技企业”** → `L_Side_Present`，frame=0 对齐“初创型”。左臂抬向左侧展示，承载第一类企业。

**“20 多位博士、40 多位硕士”** → `B_Single_Emphasis`，frame=1 对齐“20”，再次调用对齐“40”。两次节拍标记人才数字。

**“生产实验型企业”** → `R_Side_Present`，frame=0 对齐“生产”。右臂抬向右侧展示，承载第二类企业。

**“高速成长型企业”** → `B_Forearm_Slant_Up`，frame=1 对齐“高速”。双前臂上扬，描摹“高速成长”。

**“3 栋甲级标准研发办公楼”** → `B_Single_Emphasis`，frame=1 对齐“3 栋”。节拍标记栋数。

**“上市公司、独角兽企业”** → `B_Upright_Pair`，frame=0 对齐“上市公司”。双前臂左右竖立，左承载“上市公司”、右承载“独角兽”。

**“15 栋多层总部办公楼”** → `B_Single_Emphasis`，frame=1 对齐“15”。节拍标记栋数。

**“生物医药创新企业”** → `L_Side_Present`，frame=0 对齐“生物医药”。左臂抬向左侧展示，承载第五类企业。

**“与暨南大学联合打造”** → `B_Forearm_Converge`，frame=1 对齐“联合”。双前臂向中线汇合，表达“联合打造”。

**“提供专业支撑”** → `B_Support_Cradle`，frame=1 对齐“支撑”。双前臂汇合上抬，表达“支撑”。

> 本段动作多，按每批 3 个拆多批串行提交，不并行。

### 第七段：5 大配套体系总述

**“5 大完善的配套体系”** → `B_Lifecycle_Sweep`，frame=1 对齐“5 大”。双前臂横扫到位，标记“5 大”覆盖范围。

### 第八段：配套列举

**“第一”** → `L_Single_Arm_Beat`，frame=1 对齐“第一”。左臂短促下压，标记第一条。

**“2200 套”** → `B_Single_Emphasis`，frame=1 对齐“2200”。节拍标记套数。

**“第二”** → `R_Single_Arm_Beat`，frame=1 对齐“第二”。右臂短促下压，标记第二条。

**“2 大产业邻里中心”** → `B_Single_Emphasis`，frame=1 对齐“2 大”。节拍标记数量。

**“足不出园就能满足生活所需”** → `B_Forearm_Converge`，frame=1 对齐“足不出园”。双前臂汇合，表达“园内闭环”。

**“第三”** → `L_Single_Arm_Beat`，frame=1 对齐“第三”。左臂下压标记第三条。

**“2 家不同档次酒店”** → `B_Tier_Stack`，frame=0 对齐“不同档次”。双前臂分层，表达“不同档次”。

**“第四”** → `R_Single_Arm_Beat`，frame=1 对齐“第四”。右臂下压标记第四条。

**“1200 人的会展中心”** → `B_Single_Emphasis`，frame=1 对齐“1200”。节拍标记人数。

**“第五”** → `L_Single_Arm_Beat`，frame=1 对齐“第五”。左臂下压标记第五条。

**“运动休闲设施”** → `B_Open_Hold`，frame=0 对齐“运动”。双臂舒展，表达“多样设施/开放休闲”。

> 本段按每条配套拆批，每批不超过 3 个动作，串行提交。

### 第九段：成效数据

**“2024 年”** → `B_Single_Emphasis`，frame=1 对齐“2024”。节拍标记年份。

**“同步推进”** → `B_Upright_Pair`，frame=0 对齐“同步”。双前臂左右竖立，左承载“产业发展”、右承载“人才引育”。

**“超 150 家”** → `B_Single_Emphasis`，frame=1 对齐“150”。节拍标记企业数。

**“近 4000 人”** → 再次 `B_Single_Emphasis`，frame=1 对齐“4000”。节拍标记人数。

**“突破 25 亿元”** → `B_Forearm_Slant_Up`，frame=1 对齐“突破”。双前臂上扬，表达“突破/增长”。

**“发展势头十分强劲”** → 再次 `B_Forearm_Slant_Up`，frame=1 对齐“强劲”。延续上扬，强调“势头强劲”。

### 第十段：过渡

**“以上是”** → `B_Forearm_Converge`，frame=1 对齐“以上”。双前臂汇合，做阶段性收束。

**“接下来”** → `R_Short_Nudge`，frame=1 对齐“接下来”。右臂前送一次，标记话题转向。

**“入驻企业的情况”** → `R_Center_Present`，frame=0 对齐“入驻”。右臂抬至体前中线，承载下一段主题。

**收束** → `B_Neutral_Rest`，frame=0，自然待机结束全段。

---

### 规划说明

- **全部来自现有库**：未虚构任何动作，所有调用均为表中 32 个已验收条目之一。
- **左右不并行**：所有双臂同时姿态均走 `B_` 条目（`B_Upright_Pair`、`B_Open_Hold`、`B_Forearm_Converge`、`B_Tier_Stack`、`B_Lifecycle_Sweep`、`B_Support_Cradle`、`B_Forearm_Slant_Up`），未同时调用 `L_` 与 `R_` 拼双臂。
- **数字统一节拍**：所有数字用 `B_Single_Emphasis` 单次节拍标记；序号“第一至第五”用 `L_Single_Arm_Beat`/`R_Single_Arm_Beat` 左右交替下压，形成列举节奏。
- **专名用递出节拍**：城市、目的地等连续专名用 `R_Short_Nudge` 连续前送标记，不逐词配语义手势。
- **抽象关系用库内描摹**：分层用 `B_Tier_Stack`、并列用 `B_Upright_Pair`、覆盖用 `B_Lifecycle_Sweep`、汇合用 `B_Forearm_Converge`、支撑用 `B_Support_Cradle`、上扬用 `B_Forearm_Slant_Up`。
- **收束**：段内用 `B_Forearm_Converge`，全段结束用 `B_Neutral_Rest`，不每动作后回中性。
- **库内缺口**：本段需要的“迎宾引导”“双臂计数节拍”“三向分指”等库内没有，已用 `L_Greeting_Wave`、`B_Single_Emphasis`、`B_Upright_Pair` 近似替代，未虚构新动作。