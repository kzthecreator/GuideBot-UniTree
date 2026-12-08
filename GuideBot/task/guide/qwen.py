"""Qwen visitor answers with the same M260C and prepared-tour controller."""
import json

from GuideBot.conversation.providers.qwen.session import QwenM260CSession
from GuideBot.task.guide.doubao import TourQuestionSession


class QwenTourSession(TourQuestionSession, QwenM260CSession):
    """Keep wake/Enter interruption, resume cues, playback and actions local."""

    def _ready_message(self):
        return 'Qwen导览已就绪；播放期间说“{}”或按Enter打断提问，回答后由本地恢复讲解。'.format(' / '.join(self.audio_options['wake_words']))
