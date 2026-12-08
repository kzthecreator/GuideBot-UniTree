"""Prompt ownership and provider imports without credentials, cloud or devices."""
import asyncio
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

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
