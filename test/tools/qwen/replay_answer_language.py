"""Replay recorded Task 1 uplink into real Qwen; no microphone or speaker I/O."""
import argparse
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import sys
import time
import wave

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

import numpy as np
from scipy.signal import resample_poly
from websockets.asyncio.client import connect
from GuideBot.conversation.providers.qwen.protocol import QwenDialogue, settings
from GuideBot.conversation.providers.qwen.wait_asr import LanguageStream
from GuideBot.conversation.providers.qwen.wait_prompt import ConsultantWaitPrompt
from GuideBot.task.consultant.routing import ConsultantRouter
from GuideBot.task.consultant.live_queries import LiveQueries


def write_wav(path, pcm, rate):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(pcm)


class Speaker:
    def __init__(self, output):
        self.output = output
        self.current_turn = 0
        self.played = []

    def pending_response_ids(self):
        return []

    def feed_pcm16(self, response_id, pcm):
        name = f'wait-{self.current_turn}.wav'
        write_wav(self.output/name, pcm, 16000)
        self.played.append(dict(turn=self.current_turn, response_id=response_id, filename=name))

    def finish(self, response_id):
        pass


async def replay(source, output, prompt_path=None, selected_turns=(1, 2)):
    output.mkdir(parents=True, exist_ok=False)
    source_events = [json.loads(line) for line in (source/'events.jsonl').read_text().splitlines()]
    index = [json.loads(line) for line in (source/'audio-index.jsonl').read_text().splitlines()]
    ends = [e['elapsed'] for e in source_events if e['type'] == 'client.qwen.explicit_submit']
    assert selected_turns and all(1 <= n <= len(ends) for n in selected_turns)
    turns, previous = [], 0
    for end in ends:
        rows = [e for e in index if e['track'] == 'microphone-uploaded' and previous < e['elapsed'] <= end]
        assert rows
        turns.append(rows)
        previous = end
    turns = [turns[n-1] for n in selected_turns]
    auth = settings()
    cfg = json.loads((REPO/'GuideBot/conversation/providers/qwen/config/realtime.json').read_text())
    cfg['vocabulary'] = dict(cfg.get('vocabulary', {}))
    for term in ('珠海', '香洲区', '南屏科技工业园', '香洲创港中心', '香企驿站',
                 '注册登记', '融资对接', '人才招聘', '人大代表联络站', '人才公寓'):
        cfg['vocabulary'].setdefault(term, 5)
    log = (output/'events.jsonl').open('w')
    started = time.monotonic()
    def trace(kind, **details):
        log.write(json.dumps(dict(type=kind, elapsed=time.monotonic()-started, **details), ensure_ascii=False)+'\n')
        log.flush()
    def report(kind, message, **details):
        trace(kind, message=message, **details)
    speaker = Speaker(output)
    prompt = ConsultantWaitPrompt(speaker, report)
    # Replay the recorded control timing, not live VAD or hardware. Language is
    # still obtained from a real ASR connection, never copied from the old log.
    starts = [e['elapsed'] for e in source_events if e['type'] == 'client.qwen.local_vad_start']
    asr_commits = [e['elapsed']-e['elapsed_s'] for e in source_events
                   if e['type'] == 'client.qwen.wait_language']
    starts = [starts[n-1] for n in selected_turns]
    asr_commits = [asr_commits[n-1] for n in selected_turns]
    speech_ends = [e['elapsed']-e['trailing_audio_s'] for e in source_events
                   if e['type'] == 'qwen.local_speech_end']
    prompt_deadlines = [speech_ends[n-1]+3 for n in selected_turns]
    trace('replay.control', endpoint_source='recorded events', live_vad=False, real_cloud_asr=True)
    summaries = []
    try:
        async with connect(auth['url'], additional_headers={'Authorization': 'Bearer '+auth['secret']},
                           open_timeout=12, close_timeout=1, max_size=2**24) as socket:
            class Transport:
                async def send(self, message):
                    event = json.loads(message)
                    if event['type'] != 'input_audio_buffer.append':
                        trace('client.send', event=event)
                    await socket.send(message)
                async def recv(self):
                    return await socket.recv()
            dialogue = QwenDialogue(Transport(), secret=auth['secret'], trace=trace, turn_mode=None,
                speech_rate=cfg['speech_rate'], enable_search=cfg['enable_search'],
                answer_after_final_asr=True, vocabulary=cfg['vocabulary'],
                max_history_turns=cfg['max_history_turns'],
                turn_router=ConsultantRouter(public_search=cfg['enable_search'], live_queries=LiveQueries()))
            prompt_path = prompt_path or source/'prompt.md'
            base = prompt_path.read_text().replace('{beijing_date}', '2026-12-14')
            (output/'prompt.md').write_text(base)
            prompt_hash = hashlib.sha256(base.encode()).hexdigest()
            trace('replay.prompt', source=str(prompt_path), sha256=prompt_hash)
            await dialogue.initialize(base, cfg['voice'])
            with wave.open(str(source/'microphone-uploaded-16k.wav'), 'rb') as uplink:
                assert (uplink.getnchannels(), uplink.getsampwidth(), uplink.getframerate()) == (1, 2, 16000)
                for number, rows in enumerate(turns, 1):
                    speaker.current_turn = number
                    prompt.stream = LanguageStream(auth['url'], auth['secret'])
                    prompt.language = None
                    asr_submitted = False
                    audio = bytearray()
                    summary = dict(turn=number, source_turn=selected_turns[number-1], source_session=source.name, source_frames=len(rows),
                                   source_start_elapsed=rows[0]['elapsed'], source_end_elapsed=rows[-1]['elapsed'],
                                   prompt_sha256=prompt_hash)
                    async def receive():
                        while True:
                            event = json.loads(await dialogue.recv())
                            prompt.observe(event, asyncio.get_running_loop().time())
                            kind = event['type']
                            if kind == 'error':
                                raise RuntimeError(str(event))
                            if kind == 'conversation.item.input_audio_transcription.completed':
                                summary['question'] = event.get('transcript')
                            if kind == 'response.output_audio.delta':
                                audio.extend(base64.b64decode(event['delta']))
                            if kind == 'response.output_text.done':
                                summary['answer_text'] = event.get('text') or event.get('transcript')
                            if kind == 'response.output_audio.done':
                                return
                    await dialogue.send('{"type":"input_audio_unmute.commit"}')
                    receiver = asyncio.create_task(receive())
                    async def tick_prompt():
                        while True:
                            prompt.tick(asyncio.get_running_loop().time())
                            await asyncio.sleep(.02)
                    ticker = asyncio.create_task(tick_prompt())
                    question = bytearray()
                    replay_started = asyncio.get_running_loop().time()
                    try:
                        for row in rows:
                            delay = replay_started+row['elapsed']-rows[0]['elapsed']-asyncio.get_running_loop().time()
                            if delay > 0:
                                await asyncio.sleep(delay)
                            if receiver.done():
                                await receiver
                                raise RuntimeError('Cloud replied before the recorded question was committed')
                            uplink.setpos(row['sample_offset'])
                            pcm = uplink.readframes(row['samples'])
                            assert len(pcm) == row['samples']*2
                            question.extend(pcm)
                            await dialogue.send(json.dumps(dict(type='input_audio_buffer.append',
                                                                audio=base64.b64encode(pcm).decode())))
                            if starts[number-1]-.5 <= row['elapsed']:
                                if not asr_submitted:
                                    prompt.stream.append(pcm)
                                    if row['elapsed'] >= asr_commits[number-1]:
                                        prompt.deadline = replay_started+prompt_deadlines[number-1]-rows[0]['elapsed']
                                        prompt.language_task = asyncio.create_task(prompt._recognize(
                                            prompt.stream, asyncio.get_running_loop().time()))
                                        asr_submitted = True
                        if not asr_submitted:
                            prompt.language_task = asyncio.create_task(prompt._recognize(
                                prompt.stream, asyncio.get_running_loop().time()))
                        await dialogue.send('{"type":"input_audio_buffer.commit"}')
                        await dialogue.send('{"type":"input_audio_mute.commit"}')
                        await asyncio.wait_for(receiver, 60)
                    finally:
                        receiver.cancel()
                        ticker.cancel()
                        await asyncio.gather(receiver, ticker, return_exceptions=True)
                    write_wav(output/f'question-{number}.wav', question, 16000)
                    write_wav(output/f'new-{number}-24k.wav', audio, 24000)
                    converted = resample_poly(np.frombuffer(audio, '<i2').astype(np.float64), 2, 3)
                    pcm16 = np.clip(np.rint(converted), -32768, 32767).astype('<i2').tobytes()
                    write_wav(output/f'new-{number}.wav', pcm16, 16000)
                    summary.update(wait_prompts=[e for e in speaker.played if e['turn'] == number],
                                   question_sha256=hashlib.sha256(question).hexdigest(),
                                   answer_duration_s=len(audio)/48000, voice=cfg['voice'], speech_rate=cfg['speech_rate'])
                    summaries.append(summary)
                    (output/'result.json').write_text(json.dumps(summaries, ensure_ascii=False, indent=2)+'\n')
                    print(json.dumps(summary, ensure_ascii=False), flush=True)
    finally:
        prompt.close()
        await asyncio.sleep(.3)
        log.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prompt', type=Path, help='Use a revised prompt instead of the source snapshot')
    parser.add_argument('--turns', type=int, nargs='+', default=[1, 2], help='1-based source turns to replay')
    args = parser.parse_args()
    asyncio.run(replay(args.source, args.output, args.prompt, args.turns))
