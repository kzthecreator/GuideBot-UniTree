"""Find a sentence boundary and rebase prepared gestures onto the audio suffix."""
import audioop
import re

from GuideBot.actions.timing import compile_intent

SENTENCE_PREROLL_S = 0.25


def sentence_start(text, anchors, played_s, pcm=None, *, resume_points=None):
    if resume_points is not None:
        from GuideBot.task.guide.resume_points import cached_sentence_start
        duration = len(pcm)/48000 if pcm is not None else None
        return cached_sentence_start(text, resume_points, played_s, duration)
    offset_s, text_offset = 0.0, 0
    for boundary in re.finditer(r'[。！？；.!?;]+\s*', text):
        anchor = next((anchor for anchor in anchors
                       if anchor['text_offset'] >= boundary.end()), None)
        if anchor is None or anchor['start'] > played_s:
            break
        if anchor['start'] > offset_s:
            offset_s = anchor['start']
            text_offset = boundary.end()
    opening = re.match(r'[^。！？；.!?;]+[。！？；.!?;]*', text[text_offset:].lstrip())
    start = max(0.0, offset_s - SENTENCE_PREROLL_S)
    if pcm is not None and offset_s:
        # Look for a quiet cut before the first word's estimated onset.
        first = round(start * 24000)
        last = min(round((offset_s - .025) * 24000), len(pcm) // 2 - 240)
        windows = [(audioop.rms(pcm[i * 2:(i + 240) * 2], 2), i)
                   for i in range(first, last + 1, 120)]
        if windows:
            quietest = min(level for level, _ in windows)
            start = next(i / 24000 for level, i in windows if level <= max(quietest * 1.2, 8))
    return round(start * 24000) / 24000, opening.group() if opening else ''


def remaining_gestures(segment, offset_s, catalog):
    anchors = {anchor['index']: anchor for anchor in segment['anchors']}
    plans = []
    for original in segment['plans']:
        plan=original
        if offset_s>0 and not plans:
            # A question may end in a different pose; do not assume the interrupted exit frame.
            plan=dict(original,transition_s=1.)
        timing = compile_intent(catalog.assets[plan['action']], plan['keyframes'],
                                anchors, plan.get('hold_s', 0.0),allow_negative_start=True,transition_s=plan.get('transition_s',.5),
                                minimum_transition_s=(plan['transition_s'] if plan.get('transition_s',.5)<.5 else .5))
        if timing['start_s'] >= offset_s:
            plans.append(plan)
    shifted = [dict(anchor, start=max(0.0, anchor['start'] - offset_s))
               for anchor in segment['anchors']]
    result = dict(segment, anchors=shifted, plans=plans)
    # Resume points belong to the original cached audio, not this gesture suffix.
    result.pop('resume_points', None)
    return result


def transition_text(point, opening):
    if not opening:
        return None
    topics = (
        (('华音', '智能会议系统'), '华音科技的智能会议系统'),
        (('主导产业', '产业方向', '重点发力'), '园区重点发展的几个产业'),
        (('人才公寓', '生活配套', '邻里中心'), '园区的生活配套'),
        (('企业墙', '进驻企业', '产品'), '园区企业和他们的产品'),
        (('联络站', '人大代表'), '人大代表联络站'),
        (('沙盘', '区位', '总占地'), '园区的整体情况'),
    )
    for words, topic in topics:
        if any(word in opening for word in words):
            return f'我们接着看看{topic}。'
    return f'我们接着讲{point}这部分。'
