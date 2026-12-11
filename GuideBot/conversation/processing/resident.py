"""Competition-owned heavy acoustic models; stage streams never share history."""
import threading
import os
import time
from pathlib import Path


class Borrowed:
    def __init__(self,value):object.__setattr__(self,'value',value)
    def __getattr__(self,name):return getattr(self.value,name)
    def __setattr__(self,name,value):setattr(self.value,name,value)
    def close(self):
        # Callback owners are stage-local even though the native model survives.
        if hasattr(self.value,'summarize'):self.value.summarize()
        for name in ('on_event','on_far'):
            if hasattr(self.value,name):setattr(self.value,name,None)


class ResidentAudio:
    def __init__(self):
        self.model=None;self.model_path=None
        self.asr_loads=0
        self.denoisers={};self.echo=None;self.echo_threads=None;self.gain=None
        self.client=None;self.volume=None;self.client_lock=threading.Lock()

    def wake(self,options):
        from GuideBot.conversation.m260c import WakeWord
        path=str(Path(options['asr_model']).resolve())
        if self.model_path is not None and path!=self.model_path:raise ValueError('ASR model changed during competition')
        cold=self.model is None
        wake=WakeWord(options) if cold else WakeWord(options,model=self.model)
        if cold:self.asr_loads+=1
        self.model=wake.detector.model;self.model_path=path
        return wake

    def denoiser(self,slot,model):
        from .denoise import DPDFNet
        key=(slot,str(Path(model).resolve()))
        if any(k[0]==slot and k!=key for k in self.denoisers):raise ValueError('Denoising model changed during competition')
        if key not in self.denoisers:self.denoisers[key]=DPDFNet(Path(model))
        else:self.denoisers[key].reset()
        return self.denoisers[key]

    def frontend(self,options,tour):
        extra=dict(denoiser=self.denoiser('wake',options['denoise_model']))
        if options.get('listen_denoise'):extra['listen_denoiser']=self.denoiser('listen',options['denoise_model'])
        if options.get('listen_agc'):
            from .agc2 import AGC2
            if self.gain is None:self.gain=AGC2()
            else:self.gain.reset()
            extra['gain']=Borrowed(self.gain)
        if tour:
            from .frontend import MODEL
            from .reference import PlaybackEcho
            from .localvqe import installation
            threads=options.get('aec_threads',1)
            if self.echo is None:
                self.echo=PlaybackEcho(delay_ms=0,model=installation()/'models'/MODEL,threads=threads)
                self.echo_threads=threads
            elif threads!=self.echo_threads:raise ValueError('AEC threads changed during competition')
            self.echo.align_on_resume = options.get('question_after_stop', False)
            self.echo.reset_stage()
            extra['echo']=Borrowed(self.echo)
        return extra

    def speaker_client(self):
        with self.client_lock:
            if self.client is None:
                from GuideBot.robot.audio.runtime import load_audio_sdk
                initialize,AudioClient=load_audio_sdk();initialize(0,'eth0')
                client=AudioClient();client.SetTimeout(2);client.Init()
                code=client.SetVolume(100)
                if code!=0:raise RuntimeError('G1 SetVolume(100) failed: '+str(code))
                self.volume=client.GetVolume();self.client=client
            return self.client,self.volume

    def status(self):
        result=dict(asr_loaded=self.model is not None,asr_loads=self.asr_loads,denoiser_sessions=len(self.denoisers),
                    aec_loaded=self.echo is not None,speaker_sdk_ready=self.client is not None)
        result.update(pid=os.getpid(),cpu_seconds=time.process_time())
        try:
            for line in Path('/proc/self/smaps_rollup').read_text().splitlines():
                key=line.split(':',1)[0]
                if key in ('Rss','Pss','Swap'):result[key.lower()+'_mib']=round(int(line.split()[1])/1024,2)
        except OSError:pass
        return result

    def close(self):
        if self.echo is not None:self.echo.close();self.echo=None
        if self.gain is not None:self.gain.close();self.gain=None
        self.denoisers.clear();self.model=None;self.client=None
