"""Qwen visitor answers with the same M260C and prepared-tour controller."""
import asyncio
import json
from contextlib import asynccontextmanager

from GuideBot.conversation.providers.qwen.session import QwenM260CSession
from GuideBot.task.guide.doubao import TourQuestionSession
from GuideBot.task.guide.function_resume import FunctionResumeMixin
from GuideBot.task.guide.qwen_preconnection import QwenPreconnection


class QwenTourSession(TourQuestionSession, QwenM260CSession):
    """Keep wake/Enter interruption, resume cues, playback and actions local."""

    background_qwen = True

    def _decode(self, message):
        event = json.loads(message)
        if event.get('type') == 'error':
            detail = event.get('error') or {}
            if (detail.get('code') == 'invalid_value'
                    and detail.get('param') == 'response.create'
                    and detail.get('message') == 'Cannot create response while user is speaking.'):
                self.report('qwen.response_create_rejected', 'Qwen 拒绝生成回复，继续等待本轮事件。')
                return {'type': 'qwen.response_create_rejected'}
        return super()._decode(message)

    def _make_wait_prompt(self):
        from GuideBot.conversation.providers.qwen.wait_prompt import ConsultantWaitPrompt
        return ConsultantWaitPrompt(self.speaker, self.report)

    async def _dialogue(self):
        if not self.background_qwen:
            return await super()._dialogue()
        self.preconnection = QwenPreconnection(super()._connected_dialog, self.report)
        try:
            await super()._dialogue()
        finally:
            await self.preconnection.close()

    @asynccontextmanager
    async def _connected_dialog(self):
        yield self.preconnection

    async def _wake_tour(self, ws, state, rid, source):
        if self.background_qwen and state == 'wake':
            ws.reserve()
        await super()._wake_tour(ws, state, rid, source)

    async def _turns(self, ws, state):
        if not self.background_qwen or state != 'listen':
            return await super()._turns(ws, state)
        try:
            try:
                if ws.active is None:
                    await ws.acquire()
                instructions = self._dialog_instructions()
                if ws.instructions != instructions:
                    await ws.emit('session.update', session={'instructions': instructions})
                    ws.active[0].instructions = instructions
            except asyncio.TimeoutError:
                self.report('tour.qwen_connection_timeout', '问答连接尚未就绪，恢复讲解。')
                await self._play_retry_prompt()
                await self._finish_question()
                return 'wake'
            return await super()._turns(ws, state)
        finally:
            ws.release()

    def _ready_message(self):
        return 'Qwen导览已就绪；播放期间说“{}”或按Enter打断提问，回答后由本地恢复讲解。'.format(' / '.join(self.audio_options['wake_words']))


class QwenLocalResumeSession(FunctionResumeMixin, QwenTourSession):
    """Point 2 voice session with a locally selected recording cut."""

    def __init__(self, *args, scene_assets, **kwargs):
        cuts_path = scene_assets['point_2']['path'] / 'resume_cuts.json'
        cuts = json.loads(cuts_path.read_text())['cuts']
        self.resume_openings = {cut['text_offset']: cut['opening'] for cut in cuts}
        super().__init__(*args, scene_assets=scene_assets, **kwargs)
        self.base_prompt = self.base_prompt.split('## 续讲与函数调用规则', 1)[0]

    def _qwen_tools(self):
        return None

    def _qwen_tool_handler(self):
        return None

    async def _play_resume_fallback(self, spoken_reply):
        # Resume the recording directly even if the cloud reply omitted a bridge.
        pass

    def _capture_resume_point(self):
        if self.tour.phase != 'NARRATING':
            return
        super()._capture_resume_point()
        planner = self.planner
        cut = planner.previous_boundary()
        if cut['next_text'].startswith(('其中“一中心”', '三者同址')):
            overview = next((candidate for candidate in planner.available_boundaries()
                             if candidate['next_text'].startswith('园区构建了')), None)
            if overview is not None:
                cut = overview
        planner.selected = cut
        self.report('tour.local_resume_selected', '已锁定本地续讲切点。', **cut)

    def _dialog_instructions(self):
        scene = ('你正在香洲创港中心 Point 2 企业墙前做语音导览。'
                 '游客打断固定讲稿后，你回答问题，机器人随后从锁定的首句立即播放录音。')
        planner = self.planner
        cut = planner.selected
        if cut is None:
            return self.base_prompt + '\n' + scene

        offset = cut['text_offset']
        opening = self.resume_openings[offset]
        if cut.get('topic_id') == 'party_services' and not opening.startswith('“一中心”'):
            opening = '（主语是党群服务中心）' + opening
        return '\n\n'.join((
            self.base_prompt, scene,
            '已讲过的内容：' + planner.prefix,
            '机器人马上播放的唯一首句：' + opening,
            '## 答完如何接回讲稿\n'
            '用一到两句回答。讲稿未确认的现场咨询地点和接待安排，明确说暂时无法确认。'
            '同一条语音最后说一句过渡，回扣答案并点明锁定首句的对象。'
            '若首句省略主语，在过渡里补出机构名称。不要预告更后面的段落或照读续讲原文。'
            '进入致谢时，用一句话自然收尾。\n'
            '示例一：园区提供人才公寓等配套。刚提到人才公寓，接下来看看园区怎样为人才提供服务。\n'
            '示例二：今天的闭馆时间我暂时无法确认。我们也到了这次导览的尾声。',
        ))


class QwenParallelSearchResumeSession(QwenLocalResumeSession):
    """Point 2 local resume with the Task 1 search tool."""

    def __init__(self, *args, qwen, **kwargs):
        super().__init__(*args, qwen=dict(qwen, enable_search=False), **kwargs)

    def _qwen_tools(self):
        from GuideBot.task.consultant.parallel_search import PARALLEL_SEARCH_TOOL
        return [PARALLEL_SEARCH_TOOL]

    def _qwen_tool_handler(self):
        return self._search_public_information

    async def _search_public_information(self, name, arguments):
        from GuideBot.task.consultant.parallel_search import ParallelSearch
        search = ParallelSearch(url=self.provider_options['url'], secret=self.secret)
        result = await search.handle_tool(name, arguments)
        evidence = result.get('evidence', {})
        self.report('tour.parallel_search', '并行查询完成。', question=arguments.get('question'),
                    **{source: {'seconds': row['seconds'], 'error': row['result'].get('error'),
                                'tool': row['result'].get('tool')}
                       for source, row in evidence.items()})
        return result

    def _dialog_instructions(self):
        return (super()._dialog_instructions()
                + '\n需要核实天气、周边商户、驾车或其他公开事实时，'
                  '先调用 search_public_information，等结果再开口。'
                  '每轮最多调用一次，保留访客指定的地点、日期和范围。'
                  '直接用讲稿可回答的问题无需查询。')
