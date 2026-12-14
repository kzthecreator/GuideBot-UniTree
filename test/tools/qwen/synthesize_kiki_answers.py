"""Synthesize freshly replayed Qwen Audio answers with Kiki; no hardware I/O."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import wave

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

import librosa
import numpy as np
import soundfile as sf
from GuideBot.conversation.providers.qwen.protocol import settings


def synthesize(source):
    if (source/'kiki-result.json').exists():
        raise ValueError('Kiki result already exists; use a new replay directory')
    answers = json.loads((source/'result.json').read_text())
    events = [json.loads(line) for line in (source/'events.jsonl').read_text().splitlines()]
    languages = [e['language'] for e in events if e['type'] == 'qwen.answer_language']
    if len(languages) != len(answers) or any(language != 'yue' for language in languages):
        raise ValueError('This experiment requires real ASR-confirmed Cantonese turns')
    auth = settings()
    url = 'https://'+urlsplit(auth['url']).hostname+'/api/v1/services/aigc/multimodal-generation/generation'

    def generate(answer):
        text = answer['answer_text']
        if not isinstance(text, str) or not text.strip() or len(text) > 600:
            raise ValueError('Expected a nonempty model answer within the TTS limit')
        body = {'model': 'qwen3-tts-flash', 'input': {
            'text': text, 'voice': 'Kiki', 'language_type': 'Chinese'}}
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
            'Authorization': 'Bearer '+auth['secret'], 'Content-Type': 'application/json'})
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                result = json.load(response)
        except urllib.error.HTTPError as error:
            # Never print signed URLs, request headers or credentials.
            raise RuntimeError('Kiki synthesis HTTP '+str(error.code)) from None
        synthesis_s = time.monotonic()-started
        audio_url = result.get('output', {}).get('audio', {}).get('url')
        if not audio_url:
            raise RuntimeError('Kiki returned no audio URL')
        with urllib.request.urlopen(audio_url, timeout=45) as response:
            raw = response.read()
        return answer, body, raw, result.get('request_id'), synthesis_s, time.monotonic()-started

    with ThreadPoolExecutor(max_workers=2) as executor:
        generated = list(executor.map(generate, answers))
    results = []
    for answer, body, raw, request_id, api_s, downloaded_s in generated:
        number = answer['turn']
        original = source/f'kiki-{number}-original.wav'
        original.write_bytes(raw)
        samples, rate = sf.read(io.BytesIO(raw), dtype='float32')
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        if not samples.size or not np.isfinite(samples).all() or not np.any(samples):
            raise RuntimeError('Invalid or silent Kiki waveform')
        started = time.monotonic()
        accelerated = librosa.effects.time_stretch(samples, rate=1.2)
        converted = librosa.resample(accelerated, orig_sr=rate, target_sr=16000)
        destination = source/f'kiki-{number}.wav'
        sf.write(str(destination), converted, 16000, subtype='PCM_16')
        with wave.open(str(destination)) as audio:
            assert (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) == (1, 2, 16000)
        row = dict(turn=number, question=answer['question'], input_language='yue',
                   text_model='qwen-audio-3.1-realtime-flash', tts_request=body,
                   text_identical_to_model_answer=body['input']['text'] == answer['answer_text'],
                   request_id=request_id, tts_http_s=round(api_s, 3),
                   tts_http_and_download_s=round(downloaded_s, 3),
                   postprocess_s=round(time.monotonic()-started, 3),
                   speed=1.2, speed_method='librosa.effects.time_stretch, pitch preserved',
                   original_rate=rate, original_duration_s=len(samples)/rate,
                   duration_s=len(converted)/16000, playback_rate=16000,
                   sha256=hashlib.sha256(destination.read_bytes()).hexdigest())
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    (source/'kiki-result.json').write_text(json.dumps(results, ensure_ascii=False, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    synthesize(args.source)
