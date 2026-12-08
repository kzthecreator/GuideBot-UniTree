"""One Qwen DPDFNet+AGC automatic trial of the original 20-question recording."""
import asyncio,hashlib,json,shutil,time
from pathlib import Path

from GuideBot.conversation.providers.qwen.protocol import settings,MODEL,VOICE
from GuideBot.conversation.knowledge import read_conversation_prompt
from test.diagnostics.audio.replay_question_matrix import Replay


async def main():
    # Credential validation before creating a trial, never serialize secrets.
    cfg=settings()
    root=Path.home()/'.local/state/guidebot/experiments'
    baseline=root/'questions-20261206-matrix';source=Path(json.loads((baseline/'stepfun-dpdfnet-agc-auto/results.json').read_text())['source'])
    out=root/('qwen-20-dpdfnet-auto-agc-'+time.strftime('%Y%m%d-%H%M%S'));out.mkdir(mode=0o700)
    repo=Path(__file__).resolve().parents[3]
    files=['GuideBot/conversation/providers/qwen/protocol.py','test/diagnostics/audio/replay_question_matrix.py','test/diagnostics/audio/replay_qwen_questions.py','GuideBot/conversation/providers/stepfun/search.py']
    hashes={}
    for file in files:
        src=repo/file;dest=out/'code-snapshot'/file;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest);hashes[file]=hashlib.sha256(src.read_bytes()).hexdigest()
    r=Replay(source,out/'run','qwen','dpdfnet',False,cache=baseline/'causal-dsp/dpdfnet')
    r.instructions=read_conversation_prompt(provider='qwen')
    (out/'prompt-snapshot.md').write_text(r.instructions)
    m=dict(status='running',model=MODEL,voice=VOICE,speech_rate=1.,turn_mode='smart_turn_v2',denoise='dpdfnet',agc=True,force_submit=False,native_search=True,search_sources=True,region=cfg['region'],workspace_id_present=bool(cfg['workspace_id']),source=str(source),cache=str(baseline/'causal-dsp/dpdfnet'),historical_date='2026-12-06',input_rate=16000,output_rate=24000,max_history_turns=50,audio_history_limit_s=300,history_policy='Provider automatically drops earlier audio when context limit is exceeded; no client reconnect or manual turn splitting',code_hashes=hashes,prompt_sha256=hashlib.sha256(r.instructions.encode()).hexdigest(),run_policy='one condition; one full trial; no answer-based code edits or replays; annotated ends only posthoc latency')
    (out/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2))
    print('OUTPUT',out,flush=True)
    await r.run()
    m.update(status='complete' if r.stop and not r.error else 'failed',error=r.error,reply_rounds=len(r.rounds),source_cursor=r.cursor,source_code_unchanged=all(hashlib.sha256((repo/file).read_bytes()).hexdigest()==value for file,value in hashes.items()))
    (out/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2))


if __name__=='__main__':asyncio.run(main())
