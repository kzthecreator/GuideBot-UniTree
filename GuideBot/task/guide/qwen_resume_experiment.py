"""Opt-in speech-only trial: tool-selected resume on original complete point WAVs."""
import json
from pathlib import Path
from GuideBot.task.guide.qwen import QwenTourSession
from GuideBot.task.guide.resume_planner import ResumePlanner, TOOL
from GuideBot.task.guide.assets import wav_info
from GuideBot.asset_store import legacy_scene_path as scene_path

AUDIO=Path(__file__).resolve().parents[3]/'assets/audio'


def experiment_bundle(bundle):
    points=[];audio={}
    for original in bundle['definition']['points']:
        point=dict(original);key=point['id']
        planner=ResumePlanner(scene_path(key)/'timestamps.json')
        if planner.text!=point['script']:raise ValueError('Point transcript changed: '+key)
        point['segments']=[dict(key=key,text=point['script'],start=0,end=len(point['script']))]
        audio[key]=wav_info((scene_path(key)/'audio.wav').read_bytes(),max_duration_s=600);points.append(point)
    definition=dict(bundle['definition'],points=points,bundle_id='qwen-function-resume-experiment')
    return dict(definition=definition,path=AUDIO.parent,audio=audio,max_duration_s=600,
                audio_paths={p['id']:scene_path(p['id'])/'audio.wav' for p in points})


class QwenResumeExperiment(QwenTourSession):
    resume_pause_s=0.0

    def __init__(self,*args,**kwargs):
        self.planners={};self.playback_offset=0.0;self.answer_audio_since_context=False
        super().__init__(*args,**kwargs)
        self.planners={p['id']:ResumePlanner(scene_path(p['id'])/'timestamps.json') for p in self.tour.points}

    @property
    def planner(self):
        return self.planners[self.tour.point['id']]

    def _capture_resume_point(self):
        if self.tour.phase!='NARRATING':return
        if self.tour.output_id:
            played=self.playback_offset+self.speaker.estimated_played_seconds(self.tour.output_id)
        else:
            played=getattr(self.planner,'played_s',self.playback_offset)
        token=self.planner.interrupt(played)
        self.report('tour.planner.interrupted','已冻结本次打断位置。',point_id=self.tour.point['id'],
                    estimated_played_s=played,interruption_id=token)

    def _dialog_instructions(self):
        planner=self.planner
        return self.base_prompt+'\n\n'+self.qwen['knowledge']+'\n\n'+(AUDIO.parents[1]/'GuideBot/task/guide/config/resume_planner_prompt.md').read_text(encoding='utf-8')+'\n'+json.dumps(dict(
            point_id=self.tour.point['id'],point_name=self.tour.point['name'],
            interruption_id=planner.interruption_id),ensure_ascii=False)

    def _qwen_tools(self):
        return [TOOL]

    def _qwen_tool_handler(self):
        return self._tool

    def _tool(self,name,args):
        if name!='tour_resume':return dict(ok=False,error='unknown_tool')
        if set(args)-{'action','interruption_id','boundary_id'}:return dict(ok=False,error='invalid_arguments')
        result=self.planner.call(**args)
        if args.get('action')=='context' and result.get('ok'):self.answer_audio_since_context=False
        self.report('tour.planner.function','续播函数调用。',action=args.get('action'),result=result)
        if args.get('action')=='plan' and result.get('ok') and self.answer_audio_since_context:
            result=dict(result,_finish_response=True)
        return result

    def on_event(self,event):
        if event.get('type')=='response.audio.delta':self.answer_audio_since_context=True
        return super().on_event(event)

    def _resume_transition(self,reply_text):
        return None  # The model owns the natural spoken transition in this trial.

    async def _finish_question(self):
        if (self.last_snapshot['interaction']=='INTERRUPT_PENDING' and
                self.tour.phase=='NARRATING' and self.planner.selected is None):
            await self._tour_event('planner_pause')
            self.report('tour.planner.no_plan','未收到有效续播计划；暂停讲稿，请检查日志。')
        await super()._finish_question()

    def _narration(self,key):
        planner=self.planners.get(key)
        self.playback_offset=(planner.selected['audio_offset_s'] if planner and planner.selected else 0.)
        return self.playback_offset,None

    def _dispatch(self,kind,**fields):
        if kind=='planner_pause':kind='pause'
        if kind in {'play_point','stop'}:
            for planner in self.planners.values():planner.cancel()
            self.playback_offset=0.
        super()._dispatch(kind,**fields)
