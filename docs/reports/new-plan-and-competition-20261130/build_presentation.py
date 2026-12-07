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
 text(p,64,840,1375,40,source,9,'muted');text(p,1450,839,86,35,f'{num:02d} / 02',11,'muted',align=True)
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

# 1 — proposal, not an implemented behavior or measured trace.
p=base(1,'新的动作规划设想｜让迟到留在本窗口','LLM 选表达意图；本地选可执行版本。窗口内消化迟到，保护后续重点，不连续推迟。','待实施设想；时间与句子分段均为示意，非实测或当前执行规则。短版需独立批准，不能任意加速原轨迹。')
text(p,70,242,1460,45,'示例：“我是导览助手，下面介绍园区的三个特点，最后为您说明参观路线。”',20,'ink',True)
text(p,72,286,1450,34,'假设 A 意图在 1.0 s 返回；长版需 3.0 s，短版需 1.3 s（含 1.0 s 入口＋0.3 s 核心）。',14,'muted')
x0=300;scale=140
for t in range(9):
 xx=x0+t*scale;line(p,xx,357,xx,622);text(p,xx-13,326,70,28,str(t)+' s',12,'muted')
for t in [2.8,5.6,8.4]:line(p,x0+t*scale,354,x0+t*scale,624,'blue',35)
text(p,69,372,215,55,'语音／独立窗口',17,'ink',True)
text(p,69,455,215,55,'现方案风险示意',17,'orange',True)
text(p,69,548,215,55,'新方案目标',17,'green',True)
def timebar(y,a,b,label,fill='light',color='blue',font=14):
 shape(p,x0+a*scale,y,(b-a)*scale,43,fill);text(p,x0+a*scale+8,y+8,(b-a)*scale-15,35,label,font,color,True)
for a,b,l in [(0,2.8,'W1 自我介绍'),(2.8,5.6,'W2 三个特点'),(5.6,8.4,'W3 参观路线')]:timebar(370,a,b,l,'light','blue')
for a,b,l in [(1.1,4.1,'A 长版'),(4.2,6.6,'B 被推迟'),(6.7,8.3,'C 又被推迟')]:timebar(453,a,b,l,'olight','orange')
line(p,x0+1.0*scale,426,x0+1.0*scale,502,'orange',40);text(p,x0+1.0*scale-15,418,315,27,'1.0 s 收到 A 意图',11,'orange',True)
for a,b,l in [(1.1,2.4,'A 短版'),(3.0,5.4,'B 原窗口执行'),(5.8,7.4,'C 原窗口执行')]:timebar(548,a,b,l,'glight','green')
text(p,x0+1.1*scale-12,597,430,29,'W1 放不下长版 → 本地选已批准短版',11,'green',True)
text(p,x0+4.0*scale,597,610,29,'W2、W3 的机会保留，不跟着 A 后移',11,'green',True)
box(p,64,654,470,145,'① 模型：意图＋原文锚点','自指／展示／列举／韵律；\n本地选择具体动作与重点帧。','blue',18)
box(p,565,654,470,145,'② 本地：按真实时长选型','完整入口＋核心＋余量放得下才执行；\n长版不行选短版，仍不行则跳过。','green',18)
box(p,1066,654,470,145,'③ 预算：窗口间不欠动作','保持可让位，核心不截断；\n不侵占下一窗口，音频始终不等待。','orange',18)
# 2 — competition requirements supplied by user.
p=base(2,'比赛要求｜三项任务与各自交互方式','任务一：半双工咨询；任务二：带唤醒词打断与续讲；任务三：电梯召唤，无时间限制。','来源：用户提供的比赛要求整理。此页是任务目标，不是已实现能力清单；任务三感知与按键方案待确认。')
cols=[64,565,1066]
for x in cols:shape(p,x,255,470,545,'gray')
for x,k,t in [(64,'任务一','大厅咨询问答与接待'),(565,'任务二','点位讲解与插话续讲'),(1066,'任务三','到电梯处按键召唤')]:
 text(p,x+20,274,430,36,k,15,'blue',True);text(p,x+20,317,430,70,t,21,'ink',True)
text(p,84,396,430,35,'要求',16,'blue',True)
bullet(p,84,440,425,['半双工：不打断播报','基于信息库回答','嘈杂环境干扰、多语言'],16,44)
text(p,585,396,430,35,'要求',16,'blue',True)
bullet(p,585,440,425,['带唤醒词的打断','点位导航与讲解','打断问答后自然续讲'],16,44)
text(p,1086,396,430,35,'要求',16,'blue',True)
bullet(p,1086,440,425,['到电梯位置按键召唤','无时间限制','视觉识别＋按键控制？'],16,44)
for x in cols:text(p,x+20,591,430,35,'流程',16,'blue',True)
text(p,84,636,430,138,'接待位识别唤醒词 → 引导录音\n↓\n走到任务点 → 开始对话',16,'ink')
text(p,585,636,430,138,'导航到指定点 → 播放录音\n↓ 带唤醒词插话 → 回答\n自然续讲 → 下一点',16,'ink')
text(p,1086,636,430,138,'导航到电梯点位\n↓\n视觉识别？ → 控制按键？',16,'orange')
ppt=OUT/'GuideBot_新方案与比赛要求_20261130.pptx';pdf=OUT/'GuideBot_新方案与比赛要求_20261130.pdf'
doc.storeAsURL(uno.systemPathToFileUrl(str(ppt)),(prop('FilterName','Impress MS PowerPoint 2007 XML'),))
doc.storeToURL(uno.systemPathToFileUrl(str(pdf)),(prop('FilterName','impress_pdf_Export'),))
print('PPTX:',ppt);print('PDF:',pdf);print('Slides:',pages.getCount());doc.close(True)
