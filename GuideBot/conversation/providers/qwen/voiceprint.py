"""Bounded enrollment data and private temporary OSS storage."""
import asyncio
from collections import OrderedDict, deque
from dataclasses import dataclass
import io
import math
import os
import re
import struct
import uuid
import wave

from websockets.protocol import State


RATE = 16000
FRAME_BYTES = RATE * 2 // 50
ASR = 'conversation.item.input_audio_transcription.completed'


@dataclass
class EnrollmentConfig:
    enabled: bool = False
    single_visitor: bool = False
    min_valid_turns: int = 2
    max_enrollment_turns: int = 4
    min_total_speech_seconds: float = 4.5
    min_turn_speech_seconds: float = 1.2
    max_turn_speech_seconds: float = 8
    max_urls: int = 3
    min_rms: float = 200
    max_silence_ratio: float = .55
    max_clip_ratio: float = .01
    registration_timeout_s: float = 30
    candidate_ready_ttl_s: float = 60
    history_turns: int = 10
    url_ttl_s: int = 900

    def __post_init__(self):
        for name in ('enabled', 'single_visitor'):
            if type(getattr(self, name)) is not bool:
                raise ValueError(name)
        for name, limit in (('max_urls', 5), ('max_enrollment_turns', 5),
                            ('min_valid_turns', 5), ('history_turns', 50), ('url_ttl_s', 3600)):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= limit:
                raise ValueError(name)
        for name, limit in (('min_total_speech_seconds', 60), ('min_turn_speech_seconds', 30),
                            ('max_turn_speech_seconds', 30), ('min_rms', 32768),
                            ('max_silence_ratio', 1), ('max_clip_ratio', 1),
                            ('registration_timeout_s', 120), ('candidate_ready_ttl_s', 300)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= limit:
                raise ValueError(name)
        if not (self.min_valid_turns <= min(self.max_urls, self.max_enrollment_turns)
                and self.min_turn_speech_seconds <= self.max_turn_speech_seconds):
            raise ValueError('inconsistent enrollment thresholds')


class VoiceprintEnrollmentCollector:
    def __init__(self, config, accepted):
        self.config = config
        self.accepted = accepted
        self.phase = None
        self.pcm = bytearray()
        self.overflow = False
        self.frame = bytearray()
        self.trailing_bytes = 0
        self.active_bytes = 0
        self.item = None
        self.turns = 0
        self.pending = OrderedDict()
        self.early = OrderedDict()
        self.seen = set()
        self.samples = []
        self.voiced_samples = []
        self.sample_limit = int(config.max_turn_speech_seconds * RATE) * 2

    def wire(self, pcm, sample_count, phase):
        if phase != self.phase:
            self.phase = phase
            self.pcm.clear()
            self.overflow = False
            self.frame.clear()
            self.trailing_bytes = self.active_bytes = 0
            self.item = None
        if self.item or self.turns >= self.config.max_enrollment_turns:
            return
        offset = 0
        while offset < len(pcm) and not self.overflow:
            size = min(FRAME_BYTES - len(self.frame), len(pcm) - offset)
            self.frame.extend(pcm[offset:offset + size])
            offset += size
            if len(self.frame) < FRAME_BYTES:
                continue
            active = self.frame_has_energy(self.frame)
            if active or self.pcm:
                if len(self.pcm) < self.sample_limit:
                    self.pcm.extend(self.frame[:self.sample_limit - len(self.pcm)])
                if active:
                    self.overflow = self.trailing_bytes + self.active_bytes + FRAME_BYTES > self.sample_limit
                    self.active_bytes = len(self.pcm)
                    self.trailing_bytes = 0
                else:
                    self.trailing_bytes += FRAME_BYTES
            self.frame.clear()

    def frame_has_energy(self, pcm):
        return sum(value * value for (value,) in struct.iter_unpack('<h', pcm)) >= (
            len(pcm) // 2 * self.config.min_rms ** 2)

    def observe(self, event):
        kind, item = event['type'], event.get('item_id')
        if not item:
            return
        if kind == 'input_audio_buffer.committed':
            if self.item or item in self.seen or self.turns >= self.config.max_enrollment_turns:
                return
            self.item = item
            self.seen.add(item)
            self.turns += 1
            self.pending[item] = bytes(self.pcm[:self.active_bytes]) if not self.overflow else b''
            self.pcm.clear()
        elif kind in (ASR, 'conversation.item.input_audio_transcription.failed'):
            if item in self.seen and item not in self.pending:
                return
            self.early[item] = (event.get('transcript') or '')[:2048] if kind == ASR else ''
            if len(self.early) > 10:
                self.early.popitem(last=False)
        if item in self.pending and item in self.early:
            pcm, transcript = self.pending.pop(item), self.early.pop(item)
            voiced = self.quality(pcm, transcript)
            if voiced:
                ranked = sorted([*zip(self.voiced_samples, self.samples), (voiced, pcm)],
                                key=lambda sample: sample[0], reverse=True)
                ranked = ranked[:self.config.max_urls]
                self.voiced_samples, self.samples = map(list, zip(*ranked))
                self.accepted(voiced / RATE)

    @property
    def exhausted(self):
        return self.turns >= self.config.max_enrollment_turns and not self.pending

    def ready(self):
        return (len(self.samples) >= self.config.min_valid_turns
                and sum(self.voiced_samples) >= RATE * self.config.min_total_speech_seconds)

    def quality(self, pcm, transcript):
        words = re.sub(r'[\W_]+', '', transcript)
        if not words or all(char in '嗯啊哦呃额唔哼诶欸呀' for char in words):
            return 0
        count = len(pcm) // 2
        if count < self.config.min_turn_speech_seconds * RATE:
            return 0
        quiet = 0
        for offset in range(0, len(pcm), FRAME_BYTES):
            frame = pcm[offset:offset + FRAME_BYTES]
            if not self.frame_has_energy(frame):
                quiet += len(frame) // 2
        clipped = sum(abs(value) >= 32760 for (value,) in struct.iter_unpack('<h', pcm))
        voiced = count - quiet
        if (quiet > count * self.config.max_silence_ratio
                or clipped > count * self.config.max_clip_ratio
                or voiced < self.config.min_turn_speech_seconds * RATE):
            return 0
        return voiced


def wav_bytes(pcm):
    data = io.BytesIO()
    with wave.open(data, 'wb') as stream:
        stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
    return data.getvalue()


class VoiceprintAudioStorage:
    def upload(self, key, wav, ttl):
        raise NotImplementedError

    def delete(self, key):
        raise NotImplementedError


def voiceprint_oss_settings():
    from dotenv import dotenv_values
    from GuideBot.credentials import credential_file

    path = credential_file('qwen-voiceprint.env', 'GUIDEBOT_VOICEPRINT_CONFIG_FILE')
    file_values = dotenv_values(path, interpolate=False) if path.is_file() else {}
    prefix = 'GUIDEBOT_VOICEPRINT_OSS_'
    required = ('ENDPOINT', 'BUCKET', 'ACCESS_KEY_ID', 'ACCESS_KEY_SECRET')
    settings = {}
    for name in (*required, 'PREFIX'):
        key = prefix + name
        settings[name] = (os.environ.get(key) or file_values.get(key) or '').strip()
    missing = [name for name in required if not settings[name]]
    if missing:
        raise ValueError('Missing OSS configuration in environment or {}: {}'.format(path, ', '.join(missing)))
    if not settings['ENDPOINT'].startswith('https://'):
        raise ValueError('OSS ENDPOINT must use HTTPS')
    return settings


class OSSVoiceprintStorage(VoiceprintAudioStorage):
    def __init__(self):
        settings = voiceprint_oss_settings()
        import oss2
        auth = oss2.Auth(settings['ACCESS_KEY_ID'], settings['ACCESS_KEY_SECRET'])
        self.bucket = oss2.Bucket(auth, settings['ENDPOINT'], settings['BUCKET'], connect_timeout=5)
        self.prefix = (settings['PREFIX'] or 'guidebot-voiceprint').strip('/')

    def upload(self, key, wav, ttl):
        name = self.prefix + '/' + key
        self.bucket.put_object(name, wav, headers={'Content-Type': 'audio/wav',
                                                   'x-oss-object-acl': 'private'})
        return self.bucket.sign_url('GET', name, ttl)

    def delete(self, key):
        self.bucket.delete_object(self.prefix + '/' + key)


async def storage_call(method, *args):
    # Finish an in-flight upload before cancellation can delete its key.
    task = asyncio.get_running_loop().run_in_executor(None, method, *args)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


class ConversationHistory:
    def __init__(self, turns):
        self.pairs = deque(maxlen=turns)
        self.questions = OrderedDict()
        self.answers = OrderedDict()
        self.latest_item = None
        self.response_item = None
        self.response_id = None
        self.reply = ''
        self.order = OrderedDict()
        self.sequence = 0

    def observe(self, event):
        kind = event['type']
        item = event.get('item_id')
        if kind == 'input_audio_buffer.committed':
            self.latest_item = item
            if item and item not in self.order:
                self.sequence += 1
                self.order[item] = self.sequence
                if len(self.order) > self.pairs.maxlen + 20:
                    self.order.popitem(last=False)
        elif kind == 'conversation.item.input_audio_transcription.failed' and item:
            self.questions[item] = ''
        elif kind == ASR and item:
            self.questions[item] = (event.get('transcript') or '').strip()[:2048]
        elif kind == 'response.created':
            self.response_id = event['response']['id']
            self.response_item, self.latest_item = self.latest_item, None
            self.reply = ''
        elif kind in ('response.audio_transcript.done', 'response.text.done'):
            if event.get('response_id', self.response_id) == self.response_id:
                self.reply = (event.get('transcript') or event.get('text') or '').strip()[:4096]
        elif kind == 'response.done':
            response = event['response']
            if response.get('id') != self.response_id:
                return
            item, self.response_item = self.response_item, None
            if item and response.get('status') == 'completed':
                self.answers[item] = self.reply
        if item and item in self.questions and item in self.answers:
            question, answer = self.questions.pop(item), self.answers.pop(item)
            if question and answer and item in self.order:
                pairs = [*self.pairs, (item, question, answer)]
                pairs.sort(key=lambda pair: self.order.get(pair[0], 0))
                self.pairs.clear()
                self.pairs.extend(pairs)
        for pending in (self.questions, self.answers):
            if len(pending) > 10:
                pending.popitem(last=False)

    @property
    def awaiting_transcript(self):
        return any(self.answers.values())

    async def sync(self, dialogue, injected):
        first_pending = min((self.order[item] for item, answer in self.answers.items()
                             if answer and item in self.order), default=float('inf'))
        for key, question, answer in tuple(self.pairs):
            if self.order.get(key, 0) >= first_pending:
                break
            if key in injected:
                continue
            for role, kind, text in (('user', 'input_text', question),
                                     ('assistant', 'output_text', answer)):
                item_id = 'item_' + uuid.uuid4().hex
                await dialogue.emit('conversation.item.create', item=dict(
                    id=item_id, type='message', role=role, content=[dict(type=kind, text=text)]))
                while True:
                    event = await dialogue._receive_event()
                    if event['type'] == 'error':
                        raise RuntimeError('history rejected')
                    if (event['type'] == 'conversation.item.created'
                            and event.get('item', {}).get('id') == item_id):
                        break
            injected.add(key)


class QwenDialogueRouter:
    """The turn loop owns the active reader and passes it at the switch boundary."""
    def __init__(self, active):
        self.active = active

    def send(self, message):
        return self.active.send(message)

    def recv(self):
        return self.active.recv()

    async def switch_to(self, candidate, receiver):
        receiver.cancel()
        await asyncio.gather(receiver, return_exceptions=True)
        old, self.active = self.active, candidate
        return old

    def timeout_diagnostics(self):
        return self.active.timeout_diagnostics()

    async def close(self):
        await self.active.close()

    @property
    def pending_asr(self):
        return self.active.pending_asr

    @property
    def asr_item(self):
        return self.active.asr_item

    async def retry_final_asr(self, reason):
        await self.active.retry_final_asr(reason)


class VoiceprintEnrollment:
    def __init__(self, session, config, storage):
        self.session = session
        self.config = config
        self.storage = storage
        self.history = ConversationHistory(config.history_turns)
        self.collector = VoiceprintEnrollmentCollector(
            config, lambda seconds: self.report('turn_accepted', seconds=seconds))
        self.task = None
        self.candidate = None
        self.injected = set()
        self.expiry = None
        self.expired_close = None
        self.active = False
        self.recovering = False
        self.pending_commits = OrderedDict()
        self.report('capture_started')

    def report(self, stage, **details):
        self.session.report('qwen.voiceprint.' + stage, 'Qwen 声纹注册', **details)

    def wire(self, *args):
        if self.collector:
            self.collector.wire(*args)

    def observe(self, event):
        self.history.observe(event)
        if self.collector is None:
            return
        self.collector.observe(event)
        if self.collector.ready():
            samples = self.collector.samples
            self.report('capture_completed', sample_count=len(samples), turns=self.collector.turns,
                        speech_s=sum(self.collector.voiced_samples) / RATE)
            self.collector = None
            self.task = asyncio.create_task(self.prepare(samples))
        elif self.collector.exhausted:
            self.collector = None
            self.report('disabled', reason='insufficient_samples')

    async def prepare(self, samples):
        loop = asyncio.get_running_loop()
        started = loop.time()
        keys, urls = [], []
        candidate = None
        stage = 'storage'
        try:
            try:
                for sample in samples:
                    key = uuid.uuid4().hex + '.wav'
                    keys.append(key)
                    urls.append(await storage_call(self.storage.upload, key, wav_bytes(sample),
                                                   self.config.url_ttl_s))
                self.report('storage_uploaded', sample_count=len(urls))
                stage = 'connection'
                self.report('candidate_connecting')
                candidate = await self.session._open_qwen_dialogue(voiceprint=True)
                stage = 'registration'
                registration_started = loop.time()
                await asyncio.wait_for(candidate.initialize(
                    self.session._dialog_instructions(), self.session.voice, voiceprint_urls=urls,
                    registration_started=lambda: self.report('registration_in_progress')),
                    self.config.registration_timeout_s)
                self.registration_elapsed = loop.time() - registration_started
                self.report('registration_completed', duration_s=self.registration_elapsed,
                            hotword_count=len(candidate.vocabulary),
                            hotwords_confirmed=candidate.hotwords_confirmed)
            finally:
                deleted = 0
                for key in keys:
                    try:
                        await storage_call(self.storage.delete, key)
                        deleted += 1
                    except Exception as error:
                        self.report('cleanup_failed', reason=type(error).__name__)
                samples.clear()
                if keys and deleted == len(keys):
                    self.report('cleanup_completed', objects=deleted)
            stage = 'history'
            sync_started = loop.time()
            self.report('history_sync_started')
            await asyncio.wait_for(self.history.sync(candidate, self.injected), 5)
            self.report('history_sync_completed', duration_s=loop.time()-sync_started)
            self.candidate = candidate
            self.expiry = loop.call_later(self.config.candidate_ready_ttl_s, self.expire)
            self.report('switch_ready', preparation_s=loop.time()-started)
            self.sample_count = len(keys)
        except Exception as error:
            self.report('registration_failed' if stage != 'history' else 'history_sync_failed',
                        phase=stage, reason=type(error).__name__)
            self.report('fallback', reason=stage)
        finally:
            if candidate is not None and self.candidate is not candidate:
                await self._close_candidate_transport(candidate)

    async def _close_candidate_transport(self, candidate):
        try:
            await candidate.close()
        except Exception as error:
            self.report('cleanup_failed', reason=type(error).__name__)

    def expire(self):
        candidate, self.candidate = self.candidate, None
        if candidate:
            self.report('switch_failed', reason='candidate_expired')
            self.report('fallback', reason='candidate_expired')
            self.expired_close = asyncio.create_task(self._close_candidate_transport(candidate))

    async def switch(self, router, receiver):
        candidate = self.candidate
        if not candidate or receiver.done() or self.history.awaiting_transcript:
            return False
        self.expiry.cancel()
        self.candidate = None
        switched = False
        phase = 'check_connection'
        try:
            if candidate.ws.state is not State.OPEN:
                raise RuntimeError('candidate disconnected')
            phase = 'sync_history'
            await asyncio.wait_for(self.history.sync(candidate, self.injected), .5)
            if (candidate.ws.state is not State.OPEN or receiver.done() or self.history.awaiting_transcript
                    or any(key not in self.injected for key, _, _ in self.history.pairs)):
                raise RuntimeError('candidate no longer synchronized')
            phase = 'handoff'
            candidate.event_observer = self.observe_active
            old = await router.switch_to(candidate, receiver)
            switched = self.active = True
            try:
                await old.close()
            except Exception as error:
                self.report('cleanup_failed', reason=type(error).__name__)
            self.report('switch_committed', duration_s=self.registration_elapsed,
                        sample_count=self.sample_count, boundary='drain', state='active_voiceprint',
                        turn=getattr(self.session, 'current_turn', None))
            return True
        except Exception as error:
            self.report('switch_failed', reason=type(error).__name__, phase=phase)
            self.report('fallback', reason='switch')
            return switched
        finally:
            if not switched:
                await self._close_candidate_transport(candidate)

    def _report_uncommitted(self, item_id):
        self.report('commit_wait_timeout', item_id=item_id, wait_s=4,
                    reason='final_asr_without_matching_commit')

    def observe_active(self, event):
        self.history.observe(event)
        if not self.active:
            return
        kind = event['type']
        item = event.get('item_id')
        if kind == 'input_audio_buffer.committed':
            for key in (item, event.get('previous_item_id')):
                timer = self.pending_commits.pop(key, None)
                if timer is not None:
                    timer.cancel()
                    self.report('commit_observed', item_id=key, committed_item_id=item,
                                same_item=key == item)
        elif kind == ASR and item and event.get('transcript') and item not in self.history.order:
            if item not in self.pending_commits:
                if len(self.pending_commits) >= 10:
                    _, oldest = self.pending_commits.popitem(last=False)
                    oldest.cancel()
                self.pending_commits[item] = asyncio.get_running_loop().call_later(
                    4, self._report_uncommitted, item)
        if kind != 'response.done':
            return
        response = event.get('response') or {}
        if response.get('status') == 'completed':
            self.report('active_response_completed', response_id=response.get('id'))

    async def close_candidate(self):
        for timer in self.pending_commits.values():
            timer.cancel()
        self.pending_commits.clear()
        self.collector = None
        if self.expiry:
            self.expiry.cancel()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        if self.candidate:
            candidate, self.candidate = self.candidate, None
            await self._close_candidate_transport(candidate)
        if self.expired_close:
            await asyncio.gather(self.expired_close, return_exceptions=True)
