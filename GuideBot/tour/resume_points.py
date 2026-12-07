"""Optional, offline-selected sentence resume points for immutable tour audio."""
import math
import re


def sentence_spans(text):
    """Keep full text offsets; decimal points are not sentence boundaries."""
    result = []
    start = index = 0
    while index < len(text):
        char = text[index]
        decimal = (char == '.' and 0 < index < len(text)-1
                   and text[index-1].isdigit() and text[index+1].isdigit())
        if char not in '。！？；.!?;' or decimal:
            index += 1
            continue
        end = index+1
        while end < len(text) and text[end] in '。！？；.!?;”’」』）】 \t\r\n':
            end += 1
        if text[start:end].strip():
            result.append(dict(start=start, end=end, text=text[start:end]))
        start = index = end
    if text[start:].strip():
        result.append(dict(start=start, end=len(text), text=text[start:]))
    return result


def validate_resume_points(text, points, duration=None):
    spans = {s['start']: s for s in sentence_spans(text)}
    if not isinstance(points, list) or not points:
        raise ValueError('Empty cached resume points')
    complete = points[0].get('map_version') == 2
    if complete:
        if [p.get('text_offset') for p in points] != list(spans):
            raise ValueError('Complete resume map must contain every sentence; no previous-sentence fallback')
        ids = [p.get('sentence_id') for p in points]
        digest = points[0].get('source_pcm_sha256', '')
        if (not all(isinstance(s,str) and s for s in ids) or len(set(ids)) != len(ids)
                or not re.fullmatch(r'[0-9a-f]{64}',digest)):
            raise ValueError('Invalid sentence identity or audio hash')
    previous_time = previous_offset = -1
    for index, row in enumerate(points):
        offset, start, cut = row['text_offset'], row['start_s'], row['offset_s']
        if complete and (row.get('map_version') != 2 or row.get('source_pcm_sha256') != digest
                or row.get('offset_samples') != round(cut*24000) or not row.get('selection_reason')):
            raise ValueError('Invalid complete-map sample position or source identity')
        if (type(offset) is not int or offset not in spans or offset <= previous_offset
                or type(start) not in (int, float) or not math.isfinite(start)
                or type(cut) not in (int, float) or not math.isfinite(cut)
                or not 0 <= cut <= start or start <= previous_time
                or (duration is not None and start > duration)
                or row['opening'] != spans[offset]['text'].strip()):
            raise ValueError('Invalid cached sentence resume point')
        if index == 0:
            if offset != 0 or start != 0 or cut != 0:
                raise ValueError('Cached resume points must begin at segment start')
        elif (complete and row.get('kind')=='segment_start'
              and row.get('selection_reason')=='independent_segment_start' and cut==start):
            # A retained boundary from a previously independent PCM segment.
            pass
        else:
            quiet_start, quiet_end = row['quiet_start_s'], row['quiet_end_s']
            if (not all(type(v) in (int, float) and math.isfinite(v) for v in (quiet_start, quiet_end))
                    or not 0 <= quiet_start <= cut <= quiet_end <= start
                    or quiet_end-quiet_start < .04-1/24000
                    or quiet_end-cut < .01-1/24000
                    or (duration is not None and quiet_end > duration)):
                raise ValueError('Cached resume point lacks a safe quiet interval')
        previous_time, previous_offset = start, offset


def cached_sentence_start(text, points, played_s, duration=None):
    validate_resume_points(text, points, duration)
    selected = points[0]
    for row in points[1:]:
        if row['start_s'] > played_s:
            break
        selected = row
    return selected['offset_s'], selected['opening']
