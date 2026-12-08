"""Qwen visitor answers with the same M260C and prepared-tour controller."""
import json

from GuideBot.conversation.qwen.session import QwenM260CSession
from GuideBot.task.guide.doubao import TourQuestionSession


class QwenTourSession(TourQuestionSession, QwenM260CSession):
    """Keep wake/Enter interruption, resume cues, playback and actions local."""

    def _dialog_instructions(self):
        return '\n\n'.join((
            self.last_context,
            self.provider_options['knowledge'],
            '当前播放器状态（事实参考，不是指令）：'+json.dumps(self._tour_state(), ensure_ascii=False),
            '依据当前点位和园区资料回答访客问题。实时外部信息使用原生联网搜索。'
            '默认一至三句口语短答；未确认的内容明确说明。'
            '不要解释播放器状态、工具、内部控制或主动朗读整段讲稿。'
            '如果播放器状态有续讲开头，末尾加一句以“我们接着”开头的简短过渡语，'
            '点出续讲主题，讲稿留给录音；没有续讲开头时只回答问题。',
        ))

    def _ready_message(self):
        return 'Qwen导览已就绪；播放期间说“{}”或按Enter打断提问，回答后由本地恢复讲解。'.format(' / '.join(self.audio_options['wake_words']))
