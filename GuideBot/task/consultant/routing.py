"""Conservative fact and location routing for finalized consultant turns."""
import asyncio
from functools import partial
import re
import time


PARK_ADDRESS = '珠海市香洲区卫康路199号'
LOCAL_ALIASES = {'珠海市': '珠海', '珠海': '珠海', '香洲区': '珠海香洲区',
                 '南屏镇': '珠海南屏镇', '南屏科技工业园': '南屏科技工业园',
                 '香洲创港中心': '香洲创港中心'}
NEARBY_CATEGORIES = ("餐厅", "饭店", "酒店", "银行", "便利店")
FAQ = {
    'services': '香企驿站是企业服务中心，提供企业全生命周期服务。',
    'registration': '香企驿站的初创期服务覆盖注册登记和政策咨询。',
    'financing': '香企驿站的成长期服务包括融资对接和人才招聘。',
    'channel': '可以到香企驿站，也就是园区企业服务中心，咨询办理。',
    'dining': '园区两大产业邻里中心包含餐饮配套。',
    'hotels': '知识库列有四星级城际连锁酒店和全季商务酒店。',
    'apartments': '园区配置2200套人才公寓，包含保障性住房和酒店式服务人才公寓等。',
}


class ConsultantRouter:
    def __init__(self, *, public_search=True, live_queries=None, parallel_search=None):
        self.parallel_search = parallel_search
        self.public_search = public_search
        self.live_queries = live_queries
        self.enterprise_context = False
        self.pending_registration = False

    def classify(self, text):
        pending_registration = self.pending_registration
        self.pending_registration = False
        previous_enterprise = self.enterprise_context
        self.enterprise_context = False
        if pending_registration and re.fullmatch(r'(?:是的?|对的?|没错|就是|对啊|嗯|要问注册登记)[。！？!?，,\s]*', text):
            self.enterprise_context = True
            return 'KB_DIRECT', FAQ['channel']
        if previous_enterprise and re.fullmatch(
            r'那[^。！？!?]*(?:哪里|哪儿|那里|那儿|在哪)[^。！？!?]*(?:办酒|办酒席)[吗呢。！？!?\s]*', text
        ) and '酒席' not in text:
            self.pending_registration = True
            return 'fallback', '先询问「您是想问注册登记去哪里办理吗？」等访客确认。'
        weather = re.search(r'天气|下雨|降雨|气温|weather|rain', text, re.I)
        if weather:
            if '珠海' in text and '乌海' in text and re.search(r'还是|或者|不确定', text):
                return 'PUBLIC_SEARCH', None
            local = next((canonical for alias, canonical in LOCAL_ALIASES.items() if alias in text), None)
            implicit = re.fullmatch(r'(?:请问)?(?:这里|这边|附近|本地)?(?:今天|明天|后天|现在|下午|晚上|上午|一会儿)*(?:会不会|会|有|有没有|是否)?(?:下雨|降雨|天气怎么样|天气如何)[吗么呢？?。\s]*', text)
            if implicit:
                return 'PUBLIC_SEARCH', '按珠海查询当轮所问天气。'
            return 'PUBLIC_SEARCH', '严格保留访客指定地点和日期。' + ('园区所在地区是' + local + '。' if local else '')
        if re.fullmatch(r'(香洲创港中心|香企驿站)位于\1[。？?\s]*', text):
            return None, '这段转写只有重复地点，无法确定访客要问的事实。请访客简短重说。'
        category = next((name for name in NEARBY_CATEGORIES if name in text), None)
        if category and re.search(r'附近|周边|旁边', text):
            park_anchor = re.search(r'香洲创港中心(?:的)?(?:附近|周边|旁边)|(?:园区|这里|这儿|这)(?:的)?(?:附近|周边|旁边)', text)
            bare = re.match(r'^(?:请问|给我推荐一下|推荐一下|推荐|请帮我查一下|请帮我查|查一下)?[，,\s]*(?:附近|周边)', text)
            other_location = re.search(r'附近(?:的)?(?:在|位于)|\d+\s*(?:公里|千米|米)|(?:附近|周边|旁边).*(?:酒店|机场|车站)(?:附近|周边|旁边)', text)
            local_reference = re.fullmatch(
                r'(?:附近|周边)(?:有|有哪些|有没有|有什么|推荐|的|比较好的)*'
                + re.escape(category) + r'(?:吗|么|呢)?[？?。！!\s]*',
                text[bare.end() - 2:] if bare else '',
            )
            if (park_anchor or local_reference) and not other_location:
                return 'LOCAL_POI', '以珠海市香洲区南屏科技工业园的香洲创港中心为地标，查找访客所问的具体商户或营业事实。'
            return 'PUBLIC_SEARCH', '保留访客指定的地标和距离范围。'
        enterprise = bool(re.search(r'香企驿站|企业服务中心|enterprise service cent(?:er|re)', text, re.I))
        followup = previous_enterprise and bool(re.match(r'^(?:那|那里|这个|还有|where\b|what about\b)', text, re.I))
        context = enterprise or followup or bool(re.search(r'初创企业.*(?:服务|注册)', text))
        self.enterprise_context = context
        if re.search(r'(?:现在|目前|实时).*(?:可租|出租|空置|能租|房源)|(?:会议室|窗口).*(?:空闲|开放|有人)', text):
            return 'INTERNAL_UNKNOWN', '请说明缺少实时园区资料，并引导向对应园区工作人员核实。'
        if (enterprise or followup) and re.search(r'几楼|楼层|哪层|which floor', text, re.I):
            return 'INTERNAL_UNKNOWN', '现有资料缺少香企驿站的具体楼层，请访客向大厅工作人员核实。'
        if context and re.search(r'具体位置|在哪[里儿]|怎么走|哪个窗口|窗口编号|几点|营业|开放时间|收费|多久|材料|条件|当场办结', text) and not re.search(r'哪里办|在哪办', text):
            return 'INTERNAL_UNKNOWN', '说明资料未覆盖所问的具体办事信息，向香企驿站核实。'
        if context:
            if re.search(r'哪里办|在哪办|where.*(?:apply|register)', text, re.I):
                return 'KB_DIRECT', FAQ['channel']
            if re.search(r'融资|financ', text, re.I):
                return 'KB_DIRECT', FAQ['financing']
            if re.search(r'注册|登记|初创.*服务|registr', text, re.I):
                return 'KB_DIRECT', FAQ['registration']
            if re.search(r'做什么|干什么|什么服务|什么功能|主要工作|介绍|introduce|about|what', text, re.I):
                return 'KB_DIRECT', FAQ['services']
        if re.search(r'园区.*餐饮配套', text) and not re.search(r'店名|哪[几家]|位置|楼层|营业|几点', text):
            return 'KB_DIRECT', FAQ['dining']
        if re.search(r'园区.*酒店', text) and re.search(r'哪些|叫什么|几家|名称', text) and not re.search(r'位置|楼层|营业|几点|多少[钱元]', text):
            return 'KB_DIRECT', FAQ['hotels']
        if re.search(r'人才公寓', text) and re.search(r'介绍|几多套|多少套|有几套', text):
            return 'KB_DIRECT', FAQ['apartments']
        if re.search(r'(?:什么是|是什么意思|定义|what (?:is|are)).*(?:独角兽企业|专精特新小巨人|unicorn)|(?:独角兽企业|专精特新小巨人)是什么意思', text, re.I):
            return 'GENERAL', '直接解释访客所问的通用概念。'
        if re.search(r'园区|香洲创港中心', text) and re.search(r'几楼|楼层|实时空闲|几点营业', text):
            return 'INTERNAL_UNKNOWN', '仅在园区资料明确覆盖所问事实时回答，否则请访客向现场工作人员核实。'
        if re.search(r'政策|截止|路况|营业时间|附近|周边|旁边|走路能到|離呢度近|附近有冇|\b(?:nearby|nearest|near me|around here|within walking distance)\b|(?:驾车|开车).*(?:多久|多长时间)', text, re.I):
            return 'PUBLIC_SEARCH', '查找访客所问的具体公开事实，按原范围回答。'
        return None, None

    async def prepare(self, transcript):
        route, fact = self.classify(transcript)
        if (self.parallel_search and self.public_search and fact
                and route in ('PUBLIC_SEARCH', 'LOCAL_POI')):
            return await self.parallel_search.prepare(transcript)
        details = {'route': route or 'fallback', 'coverage': 'UNKNOWN', 'search_requested': False}
        if self.live_queries is not None and route != 'INTERNAL_UNKNOWN':
            started = time.monotonic()
            try:
                query = partial(self.live_queries.lookup, transcript, route)
                result = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(None, query), 4)
            except Exception as error:
                details['lookup_error'] = type(error).__name__
            else:
                if result is not None:
                    source, fact = result
                    details.update(coverage='DIRECT', source=source,
                                   lookup_ms=round((time.monotonic()-started)*1000))
                    return details, fact

        if route in ('KB_DIRECT', 'GENERAL'):
            details['coverage'] = 'DIRECT'
        elif route == 'INTERNAL_UNKNOWN':
            details['coverage'] = 'MISSING'
        elif route in ('PUBLIC_SEARCH', 'LOCAL_POI'):
            if fact is None:
                details.update(coverage='CONFLICTING', location_confirmation=True)
                fact = '先询问访客指的是广东珠海还是内蒙古乌海，等确认后再查。'
            else:
                details.update(coverage='MISSING', search_requested=self.public_search)
                missing = ('具体周边商户或所问的商户信息' if route == 'LOCAL_POI' else '访客所问的公开信息')
                fallback = '明确说明暂时无法确认' + missing + '，不建议其他查询渠道。'
                if self.public_search:
                    fact += ('先尝试本会话原生联网搜索。只有来源支持所问对象、地理范围、日期和具体事实时，才给出结论。'
                             '只确认部分时，回答有依据的部分，并说明其余缺项。没有直接依据时，' + fallback)
                else:
                    fact = fallback
        return details, fact
