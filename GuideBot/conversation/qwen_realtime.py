"""Qwen-Audio 3.1 WebSocket adapter; mono 16k input and mono 24k output."""
import base64
import json
import os
from pathlib import Path
import re
import uuid

from dotenv import dotenv_values

MODEL = 'qwen-audio-3.1-realtime-flash'
VOICE = 'longanqian_v3.1'


def settings():
    path=Path(os.getenv('QWEN_CONFIG_FILE', str(Path(os.getenv('XDG_CONFIG_HOME',str(Path.home()/'.config')))/'guidebot/qwen.env')))
    values=dotenv_values(path,interpolate=False) if path.is_file() else {}
    def get(name,default=''):
        return (os.getenv(name) or values.get(name) or default).strip()
    key=get('QWEN_API_KEY')
    if not key:raise ValueError('请先在 {} 填写 QWEN_API_KEY'.format(path))
    region=get('QWEN_REGION','cn-beijing')
    if region not in ('cn-beijing','ap-southeast-1'):
        raise ValueError('QWEN_REGION must be cn-beijing or ap-southeast-1')
    workspace=get('QWEN_WORKSPACE_ID')
    if workspace and not re.fullmatch(r'[A-Za-z0-9_-]+',workspace):
        raise ValueError('QWEN_WORKSPACE_ID must be an ID, not a name or URL')
    host=(workspace+'.'+region+'.maas.aliyuncs.com' if workspace else
          'dashscope.aliyuncs.com' if region=='cn-beijing' else 'dashscope-intl.aliyuncs.com')
    return dict(secret=key,region=region,workspace_id=workspace,model=MODEL,voice=VOICE,
                url='wss://'+host+'/api-ws/v1/realtime?model='+MODEL)


class QwenDialogue:
    """Normalize provider events; native search stays entirely provider-side."""
    def __init__(self,ws,*,trace=None,wire=None,secret='',turn_mode='smart_turn_v2',
                 speech_rate=1.,enable_search=True,tools=None,tool_handler=None):
        if turn_mode not in ('server_vad','smart_turn_v2',None):raise ValueError('Unsupported Qwen turn mode')
        if not .5<=speech_rate<=2.:raise ValueError('Qwen speech_rate must be .5..2')
        self.ws,self.trace,self.wire=ws,trace,wire
        self.tools=tools;self.tool_handler=tool_handler
        self.tool_calls={};self.finished_calls=set();self.tool_rounds=0
        self.secret=secret;self.turn_mode=turn_mode;self.speech_rate=speech_rate
        self.enable_search=enable_search;self.muted=True;self.submitted=False
        self.phase=0;self.response_id=None;self.input_samples=0;self.output_samples=0

    def redact(self,value):
        if isinstance(value,str):return value.replace(self.secret,'<REDACTED>') if self.secret else value
        if isinstance(value,list):return [self.redact(v) for v in value]
        if isinstance(value,dict):return {k:('<REDACTED>' if any(w in k.lower() for w in ('api_key','authorization','secret','access_token')) else self.redact(v)) for k,v in value.items()}
        return value

    def observe(self,event):
        if self.trace and event.get('type')!='response.audio.delta':
            self.trace('qwen.cloud.'+event.get('type','unknown'),provider_event=self.redact(event))

    async def emit(self,kind,**fields):
        await self.ws.send(json.dumps(dict(event_id='evt_'+uuid.uuid4().hex,type=kind,**fields),ensure_ascii=False))

    async def initialize(self,instructions,selected_voice=VOICE):
        while True:
            e=json.loads(await self.ws.recv());self.observe(e)
            if e['type']=='error':raise RuntimeError('Qwen initialization: '+str(self.redact(e.get('error',{}))))
            if e['type']=='session.created':
                detection=None if self.turn_mode is None else dict(type=self.turn_mode,threshold=.5)
                if self.turn_mode=='server_vad':detection['silence_duration_ms']=800
                cfg=dict(modalities=['text','audio'],instructions=instructions,voice=selected_voice,
                    speech_rate=self.speech_rate,input_audio_format='pcm',output_audio_format='pcm',
                    turn_detection=detection,enable_search=self.enable_search,max_history_turns=50)
                if self.tools:cfg['tools']=self.tools
                if self.enable_search:cfg['search_options']=dict(enable_source=True)
                await self.emit('session.update',session=cfg)
            elif e['type']=='session.updated':
                cfg=e['session']
                if cfg.get('model',MODEL)!=MODEL:raise RuntimeError('Qwen returned a different model')
                if self.turn_mode is not None and (cfg.get('turn_detection') or {}).get('type')!=self.turn_mode:
                    raise RuntimeError('Qwen did not confirm requested automatic turn mode')
                if self.turn_mode is None and cfg.get('turn_detection') not in (None,{}):
                    raise RuntimeError('Qwen did not confirm manual submission')
                for field in ('input_audio_format','output_audio_format'):
                    if cfg.get(field,'pcm')!='pcm':raise RuntimeError('Qwen returned unexpected audio format')
                if cfg.get('enable_search') is False and self.enable_search:
                    raise RuntimeError('Qwen disabled requested native search')
                return e

    async def send(self,message):
        e=json.loads(message);kind=e['type']
        if kind=='input_audio_unmute.commit':
            self.muted=False;self.submitted=False;self.phase+=1
            # Clear is ignored by automatic Qwen modes; no synthetic commit/clear.
            if self.turn_mode is None:await self.emit('input_audio_buffer.clear')
        elif kind=='input_audio_mute.commit':self.muted=True
        elif kind=='input_audio_buffer.append':
            if self.muted or self.submitted:raise RuntimeError('Qwen input outside listening')
            pcm=base64.b64decode(e['audio'],validate=True)
            if not pcm or len(pcm)%2:raise ValueError('Invalid Qwen PCM16 frame')
            await self.emit(kind,audio=e['audio'])
            self.input_samples+=len(pcm)//2
            if self.wire:self.wire(pcm,len(pcm)//2,self.phase)
        elif kind=='input_audio_buffer.commit':
            if self.turn_mode is not None or self.muted or self.submitted:
                raise RuntimeError('Explicit commit requires active Qwen manual input')
            self.submitted=True;await self.emit(kind);await self.emit('response.create')
        elif kind=='speech_text_buffer.commit':
            await self.emit('conversation.item.create', item=dict(type='message', role='user',
                content=[dict(type='input_text', text='请原样说：'+e['text'])]))
            await self.emit('response.create', response=dict(modalities=['text','audio'],
                instructions='只原样说出用户要求的句子，不加其他内容。'))
        elif kind=='response.cancel':
            if getattr(self, 'response_active', False):await self.emit(kind)
        else:raise ValueError('Unsupported shared Qwen event: '+kind)

    async def recv(self):
        while True:
            e=json.loads(await self.ws.recv());self.observe(e);kind=e['type']
            rid=e.get('response_id',self.response_id)
            if kind=='error':return json.dumps(self.redact(e),ensure_ascii=False)
            if self.tool_handler and kind=='response.function_call_arguments.done':
                self._remember_tool(e)
                return json.dumps(dict(type=kind,items=[],pending_search=True))
            if self.tool_handler and kind=='response.output_item.done':
                if (e.get('item') or {}).get('type')=='function_call':self._remember_tool(e['item'])
                continue
            if kind=='response.created':
                self.response_active=True
                self.response_id=e['response']['id']
                return json.dumps(dict(type=kind,response_id=self.response_id))
            if kind=='response.audio.delta':
                self.output_samples+=len(base64.b64decode(e['delta']))//2
                return json.dumps(dict(type='response.output_audio.delta',delta=e['delta'],response_id=rid))
            if kind in ('response.audio_transcript.delta','response.text.delta'):
                return json.dumps(dict(type='response.output_text.delta',delta=e.get('delta',''),response_id=rid))
            if kind in ('response.audio_transcript.done','response.text.done'):
                return json.dumps(dict(type='response.output_text.done',text=e.get('transcript') or e.get('text',''),response_id=rid),ensure_ascii=False)
            if kind=='response.done':
                self.response_active=False
                response=e.get('response',{});status=response.get('status','completed')
                if self.tool_handler:
                    for item in response.get('output',[]):
                        if item.get('type')=='function_call':self._remember_tool(item)
                    if self.tool_calls and status=='completed':
                        if await self._tool_results():
                            return json.dumps(dict(type='response.output_audio.done',response_id=response.get('id',rid),status='completed'))
                        continue
                if status not in ('completed','incomplete','cancelled'):
                    raise RuntimeError('Qwen response status: '+str(status))
                return json.dumps(dict(type='response.output_audio.done',response_id=response.get('id',rid),status=status))
            if kind=='input_audio_buffer.committed':return json.dumps(e)
            if kind=='input_audio_buffer.speech_started':
                return json.dumps(dict(type='conversation.item.input_audio_transcription.started',item_id=e.get('item_id')))
            if kind.startswith('conversation.item.input_audio_transcription.'):
                return json.dumps(e,ensure_ascii=False)

    def _remember_tool(self, item):
        call_id=item.get('call_id')
        if call_id and call_id not in self.finished_calls:self.tool_calls[call_id]=item

    async def _tool_results(self):
        self.tool_rounds+=1
        if self.tool_rounds>8:raise RuntimeError('Qwen tool round limit exceeded')
        finish_response=False
        for call_id,item in list(self.tool_calls.items()):
            try:
                args=json.loads(item.get('arguments') or '{}')
                if not isinstance(args,dict):raise ValueError('Arguments must be an object')
                result=self.tool_handler(item.get('name'),args)
            except (ValueError,TypeError,KeyError):
                result=dict(ok=False,error='invalid_tool_arguments')
            result=dict(result)
            finish_response=bool(result.pop('_finish_response',False)) or finish_response
            await self.emit('conversation.item.create',item=dict(type='function_call_output',
                call_id=call_id,output=json.dumps(result,ensure_ascii=False)))
            self.finished_calls.add(call_id);del self.tool_calls[call_id]
        if not finish_response:await self.emit('response.create')
        return finish_response

    async def close(self):await self.ws.close()
