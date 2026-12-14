"""Prompt ownership and provider imports without credentials, cloud or devices."""
import asyncio
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock,Mock,patch

from GuideBot.configuration import REPO
from GuideBot.task.guide.function_resume import FunctionResumeMixin
from GuideBot.conversation.providers.qwen.session import QwenM260CSession,settings
from GuideBot.conversation.providers.stepfun.session import StepFunDialogue

class ProviderOwnershipTests(unittest.TestCase):
    def test_provider_packages_and_task_profiles_are_only_at_new_locations(self):
        for provider in ('qwen','stepfun','doubao'):
            importlib.import_module('GuideBot.conversation.providers.'+provider+'.session')
            self.assertFalse((REPO/'GuideBot/conversation'/provider).exists())
            for task in ('guide','consultant'):
                self.assertTrue((REPO/'GuideBot/task'/task/'providers'/provider/'prompt.md').is_file())
                self.assertFalse((REPO/'GuideBot/task'/task/'audio').exists())

    def test_guide_only_adds_allowed_json_to_verbatim_provider_prompt(self):
        class Session(FunctionResumeMixin,QwenM260CSession):pass
        s=Session.__new__(Session)
        s.base_prompt='完全由用户控制\n## 任意标题\n内容\n'
        s.provider_options={'knowledge':'MUST_NOT_APPEND'}
        s.tour=SimpleNamespace(point={'id':'point_1'})
        s.planners={'point_1':SimpleNamespace(interruption_id='fixture')}
        with patch.object(Path,'read_text',side_effect=AssertionError('No secondary prompt reads')):
            result=s._dialog_instructions()
        self.assertEqual(result,s.base_prompt+'\n\n'+json.dumps(dict(point_id='point_1',interruption_id='fixture'),ensure_ascii=False))

    def test_qwen_plain_conversation_does_not_append_date_or_secondary_rules(self):
        s=QwenM260CSession.__new__(QwenM260CSession);s.instructions='Only my prompt\n'
        self.assertEqual(s._dialog_instructions(),'Only my prompt\n')

    def test_guide_settings_read_guide_prompt_for_selected_provider(self):
        with patch('GuideBot.conversation.providers.qwen.session.credentials',return_value={'secret':'fixture'}), \
                patch('GuideBot.conversation.providers.qwen.session.audio_settings',return_value={}), \
                patch('GuideBot.conversation.providers.qwen.session.read_conversation_prompt',return_value='Exact guide prompt') as prompt:
            result=settings({'prompt_task':'guide'})
        self.assertEqual(result['instructions'],'Exact guide prompt')
        prompt.assert_called_once_with(provider='qwen',task='guide')
        self.assertEqual(result['knowledge'],'')

    def test_stepfun_search_initialization_does_not_append_hidden_policy(self):
        async def run():
            sent=[];count=0
            async def send(data):sent.append(json.loads(data))
            async def recv():
                nonlocal count
                count+=1
                return json.dumps(dict(type='session.created') if count==1 else dict(type='session.updated',session=sent[-1]['session']))
            dialogue=StepFunDialogue(SimpleNamespace(send=send,recv=recv),search=Mock())
            await dialogue.initialize('Only this editable prompt','voice',4999)
            self.assertEqual(sent[0]['session']['instructions'],'Only this editable prompt')
        asyncio.run(run())

    def test_qwen_resume_tool_exposes_text_instead_of_boundary_ids(self):
        from GuideBot.task.guide.skills import resume_tool
        tool=resume_tool('qwen')
        self.assertIn('resume_text',tool['parameters']['properties'])
        self.assertNotIn('boundary_id',tool['parameters']['properties'])
        class Session(FunctionResumeMixin,QwenM260CSession):pass
        session=Session.__new__(Session)
        session.tour=SimpleNamespace(point={'id':'point_1'})
        session.planners={'point_1':Mock()}
        session.report=Mock()
        self.assertEqual(session._tool('tour_resume',dict(action='plan',interruption_id='old',boundary_id='point_1:0')),
                         dict(ok=False,error='use_resume_text'))
        session.planner.call.assert_not_called()

    def test_qwen_plan_requests_answer_or_only_transition_after_early_audio(self):
        from GuideBot.conversation.providers.qwen.protocol import QwenDialogue

        async def run(early_audio, expected_instruction):
            class Session(FunctionResumeMixin, QwenM260CSession):
                pass

            session = Session.__new__(Session)
            session.answer_audio_since_context = early_audio
            session.tour = SimpleNamespace(point={'id': 'point_1'})
            opening = '园区还提供人才公寓。'
            session.planners = {'point_1': SimpleNamespace(
                text='前文' + opening + '甲' * 150 + '超出上限',
                call=Mock(return_value=dict(ok=True, next_text=opening, text_offset=2)))}
            session.report = Mock()
            sent = []

            async def send(data):
                sent.append(json.loads(data))

            dialogue = QwenDialogue(SimpleNamespace(send=send), tool_handler=session._tool)
            dialogue.tool_calls['plan'] = dict(name='tour_resume', arguments=json.dumps(
                dict(action='plan', interruption_id='question', resume_text='园区还提供人才公寓。')))
            self.assertFalse(await dialogue._tool_results())
            self.assertNotIn('_response_instructions', sent[0]['item']['output'])
            self.assertEqual(sent[1]['type'], 'response.create')
            instruction = sent[1]['response']['instructions']
            self.assertIn(expected_instruction, instruction)
            self.assertTrue(instruction.endswith((opening + '甲' * 150)[:150]))
            self.assertIn('切点前一句：前文\n', instruction)

        asyncio.run(run(False, '先简短回答'))
        asyncio.run(run(True, '仅说一句过渡'))

    def test_qwen_plays_local_transition_when_spoken_reply_has_no_bridge(self):
        class Session(FunctionResumeMixin, QwenM260CSession):
            pass

        session = Session.__new__(Session)
        session.tour = SimpleNamespace(phase='NARRATING', point={'id': 'point_1'})
        session.planners = {'point_1': SimpleNamespace(selected={'audio_offset_s': 4})}
        session.report = Mock()
        session._play_local_prompt = AsyncMock()
        asyncio.run(session._play_resume_fallback('园区有两家酒店。我们刚刚聊了住宿，接下来我们看看园区的生活配套。'))
        asyncio.run(session._play_resume_fallback('园区有两家酒店。接下来，我们看看园区的生活配套。'))
        asyncio.run(session._play_resume_fallback('园区有两家酒店。我们接着看园区的位置和周边情况。'))
        session._play_local_prompt.assert_not_awaited()
        asyncio.run(session._play_resume_fallback('园区有两家酒店。'))
        session._play_local_prompt.assert_awaited_once_with(
            'guide_resume_transition', cancelled=session._question_cancelled)
        session._play_local_prompt.reset_mock()
        session.planner.selected.update(topic_id='amenities', bridge_hint='我们接着看看生活配套。')
        asyncio.run(session._play_resume_fallback('园区有两家酒店。'))
        session._play_local_prompt.assert_awaited_once_with(
            'guide_resume_transition', filename='amenities.wav', cancelled=session._question_cancelled)
