#!/usr/bin/python3
"""Build editable Impress/PowerPoint shapes and PDF; uses installed LibreOffice UNO."""
import uno, json, re, math
from pathlib import Path
from com.sun.star.beans import PropertyValue
from com.sun.star.awt import Point, Size
class FillStyle:
 SOLID=uno.Enum('com.sun.star.drawing.FillStyle','SOLID')
 NONE=uno.Enum('com.sun.star.drawing.FillStyle','NONE')
class LineStyle:
 SOLID=uno.Enum('com.sun.star.drawing.LineStyle','SOLID')
 NONE=uno.Enum('com.sun.star.drawing.LineStyle','NONE')
class ParagraphAdjust:
 CENTER=uno.Enum('com.sun.star.style.ParagraphAdjust','CENTER')
OUT=Path(__file__).resolve().parent
ctx=uno.getComponentContext();resolver=ctx.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver',ctx)
remote=resolver.resolve('uno:socket,host=127.0.0.1,port=2017;urp;StarOffice.ComponentContext')
desktop=remote.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop',remote)
def prop(k,v):
 p=PropertyValue();p.Name=k;p.Value=v;return p
doc=desktop.loadComponentFromURL('private:factory/simpress','_blank',0,(prop('Hidden',True),))
pages=doc.getDrawPages()
while pages.getCount()>1:pages.remove(pages.getByIndex(pages.getCount()-1))
C={'ink':0x172A45,'muted':0x64748B,'blue':0x2463D4,'light':0xEDF4FF,'green':0x18876A,'glight':0xEAF7F1,'orange':0xC57519,'olight':0xFFF3E4,'line':0xDCE4EE,'white':0xFFFFFF,'gray':0xF5F7FA}
U=21.1666667

def shape(page,x,y,w,h,fill='white',line=None,kind='RectangleShape'):
 s=doc.createInstance('com.sun.star.drawing.'+kind);s.setPosition(Point(round(x*U),round(y*U)));s.setSize(Size(round(w*U),round(h*U)));page.add(s)
 s.FillStyle=FillStyle.SOLID;s.FillColor=C.get(fill,fill) if isinstance(fill,str) else fill
 s.LineStyle=LineStyle.SOLID if line else LineStyle.NONE
 if line:s.LineColor=C.get(line,line);s.LineWidth=22
 return s

def text(page,x,y,w,h,content,size=17,color='ink',bold=False,fill=None,align=False):
 s=shape(page,x,y,w,h,fill or 'white',None,'TextShape')
 if fill is None:s.FillStyle=FillStyle.NONE
 s.TextAutoGrowHeight=False;s.TextAutoGrowWidth=False
 s.TextLeftDistance=s.TextRightDistance=0;s.TextUpperDistance=s.TextLowerDistance=0
 s.String=content;t=s.Text.createTextCursor();t.gotoEnd(True);t.CharFontName='Noto Sans CJK SC';t.CharFontNameAsian='Noto Sans CJK SC';t.CharHeight=size;t.CharHeightAsian=size;t.CharColor=C[color];t.CharWeight=150. if bold else 100.
 if align:t.ParaAdjust=ParagraphAdjust.CENTER
 return s

def line(page,x1,y1,x2,y2,color='line',width=30):
 s=doc.createInstance('com.sun.star.drawing.LineShape');s.setPosition(Point(round(x1*U),round(y1*U)));s.setSize(Size(round((x2-x1)*U),round((y2-y1)*U)));page.add(s);s.LineColor=C[color];s.LineWidth=width;return s

def arrow(page,x1,y1,x2,y2,color='blue'):
 line(page,x1,y1,x2,y2,color,35)
 a=math.atan2(y2-y1,x2-x1);n=9
 for d in [-.55,.55]:line(page,x2,y2,x2-n*math.cos(a+d),y2-n*math.sin(a+d),color,35)

def box(page,x,y,w,h,title,body='',tone='blue',size=17):
 fill={'blue':'light','green':'glight','orange':'olight','muted':'gray'}[tone]
 shape(page,x,y,w,h,fill);shape(page,x,y,5,h,tone)
 text(page,x+18,y+13,w-36,42,title,size,tone,True)
 if body:text(page,x+18,y+60,w-36,h-67,body,14,'ink')

def base(num,title,conclusion,source):
 p=pages.getByIndex(0) if num==1 else pages.insertNewByIndex(pages.getCount());p.Width=33867;p.Height=19050
 bg=doc.createInstance('com.sun.star.drawing.Background');bg.FillColor=C['white'];p.Background=bg
 text(p,64,26,1400,30,'GUIDEBOT  /  ENGINEERING PROGRESS  /  2026.11.30',11,'blue',True)
 text(p,64,76,1472,72,title,29,'ink',True)
 shape(p,64,160,1472,58,'light');text(p,82,171,1436,42,conclusion,17,'blue',True)
 line(p,64,827,1536,827)
 text(p,64,840,1375,40,source,9,'muted');text(p,1450,839,86,35,f'{num:02d} / 11',11,'muted',align=True)
 try:
  notes=p.getNotesPage()
  for i in range(notes.getCount()):
   s=notes.getByIndex(i)
   if s.supportsService('com.sun.star.presentation.NotesShape'):s.String='来源与验证边界：\n'+source+'\n'+conclusion
 except Exception:pass
 return p

def bullet(p,x,y,w,items,size=17,gap=53):
 for i,s in enumerate(items):
  shape(p,x,y+i*gap+12,7,7,'blue');text(p,x+22,y+i*gap,w-22,gap,s,size)

# 1
p=base(1,'GuideBot G1｜阶段进展汇报','已打通语音—动作基础链路；下一步推进现场可靠性与导航导览整合。','版本：main cf5b227 · 工作区含未提交音频修订；报告反映 2026-11-30 当前工作区。')
text(p,70,265,890,125,'语音交互 × 社交手势\n面向室内导览的工程系统',33,'ink',True)
text(p,73,425,860,80,'宇树 G1 EDU+  ·  云端语义规划  ·  机载对齐与执行',19,'muted')
box(p,1040,265,490,210,'当前阶段','从单项功能，走向可观测、\n可取消、可验证的整合链路。','blue',22)
for x,t,b,tone in [(70,'语音交互','流式音频与云端打断确认','green'),(565,'动作协同','LLM 候选＋本地完整轨迹','green'),(1060,'导航导览','软件验证；真机自动闭环待完成','orange')]:box(p,x,575,470,160,t,b,tone,20)
# 2
p=base(2,'总体进展｜已运行的链路与尚未闭合的验证','“已实现”“软件测试”“真机运行”分开陈述，不以测试数量替代现场验收。','来源：test/docs/AGENT_HANDOFF.md；test/docs/setup.md；foxy-d0x5sumu。389 为历史单元测试数，非真机次数。')
box(p,64,255,720,290,'已实现，并有实机运行记录','• StepFun 语音交互与播放期音频增强\n• DeepSeek 流式动作规划＋GPU 时间戳\n• 本地动作准入、顺延、录制轨迹执行\n• 导览离线讲解、插话与恢复部分流程','green',20)
box(p,812,255,724,290,'仍需验证／尚未完成','• 嘈杂环境与多轮交互长期稳定性\n• G1 真机自主导航、动态绕障\n• 人员定位及导航—导览完整联动\n• 动作完成的实测硬件反馈','orange',20)
box(p,64,575,1472,176,'当前环境（已纠正旧材料中的 Python 版本）','Ubuntu 20.04.6 LTS  ·  ROS 2 Foxy  ·  GuideBot Conda Python 3.8.20\nROS 2 DDS 与 Unitree SDK DDS 分离，由 IPC／原生宿主桥接。','blue',19)
# 3
p=base(3,'软件内部架构｜业务 ROS 图与原生 SDK 域分离','实际生产节点为 session_manager、conversation、gesture、motion；Tour 不是独立 ROS 节点。','来源：runtime/ros2/nodes/*.py；runtime/interfaces/guidebot_interfaces/；GuideBot/actions/semantic_planner.py。')
for y,label in [(265,'入口／会话'),(385,'业务模块'),(515,'通信／执行'),(665,'外部／底层')]:text(p,66,y+18,155,55,label,17,'muted',True)
box(p,235,255,970,92,'main.py → launcher → session_manager','conversation / tour 选择；生命周期与 Enter 启停','blue',18)
for x,t,b in [(235,'Conversation','音频、对话、播放事件'),(565,'Gesture','规划、对齐、调度'),(895,'Tour','讲解、插话、暂停恢复')]:box(p,x,375,310,100,t,b,'blue',17)
for x,t,b in [(235,'ROS 2 DDS｜业务节点','输入 Topic → Gesture → Motion Action'),(735,'Host Bridge / Motion Runtime','IPC → 原生宿主 → SDK')]:box(p,x,505,470,110,t,b,'blue',17)
arrow(p,705,560,735,560)
box(p,235,655,470,103,'机载处理','LocalVQE · FunASR GPU · Scheduler','green',17)
box(p,735,655,470,103,'Unitree SDK DDS｜底层域','音频／传感器／上肢控制','green',17)
box(p,1240,255,296,220,'云端服务','StepFun：实时语音\n\nDeepSeek：动作规划','blue',18)
box(p,1240,505,296,253,'关键真实接口','Topic\n/guidebot/conversation/input\nAction\n/guidebot/motion/\nexecute_gesture','muted',16)
arrow(p,720,350,720,370);arrow(p,565,480,565,500);arrow(p,970,620,970,650)
# 4
p=base(4,'音频感知｜只在播放期间增强，静听保留原声','AEC 消扬声器回声；NS 降噪；去混响处理反射；AGC2 控电平，四者职责不同。','来源：GuideBot/conversation/{stepfun,playback}.py、processing/；foxy-d0x5sumu 原声逐样本审计。')
xs=[64,360,656,952,1248];titles=['SDK 麦克风','LocalVQE v1.2','NS／去混响','WebRTC AGC2','StepFun 服务'];bodies=['16 kHz / mono\nPCM16 处理接口','AEC：扬声器回声\n输入播放参考','v1.2 联合模型\n背景噪声与反射','自动增益\n不等于语音识别','24 kHz 重采样\n流式上传']
for i,x in enumerate(xs):
 box(p,x,285,270,170,titles[i],bodies[i],'blue',18)
 if i<4:arrow(p,x+273,368,x+293,368)
text(p,363,242,555,35,'播放参考 PCM → AEC（与麦克风时间轴匹配）',15,'blue',True)
box(p,64,500,720,155,'播放结束／云端确认打断 → 原声上传','候选人声不直接打断；发送前核对 token，\n排队增强帧失效后改发对应原声，不丢人声。','green',19)
box(p,812,500,724,155,'现场难点仍然存在','机载麦克风对朝向敏感；风扇、电机、自振、\n背景人声与混响，不能用 AEC 一项全部解决。','orange',19)
text(p,70,700,1460,80,'后续探索：头部环形麦克风阵列 → 波束形成＋声源方向估计；尚未部署。\n“原声”仅指 SDK PCM，不保证未经固件处理；声源方向也不等于地图中的人员位置。',16,'muted')
# 5
p=base(5,'LLM 动作协议｜选择动作与引用原文，不输出电机命令','真实生产输入：固定可见 prompt＋后台注册表，user 消息为当前文本片段。','来源：GuideBot/actions/semantic.py::instructions / next_chunk / validate_output；semantic_planner.py；GuideBot/actions/prompts/prompt.md。')
box(p,64,260,650,260,'DeepSeek 实际收到什么','• 完整输出规则与示例（可见 prompt）\n• 动作 ID、语义描述、关键帧数量\n• 入口／核心／保持最短时长\n• 当前原文片段：按标点切分，至少 10 字母／数字','blue',20)
text(p,83,550,610,115,'当前调用不额外传 playback_elapsed_s、\n关节角或完整轨迹点，也不附独立历史消息。\n只有注册表在后台拼接。',16,'muted')
arrow(p,730,390,795,390)
box(p,815,260,721,400,'当前 frame + quote 输出协议','','green',20)
protocol='{"actions": [{\n  "action": "R_Draw_In_Hold",\n  "keyframes": [{\n    "frame": 1,\n    "quote": {"text": "我的动作", "occurrence": 1}\n  }],\n  "hold_s": 0\n}]}'
text(p,841,330,665,290,protocol,17,'ink')
box(p,64,705,1472,87,'frame：真实录制帧号；quote：原文第 occurrence 次引用；本地才绑定时间戳。','','blue',18)
# 6
p=base(6,'流式并行｜音频先行，动作对象完整后再入队','完整动作对象到达 ≠ 首 token；本地调度器对“是否执行”作最终决定。','来源：GuideBot/actions/semantic_planner.py、streaming.py、service.py；音频起播不等待规划或对齐。')
lanes=[('音频',285,[('首包接收',260,155),('提交播放',465,290),('持续播放 → 播完',805,610)]),('DeepSeek',405,[('文本请求',260,155),('SSE 生成',465,290),('完整对象 → 校验入队',805,610)]),('时间戳',525,[('波形＋文本',260,155),('GPU 标点窗计算',465,290),('持续更新字级锚点',805,610)]),('本地执行',645,[('接收候选',260,155),('锚点匹配＋时间准入',465,290),('冲突顺延 → 执行／跳过',805,610)])]
for label,y,blocks in lanes:
 text(p,70,y+25,175,45,label,16,'blue',True)
 for j,(t,x,w) in enumerate(blocks):
  box(p,x,y,w,88,t,'','green' if label=='音频' else 'blue',14 if j==0 else 16)
  if j<2:arrow(p,x+w+6,y+45,blocks[j+1][1]-8,y+45)
text(p,260,760,1150,45,'流程示意，无比例时间轴；暂停、结束与旧会话隔离贯穿各泳道。',15,'muted')
# 7
p=base(7,'典型时间轴｜326 ms 的首批可用，不是 181 ms 的单次计算','音频起播中位数 482 ms；DeepSeek 首完整对象约需 990 ms，音频不必等待它。','来源：foxy-d0x5sumu；20 请求／108 更新／3 轮首次事件。统计驱动示例，非历史逐毫秒记录或稳定性保证。')
heads=['指标','n','中位数','平均值','最小～最大（秒）'];rows=[['DeepSeek 整批耗时','20','1.0601','1.0717','0.6637～1.4426'],['DeepSeek 首完整动作','20','0.9902','1.0108','0.6625～1.3479'],['单次时间戳计算','108','0.1813','0.1916','0.1212～0.3302'],['首包→首次播放','3','0.4823','0.4331','0.2518～0.5651'],['首包→首批时间戳','3','0.3256','0.3288','0.3128～0.3480'],['首包→规划启动','3','0.0498','−0.0074','−0.1283～0.0564']]
widths=[430,85,170,170,425];x0=85;y0=250
for ri,row in enumerate([heads]+rows):
 x=x0
 for ci,val in enumerate(row):
  shape(p,x,y0+ri*43,widths[ci]-2,41,'light' if ri==0 else 'gray');text(p,x+10,y0+ri*43+7,widths[ci]-20,34,val,14,'blue' if ri==0 else 'ink',ri==0);x+=widths[ci]
# Editable proportional four-lane example, t0 = first packet.
x0=330;scale=150
for t in range(8):
 xx=x0+t*scale;line(p,xx,583,xx,770);text(p,xx-16,555,56,27,str(t)+'s',11,'muted')
def bar(y,a,b,label,tone):
 shape(p,x0+a*scale,y,max((b-a)*scale,8),27,'glight' if tone=='green' else 'light');text(p,x0+a*scale+3,y+2,max((b-a)*scale,8),26,label,10,tone,True)
for y,l in [(592,'音频'),(635,'DeepSeek'),(678,'时间戳'),(721,'本地执行')]:text(p,90,y,220,30,l,13,'ink',True)
bar(592,.4823,7.1423,'起播 0.482 → 播放 6.66 秒','green')
bar(635,.0498,1.1099,'Q1','blue');bar(635,1.1099,2.17,'Q2','blue')
shape(p,x0+1.0400*scale-4,633,9,30,'orange');text(p,x0+1.0400*scale+10,617,340,25,'首完整对象 1.040 s（示例）',10,'orange',True)
bar(678,.1443,.3256,'','green');text(p,x0+55,674,440,35,'首批可用 0.326；计算 0.181 s',12,'green')
bar(721,1.14,2.591,'A1','blue');bar(721,2.691,3.891,'A2 顺延','blue')
text(p,86,776,1450,42,'示例：Q1 首对象约 1.040 s；A1 入口 1 s＋核心 0.451 s；A2 保持 0.2 s。0.1 s 提交／余量为示例参数。',10,'muted')
# 8
p=base(8,'本地执行器｜收到规划后，如何顺延并执行','例：原词已经错过、前一动作尚未结束 → 同句宽限 → 保留完整入口，串行执行。','机制示意，非实测耗时；0 秒＝本句首次播放。依据：gesture/timing.py、scheduler.py；执行状态可能为 estimated。')
text(p,70,243,1465,44,'播报：“我是 GuideBot，香洲创港中心的导览助手。”',22,'ink',True)
text(p,73,292,1450,35,'收到规划：R_Center_Present  /  frame 0  /  quote“香洲创港中心”  /  hold_s = 0.2',14,'muted')
x0=330;scale=230
for t in range(6):
 xx=x0+t*scale;line(p,xx,365,xx,670);text(p,xx-12,337,65,28,str(t)+' s',12,'muted')
def execbar(y,a,b,label,fill='light',color='blue',fs=13):
 shape(p,x0+a*scale,y,(b-a)*scale,36,fill);text(p,x0+a*scale+7,y+6,(b-a)*scale-9,30,label,fs,color,True)
for y,label,desc in [(386,'语音与锚点','句子持续至 4.5 s'),(459,'收到与解析','先校验动作，再绑定原文'),(532,'原计划／占用','未空闲时不能开始新动作'),(605,'顺延后执行','SDK 启动前再次检查')]:
 text(p,70,y,245,34,label,17,'ink',True);text(p,70,y+35,245,32,desc,11,'muted')
execbar(386,0,4.5,'我是 GuideBot，香洲创港中心的导览助手。','glight','green',15)
line(p,x0+1.0*scale,379,x0+1.0*scale,430,'orange',40);text(p,x0+1.0*scale+8,422,370,26,'原目标帧：1.0 s 的“香洲…”',11,'orange',True)
execbar(459,1.2,2.0,'校验 → 绑定 → 准入','light','blue',11)
line(p,x0+1.2*scale,453,x0+1.2*scale,503,'blue',40);text(p,x0+1.2*scale+8,492,490,28,'1.2 s 收到完整对象（此条宽度仅示意处理顺序）',10,'muted')
execbar(532,0,2.0,'前一动作占用双臂至 2.0 s','gray','muted',13)
execbar(532,2.0,2.1,'','olight','orange')
text(p,x0+2.1*scale+10,534,610,43,'原计划：0.0 s 开始 → 1.0 s 到位；已错过',12,'orange',True)
execbar(605,2.1,3.1,'入口过渡 1.0 s','light','blue',14)
execbar(605,3.1,3.3,'','glight','green')
line(p,x0+3.1*scale,598,x0+3.1*scale,650,'green',45)
text(p,x0+3.35*scale,595,390,65,'3.1 s 到位，保持 0.2 s\n3.3 s 指令轨迹结束（估计）',12,'green',True)
text(p,x0+2.0*scale-130,651,500,30,'2.0 s 提交 → 2.1 s 开始（含 0.1 s 余量）',11,'blue',True)
box(p,64,708,470,92,'① 迟到不等于拒绝','仍在同一句内，尝试整体顺延。','blue',17)
box(p,565,708,470,92,'② 顺延不等于词级对齐','重点帧从 1.0 s 移到 3.1 s。','orange',17)
box(p,1066,708,470,92,'③ 完成不等于实测到位','播完／确认打断仍会取消并静息。','green',17)
# 9
p=base(9,'导航进展｜真实传感器验证，不等于真机自主行走','已完成部分软件与真实数据验证；G1 真机自主运动及动态避障闭环尚未验收。','来源：test/docs/autonomous-navigation.md；GuideBot/navigation/config/hardware.yaml（confirmed:false）；导航软件验收记录。')
box(p,64,265,665,395,'已完成：数据与软件测试','• 真机 Mid-360／IMU／dog_odom 录制回放\n• 地图、定位与 RViz 浏览器可视化\n• Foxy Nav2 合成场景绕墙与短目标\n• 目标取消、近障停止、点云过期停止\n• watchdog 与受控速度桥逻辑测试','green',20)
box(p,900,265,636,395,'真机出口：当前关闭','尚未确认：\n雷达到机身外参／腰参考姿态／占地\n\n尚未验收：\n真机 SDK 速度输出、动态绕障、人员定位','orange',20)
arrow(p,745,450,881,450,'orange');text(p,744,355,145,75,'安全门槛\n待核对',16,'orange',True,align=True)
box(p,64,705,1472,86,'导航目前保留独立实验入口；生产 Tour 默认人工到点确认。','','blue',19)
# 10
p=base(10,'导览整合｜状态机已有实现，自动导航尚未接通','已具备讲解—插话—回复—续讲；导航适配接口存在，不代表自动导览已上线。','来源：GuideBot/task/guide/controller.py、session.py；GuideBot/navigation/nav2.py。RESUMING／ARRIVED 不是独立现有状态。')
box(p,64,260,350,130,'READY','开始后进入讲解','blue',21);arrow(p,425,326,478,326)
box(p,490,260,390,130,'NARRATING','分片讲解／播完推进','green',21);arrow(p,890,326,944,326)
box(p,956,260,580,130,'NAVIGATING','状态已实现；当前人工 arrived 事件','orange',20)
arrow(p,1240,405,1240,455,'orange');text(p,950,466,590,64,'有效 arrived → 下一点 NARRATING\n生产 Nav2 自动到达回调仍待整合',17,'orange',True)
box(p,64,464,790,175,'并行 interaction 状态','LISTENING → INTERRUPT_PENDING → ANSWERING\n仅云端确认打断；回复完成且音频播完后恢复讲解。','green',20)
box(p,64,675,790,115,'异常与操作状态','PAUSED / FAULT / STOPPED / COMPLETED','blue',18)
box(p,900,595,636,195,'配置与失败隔离','Conversation / Tour prompt 分离\n讲解点、知识库、动作配置分别管理\nnavigation_failed → PAUSED，不让语音失控','blue',18)
# 11
p=base(11,'下一阶段｜按可验收的交付推进四条主线','优先补齐现场可靠性、硬件状态反馈与导航标定，再验收自动导览闭环。','优先级方案，非已实现功能；每一步均需独立记录软件证据与真机验收结果。')
plans=[(64,265,'A  语音链路','验证扬声器回声与双讲人声保真\n评估头部阵列、机械隔振与噪声\n验收：现场问题不重问，多轮稳定','green'),(812,265,'B  动作系统','规范动作库与解析；追踪规划异常\n定位 ROS 等待超时，补实测完成反馈\n验收：准入／取消／顺延可复现','blue'),(64,525,'C  导航系统','确认外参、腰姿态和机身占地\n门槛完成后开放速度出口，验收绕障\n验收：真机目标到达与故障停车','orange'),(812,525,'D  导览服务','接入导航任务、到达与失败回调\n串联讲解、插话、恢复与下一点\n验收：自动到点讲解的完整闭环','blue')]
for x,y,t,b,c in plans:box(p,x,y,724,225,t,b,c,22)
# add per-slide provenance and comprehensive notes
extra_notes={3:'真实节点/接口：session_manager /guidebot/session/control；conversation 发布 /guidebot/conversation/input；gesture ActionClient → motion ActionServer /guidebot/motion/execute_gesture。Host bridge 指同机进程与原生宿主 IPC，不指未经核实的远程 PC 通信。',5:'注册表当前只拼接 id、description、execution_timing(transition_s/minimum_core_s/minimum_hold_s)、keyframe_count；并非完整姿态数组或录制轨迹点。固定 instruct 每次 API 请求以 system message 发送，user 为纯文本。',7:'样本来源：/home/fk/.local/state/guidebot/ros2/foxy-d0x5sumu/session/events.jsonl。DeepSeek 请求 n=20，时间戳更新 n=108，首次事件 n=3。独立指标中位数组合仅作统计驱动示例，不是某条真实端到端时延。DeepSeek 首对象 0.9902 是相对请求开始，示例相对首包=0.0498+0.9902≈1.0400。负规划启动均值表示文本早于首包音频。时间戳标点窗从前个确认标点前末字 end 推进；0.5 秒是检查步长而非窗口长度或每字就绪保证。句子和我/香位置来自首轮对齐，6.66 秒音频；第二句结束6.20秒是原HTML展示占位。本页未画该占位字级端点。A2在A1截止余量后启动，原生安全检查未模拟。',8:'最近会话31候选/24成功估计回执：2/2、16/9、13/13；3超句子宽限，4确认打断取消。前次出现Invalid Planner semantic stream与ROS等待超时，不能声称已修复。0.3rad为sequence_library.hpp当前启动偏差门限。',10:'phase: READY,NARRATING,NAVIGATING,PAUSED,FAULT,STOPPED,COMPLETED；interaction: LISTENING,INTERRUPT_PENDING,ANSWERING。导航失败进入PAUSED；arrived事件要求匹配task_id和point_id。恢复讲解从当前分片重播，不宣称采样级断点续播。'}
for n,note in extra_notes.items():
 pp=pages.getByIndex(n-1)
 for j in range(pp.getNotesPage().getCount()):
  sh=pp.getNotesPage().getByIndex(j)
  if sh.supportsService('com.sun.star.presentation.NotesShape'):sh.String+='\n\n'+note
ppt=OUT/'GuideBot_G1_阶段进展_20261130.pptx';pdf=OUT/'GuideBot_G1_阶段进展_20261130.pdf'
doc.storeAsURL(uno.systemPathToFileUrl(str(ppt)),(prop('FilterName','Impress MS PowerPoint 2007 XML'),))
doc.storeToURL(uno.systemPathToFileUrl(str(pdf)),(prop('FilterName','impress_pdf_Export'),))
print('PPTX:',ppt);print('PDF:',pdf);print('Slides:',pages.getCount());doc.close(True)
