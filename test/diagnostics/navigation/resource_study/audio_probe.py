"""Offline, paced real Frontend/CaptureWorker probe; no audio devices or APIs."""
import argparse
import hashlib
import math
import json
from pathlib import Path
import sys
import threading
import time
import wave
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from GuideBot.conversation.processing.capture_worker import CaptureWorker
from GuideBot.conversation.processing.frontend import Frontend
from GuideBot.conversation.processing.denoise import DEFAULT_MODEL

p=argparse.ArgumentParser();p.add_argument('--audio',required=True);p.add_argument('--output',required=True)
p.add_argument('--asr',action='store_true',help='Also run real 2s wake ASR windows every 1s, worst-case continuous speech')
p.add_argument('--packet-ms',type=int,choices=[16,20],default=20)
p.add_argument('--transport-ms',type=int,default=32,help='Native serial burst duration; 0 means uniform application pacing')
p.add_argument('--seconds',type=float,default=30);p.add_argument('--tour',action='store_true');p.add_argument('--offset',type=float,default=7)
a=p.parse_args()
frame_samples=16000*a.packet_ms//1000;frame_bytes=frame_samples*2;period=a.packet_ms/1000
native_samples=16000*a.transport_ms//1000 if a.transport_ms else frame_samples
def packet_due(seq):return start+(math.ceil((seq+1)*frame_samples/native_samples)-1)*native_samples/16000
with wave.open(a.audio) as f:
 assert (f.getframerate(),f.getnchannels(),f.getsampwidth())==(16000,1,2)
 f.setpos(int(a.offset*16000));pcm=f.readframes(int(a.seconds*16000))
if len(pcm)<a.seconds*32000:pcm=(pcm*(int(a.seconds*32000//len(pcm))+1))[:int(a.seconds*32000)]
frontend=Frontend(dict(denoise_model=str(DEFAULT_MODEL),listen_denoise=True,listen_agc=True,listen_wake=True,aec_threads=1),tour=a.tour,wake=type('Wake',(),{'close':lambda s:None})())
frontend.set_mode('listen')
for i in range(20):frontend.process(pcm[i*512:(i+1)*512],time.monotonic())
frontend.reset_capture()
rows=[];stats={};errors=[];outputs=[];output_samples=0;output_hash=hashlib.sha256()
def process(seq,block,received,context):
 global output_samples
 began=time.monotonic();frames=frontend.process(block.tobytes(),received);end=time.monotonic()
 for frame in frames:
  output_hash.update(frame)
  first_packet=output_samples//frame_samples
  outputs.append(dict(samples=len(frame)//2,first_input_sample=output_samples,first_packet_ready_latency_ms=(end-packet_due(first_packet))*1000,first_sample_latency_ms=(end-(start-native_samples/16000+output_samples/16000))*1000))
  output_samples+=len(frame)//2
 rows.append(dict(seq=seq,scheduled=received,started=began,finished=end,process_ms=(end-began)*1000,latency_ms=(end-received)*1000))
asr=None;asr_rows=[];asr_stop=threading.Event();asr_thread=None
if a.asr:
 from GuideBot.conversation.processing.wake import ASRWakeDetector,DEFAULT_ASR
 asr=ASRWakeDetector(DEFAULT_ASR,keywords=('小波',))
 def recognize():
  index=0;deadline=time.monotonic()
  while not asr_stop.is_set():
   samples=np.frombuffer(pcm,'<i2');offset=(index*16000)%max(1,len(samples)-32000)
   started=time.monotonic()
   try:asr._recognize_spans(samples[offset:offset+32000])
   except Exception as error:errors.append('ASR: '+str(error));return
   asr_rows.append((time.monotonic()-started)*1000);index+=1;deadline+=1
   asr_stop.wait(max(0,deadline-time.monotonic()))
 asr_thread=threading.Thread(target=recognize,daemon=True)
worker=CaptureWorker(process,lambda e:errors.append(str(e)),stats,capacity=int(8.192/period));worker.start()
if asr_thread is not None:asr_thread.start()
start=time.monotonic();cpu=time.process_time()
for i in range(len(pcm)//frame_bytes):
 due=packet_due(i)
 delay=due-time.monotonic()
 if delay>0:time.sleep(delay)
 if not worker.offer(i,np.frombuffer(pcm[i*frame_bytes:(i+1)*frame_bytes],dtype='<i2'),due):break
worker.close();elapsed=time.monotonic()-start
cpu=time.process_time()-cpu
asr_stop.set()
if asr_thread is not None:asr_thread.join(timeout=30)
if asr is not None:asr.close()
frontend.close()
def distribution(key,data=None):
 values=np.array([r[key] for r in (rows if data is None else data)]);return {k:float(v) for k,v in zip(['p50','p95','p99','max'],np.percentile(values,[50,95,99,100]))}
result=dict(output_pcm_sha256=output_hash.hexdigest(),packet_ms=a.packet_ms,native_transport_ms=a.transport_ms,output_20ms_count=len(outputs),output_20ms_ready_latency_ms=distribution('first_packet_ready_latency_ms',outputs),modeled_first_sample_latency_ms=distribution('first_sample_latency_ms',outputs),asr_jobs=len(asr_rows),asr_ms=asr_rows,seconds=elapsed,cpu_percent=cpu/elapsed*100,frames=len(rows),errors=errors,stats=stats,process_ms=distribution('process_ms'),latency_ms=distribution('latency_ms'),over_16ms=sum(r['process_ms']>16 for r in rows),over_100ms=sum(r['latency_ms']>100 for r in rows),rows=rows,outputs=outputs)
Path(a.output).write_text(json.dumps(result));print(json.dumps({k:v for k,v in result.items() if k not in ('rows','outputs')}))
