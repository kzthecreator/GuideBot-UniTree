import unittest
from unittest.mock import patch

from GuideBot.task.consultant.parallel_search import ParallelSearch, find_nearby
from GuideBot.task.consultant.routing import ConsultantRouter


class ConsultantRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_search_keeps_map_evidence_on_web_failure(self):
        search = ParallelSearch(url='wss://example.invalid', secret='')
        router = ConsultantRouter(parallel_search=search)
        result = dict(tool='find_nearby', arguments={'keyword': '药店'},
                      result=dict(radius_m=1500, candidates=[]))
        with patch.object(search, 'chat', side_effect=ValueError), \
                patch.object(search, 'amap_lookup', return_value=result) as lookup:
            for text in ('附近有药店吗？走路能到的那种。', '这里附近有什么好吃的？推荐一家。',
                         'Is there a pharmacy nearby?', '附近有餐厅吗？'):
                details, answer = await router.prepare(text)
                self.assertEqual(details['web_error'], 'ValueError')
                self.assertEqual(details['poi_count'], 0)
                self.assertIn('暂未查到', answer)
            await router.prepare('园区食堂在几楼？')
            await router.prepare('珠海还是乌海的天气？')
            await ConsultantRouter(public_search=False, parallel_search=search).prepare('附近有药店吗？')
            self.assertEqual(lookup.call_count, 4)

    @patch('GuideBot.task.consultant.parallel_search.amap_key', return_value='test')
    @patch('GuideBot.task.consultant.parallel_search.geocode',
           return_value=dict(location='1,2', formatted_address='test'))
    @patch('GuideBot.task.consultant.parallel_search.LiveQueries._map', return_value={'pois': []})
    def test_map_radius(self, lookup, *_):
        for requested, expected in ((0, [1500, 50000]), (None, [1500, 50000]),
                                    (1500, [1500]), (3000, [3000])):
            lookup.reset_mock()
            result = find_nearby('test', '餐厅', requested)
            self.assertEqual([c.kwargs['radius'] for c in lookup.call_args_list], expected)
            self.assertEqual(result['radius_m'], expected[-1])
        hit = {'pois': [{'name': '游戏店', 'distance': '1600', 'type': '娱乐场所'},
                        {'name': '远', 'distance': '4000', 'type': '电影院'},
                        {'name': '近', 'distance': '1800', 'type': '电影院'}]}
        lookup.side_effect = [{'pois': []}, hit]
        result = find_nearby('test', '电影院')
        self.assertEqual([p['name'] for p in result['candidates']], ['近', '远'])
        self.assertEqual(result['candidates'][0]['straight_line_m'], 1800)
        lookup.side_effect = [{'pois': [{'name': 'test', 'distance': '800'}]}]
        self.assertEqual(find_nearby('test', '餐厅')['searched_radii_m'], [1500])
        lookup.reset_mock()
        lookup.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            find_nearby('test', '餐厅')
        lookup.assert_called_once()

    async def test_acceptance_questions(self):
        router = ConsultantRouter()
        for question, expected in [
            ('香企驿站主要做什么？', 'KB_DIRECT'),
            ('初创企业可以获得什么服务？', 'KB_DIRECT'),
            ('那去哪里办？', 'KB_DIRECT'),
            ('那还有融资服务吗？', 'KB_DIRECT'),
            ('什么是独角兽企业？', 'GENERAL'),
            ('什么是专精特新小巨人？', 'GENERAL'),
            ('珠海今天会下雨吗？', 'PUBLIC_SEARCH'),
            ('乌海今天会下雨吗？', 'PUBLIC_SEARCH'),
            ('香洲创港中心附近有哪些餐厅？', 'LOCAL_POI'),
            ('附近有没有便利店？', 'LOCAL_POI'),
            ('香企驿站具体在几楼？', 'INTERNAL_UNKNOWN'),
            ('现在有哪些办公室可以出租？', 'INTERNAL_UNKNOWN'),
            ('Can you introduce the park?', 'fallback'),
            ('用粤语介绍一下人才公寓', 'KB_DIRECT'),
            ('你可以说英文吗？', 'fallback'),
            ('附近深圳机场有没有餐厅？', 'PUBLIC_SEARCH'),
            ('园区有餐饮配套吗？', 'KB_DIRECT'),
            ('园区有哪些酒店？', 'KB_DIRECT'),
        ]:
            with self.subTest(question=question):
                details, _ = await router.prepare(question)
                self.assertEqual(details['route'], expected)

    async def test_weather_preserves_explicit_city(self):
        router = ConsultantRouter()
        details, instructions = await router.prepare('乌海今天会下雨吗？')
        self.assertTrue(details['search_requested'])
        self.assertIn('严格保留访客指定地点', instructions)
        details, instructions = await router.prepare('今天会下雨吗？')
        self.assertIn('按珠海查询', instructions)
        details, _ = await router.prepare('不确定是查珠海还是乌海天气')
        self.assertEqual(details['coverage'], 'CONFLICTING')
        self.assertFalse(details['search_requested'])

    async def test_nearby_uses_native_search_with_evidence_requirements(self):
        details, instructions = await ConsultantRouter().prepare('附近有哪些餐厅？')
        self.assertEqual(details['route'], 'LOCAL_POI')
        self.assertEqual(details['coverage'], 'MISSING')
        self.assertTrue(details['search_requested'])
        self.assertIn('香洲创港中心为地标', instructions)
        self.assertIn('原生联网搜索', instructions)
        self.assertIn('有依据的部分', instructions)
        self.assertIn('暂时无法确认', instructions)

    async def test_search_disabled_has_explicit_fallback(self):
        details, instructions = await ConsultantRouter(public_search=False).prepare('附近有没有便利店？')
        self.assertFalse(details['search_requested'])
        self.assertIn('暂时无法确认具体周边商户', instructions)

    async def test_registration_followup_confirmation(self):
        router = ConsultantRouter()
        await router.prepare('香企驿站能帮初创企业办注册登记吗？')
        details, instructions = await router.prepare('那我公司刚成立，去那里能办酒？')
        self.assertFalse(details['search_requested'])
        self.assertIn('想问注册登记去哪里办理吗', instructions)
        details, instructions = await router.prepare('对。')
        self.assertEqual(details['coverage'], 'DIRECT')
        self.assertIn('香企驿站', instructions)

    async def test_repeated_location_does_not_imply_merchant_intent(self):
        details, instructions = await ConsultantRouter().prepare('香洲创港中心位于香洲创港中心。')
        self.assertFalse(details['search_requested'])
        self.assertIn('重说', instructions)
