"""Version routing and realtime speech binding, without network or devices."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from runtime.app.launcher import parser
from runtime.app.services import prepare, validate_options, voice_provider
from GuideBot.task.guide.assets import CONFIG, plan
from test.unit.tour.test_tour_registration import config


class VersionRoutingTests(unittest.TestCase):
    def test_cli_defaults_to_qwen_conversation_and_tour(self):
        self.assertIsNone(parser().parse_args(['--service', 'tour']).tour_config)
        self.assertEqual(voice_provider(vars(parser().parse_args(['--service', 'tour']))), 'qwen')
        self.assertEqual(voice_provider(vars(parser().parse_args(['--service', 'conversation']))), 'qwen')
        self.assertEqual(voice_provider({}), 'qwen')
        self.assertEqual(voice_provider(dict(service='conversation', voice_provider='stepfun')), 'stepfun')
        args = parser().parse_args(['--service', 'tour', '--tour-config', '/tmp/new-tour'])
        self.assertEqual(args.tour_config, '/tmp/new-tour')
        with self.assertRaisesRegex(ValueError, 'requires the tour service'):
            validate_options(dict(service='conversation', tour_config='/tmp/new-tour'))

    def test_default_tour_bootstrap_loads_qwen_without_doubao_auth(self):
        from runtime.app.launcher import main
        with patch('GuideBot.task.guide.assets.load_bundle',return_value={'definition':{'points':[]}}), \
             patch('GuideBot.conversation.providers.qwen.session.settings',return_value={'secret':'qwen'}) as secret, \
             patch('GuideBot.conversation.providers.doubao.session.settings',side_effect=AssertionError('Doubao auth requested')), \
             patch('runtime.app.launcher.LocalRuntime',side_effect=RuntimeError('standby test boundary')):
            with self.assertRaisesRegex(RuntimeError,'standby test boundary'):main(['--service','tour'])
            secret.assert_called_once()

    def test_selected_profile_is_loaded_and_overrides_live_voice_from_same_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(Path(tmp))
            definition = plan(cfg)
        definition['speech'].update(model='seeduplex-1.2.6.1', voice='same-as-narration', speed=0)
        bundle = dict(definition=definition)
        with patch('GuideBot.task.guide.assets.load_bundle', return_value=bundle) as load, \
             patch('GuideBot.task.guide.gestures.load_gestures', return_value={'segments': {}}), \
             patch('GuideBot.conversation.providers.doubao.session.settings', return_value={'secret': 'dummy', 'voice': 'env-override'}) as settings:
            data = prepare(dict(service='tour', voice_provider='doubao',
                                tour_config='/tmp/new-tour', gesture_backend='unitree'))
            load.assert_called_once_with('/tmp/new-tour')
            self.assertEqual(data['doubao']['voice'], 'same-as-narration')
            self.assertEqual(data['doubao']['speed'], 0)
            with patch('GuideBot.conversation.providers.stepfun.session.settings',return_value={'secret':'step','voice':'step-voice'}) as step:
                selected=prepare(dict(service='tour',voice_provider='stepfun',tour_config='/tmp/new-tour'))
                self.assertEqual(selected['stepfun']['voice'],'step-voice')
                self.assertEqual(selected['bundle']['definition']['speech']['voice'],'same-as-narration')
            self.assertEqual(settings.call_count, 1)

    def test_default_tour_loads_config_without_requiring_a_profile_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            definition = plan(config(Path(tmp)))
        with patch('GuideBot.task.guide.assets.load_bundle', return_value=dict(definition=definition)) as load, \
             patch('GuideBot.conversation.providers.doubao.session.settings', return_value={'secret': 'dummy', 'voice': 'old-interaction-voice'}):
            result = prepare(dict(service='tour', voice_provider='doubao'))
            load.assert_called_once_with(CONFIG)
            self.assertEqual(result['doubao']['voice'], 'old-interaction-voice')
            self.assertNotIn('speed', result['doubao'])

    def test_seedduplex_sends_selected_speed_without_changing_legacy_sessions(self):
        from GuideBot.conversation.providers.doubao.session import DoubaoSession

        async def exercise(speed):
            session = DoubaoSession.__new__(DoubaoSession)
            session.dialog_id = None
            session.provider_options = dict(voice='chosen-voice', hotwords=[])
            if speed is not None:
                session.provider_options['speed'] = speed
            session._dialog_instructions = Mock(return_value='tour instructions')
            ws = SimpleNamespace(send=AsyncMock(), recv=AsyncMock(return_value=json.dumps(
                dict(type='session.created', session={'id': 'local-test'}))))
            await session._open_dialog(ws)
            return json.loads(ws.send.call_args_list[0].args[0])['session']['audio']['output']

        self.assertEqual(asyncio.run(exercise(0))['speed'], 0)
        self.assertNotIn('speed', asyncio.run(exercise(None)))
