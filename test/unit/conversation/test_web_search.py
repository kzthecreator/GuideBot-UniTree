import asyncio,json,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from GuideBot.conversation.providers.stepfun.search import search
from GuideBot.conversation.providers.stepfun.session import StepFunDialogue

class SearchTests(unittest.TestCase):
    def test_search_limits_results_and_redacts_transport_errors(self):
        response=Mock(status_code=200)
        response.json.return_value={'results':[dict(url='https://official.example',title='珠海公告',content='x'*9000,snippet='y'*3000)]*5}
        with patch('GuideBot.conversation.providers.stepfun.search.requests.post',return_value=response) as post:
            r=search('private-key','珠海政策')
            self.assertTrue(r['ok']);self.assertEqual(len(r['results']),3)
            self.assertEqual(len(r['results'][0]['content']),4000)
            self.assertEqual(len(r['results'][0]['snippet']),2000)
            self.assertNotIn('private-key',json.dumps(r))
            self.assertEqual(post.call_args.kwargs['json'],dict(query='珠海政策',n=3))
        import requests
        with patch('GuideBot.conversation.providers.stepfun.search.requests.post',side_effect=requests.RequestException('private-key')):
            self.assertEqual(search('private-key','天气'),dict(ok=False,error='search_request_failed'))

    def test_bad_queries_and_http_failures_are_not_success(self):
        with patch('GuideBot.conversation.providers.stepfun.search.requests.post',return_value=Mock(status_code=403)) as p:
            self.assertFalse(search('dummy','')['ok']);p.assert_not_called()
            self.assertEqual(search('dummy','天气'),dict(ok=False,error='search_http_403'))

    def test_tool_call_runs_once_then_waits_for_answer_after_tool_output(self):
        async def run():
            events=asyncio.Queue();sent=[];queries=[];traces=[]
            call=dict(type='function_call',name='web_search',call_id='c1',arguments=json.dumps({'query':'珠海天气'}))
            for e in [dict(type='response.created',response={'id':'pre'}),
                      dict(type='response.function_call_arguments.done',**{k:v for k,v in call.items() if k!='type'}),
                      dict(type='response.output_item.done',item=call),
                      dict(type='response.done',response={'id':'pre','status':'completed'}),
                      dict(type='response.created',response={'id':'answer'}),
                      dict(type='response.audio_transcript.done',transcript='依据官方资料回答'),
                      dict(type='response.done',response={'id':'answer','status':'completed'})]:events.put_nowait(json.dumps(e))
            async def send(s):sent.append(json.loads(s))
            async def query(q):queries.append(q);return dict(ok=True,results=[])
            d=StepFunDialogue(SimpleNamespace(send=send,recv=events.get),search=query,trace=lambda k,**f:traces.append((k,f)))
            first=json.loads(await d.recv());self.assertTrue(first['pending_search'])
            second=json.loads(await d.recv());self.assertEqual(second['text'],'依据官方资料回答')
            third=json.loads(await d.recv());self.assertEqual(third['response_id'],'answer')
            self.assertEqual(queries,['珠海天气'])
            self.assertEqual([r['type'] for r in sent],['conversation.item.create','response.create'])
            self.assertEqual(sent[0]['item']['type'],'function_call_output')
            self.assertEqual(sent[0]['item']['call_id'],'c1')
            self.assertTrue(any(k=='stepfun.search.completed' and f['result']['ok'] for k,f in traces))
        asyncio.run(run())

    def test_search_handshake_requires_tool_confirmation(self):
        async def run():
            for confirmed in [True,False]:
                queue=asyncio.Queue();sent=[]
                from GuideBot.conversation.providers.stepfun.search import TOOL
                queue.put_nowait(json.dumps(dict(type='session.created')))
                queue.put_nowait(json.dumps(dict(type='session.updated',session=dict(turn_detection=None,tools=[TOOL] if confirmed else []))))
                async def send(e):sent.append(json.loads(e))
                d=StepFunDialogue(SimpleNamespace(send=send,recv=queue.get),force_submit=True,search=Mock())
                if confirmed:
                    await d.initialize('facts','voice',4999)
                    self.assertEqual(sent[0]['session']['tools'],[TOOL])
                else:
                    with self.assertRaisesRegex(RuntimeError,'web search tool'):await d.initialize('facts','voice',4999)
        asyncio.run(run())


    def test_user_implementation_keeps_query_and_result_content_without_forced_classification(self):
        response=Mock(status_code=200)
        response.json.return_value=dict(results=[dict(title='任意主题',url='https://example.org',content='原文内容，不做固定分类。')])
        with patch('GuideBot.conversation.providers.stepfun.search.requests.post',return_value=response) as post:
            value=search('dummy','新的搜索目标')
        self.assertEqual(post.call_args.kwargs['json']['query'],'新的搜索目标')
        self.assertEqual(value['results'][0]['content'],'原文内容，不做固定分类。')
        self.assertNotIn('required_answer',value)
        self.assertNotIn('focus',value)

