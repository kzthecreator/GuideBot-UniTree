"""Offline native-model smoke check; never opens serial, DDS or cloud sockets."""
import argparse
import json
from pathlib import Path
import sys
import time
import wave

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from GuideBot.conversation.providers.doubao.session import WakeWord, audio_settings
from GuideBot.conversation.processing.frontend import Frontend


def read(path):
    with wave.open(str(path)) as w:
        if (w.getframerate(),w.getnchannels(),w.getsampwidth()) != (16000,1,2):
            raise ValueError('Expected 16 kHz mono PCM16')
        return w.readframes(w.getnframes())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--reference',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    raw,far=read(args.source),read(args.reference)
    if min(len(raw),len(far)) < 512*132:
        raise ValueError('At least 2.112 seconds of source and reference required')
    options=audio_settings()
    events=[]
    def trace(event,at=None,**details):events.append(dict(event=event,at=at,**details))
    wake=WakeWord(options)
    wake.detector.trace=trace
    frontend=None
    try:
        frontend=Frontend(options,tour=True,wake=wake,trace=trace)
        counts={}
        for mode,packets in [('wake',132),('listen',64),('tour_playback',132),('off',4)]:
            frontend.set_mode(mode)
            length=0
            for i in range(packets):
                pcm=raw[i*512:(i+1)*512]
                token=(0,'offline') if mode=='tour_playback' else None
                at=10+i*.016
                if token is not None:
                    frontend.add_reference(far[i*512:(i+1)*512],at-.016,
                        code=0,response_id='offline',sample_offset=i*256,sample_count=256)
                frames=frontend.process(pcm,at,token)
                for frame in frames:
                    assert frontend.current(frame,token)
                    assert len(frame)==640 if mode=='listen' else len(frame)%2==0
                    values=np.frombuffer(frame,'<i2')
                    assert np.isfinite(values).all()
                    length+=len(frame)//2
                    if mode in {'wake','tour_playback'}:frontend.detect(frame,token)
            counts[mode]=length
        assert counts['off']==0 and counts['listen']>0 and counts['tour_playback']>0
    finally:
        if frontend:frontend.close()
        else:wake.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(dict(scope='offline native initialization and processing; not quality or real-time ranking',
        samples=counts,frontend=frontend.stats,events=events),ensure_ascii=False,indent=2))
    print('PASS native M260C frontend:',counts)


if __name__=='__main__':main()
