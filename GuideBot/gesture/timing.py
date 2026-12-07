"""Speech timing policy. No geometry or kinematic duration estimates."""
import math

# Cut online audio at confirmed punctuation ends; offline preparation aligns full audio.
ALIGNMENT_OPTIONS = dict(window=120., step=.5, tail=.1, resync_every=0., final_repair=False, punctuation_window=True)
BACKEND_OPTIONS = dict(threads=1, reuse_predictor=True, quantized=False, count_offset=-1)

from .core_timing import TRANSITION_S, minimum_core_ms, compile_core
DEADLINE_GUARD_S = .1  # Native submission margin, not motion transition time.


def phases(asset, *, realtime=False):
    from .core_timing import REALTIME_TRANSITION_S
    return (REALTIME_TRANSITION_S if realtime else TRANSITION_S), minimum_core_ms(asset['metadata'], asset['frames'])/1000., 0.


def compile_intent(asset, keyframes, anchors, hold_s=0., *, allow_negative_start=False, transition_s=TRANSITION_S, minimum_transition_s=TRANSITION_S):
    """Compile independent anchors using an explicit offline or realtime entry."""
    return compile_core(asset,keyframes,anchors,hold_s,allow_negative_start,transition_s,minimum_transition_s)


GRACE_SUBMIT_LEAD_S = .1
UNKNOWN_SENTENCE_FRESHNESS_S = 1.0
UNKNOWN_SENTENCE_SUBMIT_S = .25


def sentence_window_s(text, units, anchors, unit):
    """Known same-sentence horizon and whether its terminal unit is aligned.

    A later known unit start is a lower bound on the eventual sentence end.
    It is enough evidence to admit a whole trajectory without waiting for the
    entire sentence. Commas stay soft; hard punctuation fences the search.
    """
    offset = units[unit]['text_offset']
    boundary = None
    for i in range(offset, len(text)):
        char = text[i]
        if char in '。！？!?；;\n' or (char == '.' and
                not (i and i+1 < len(text) and text[i-1].isalnum() and text[i+1].isalnum())):
            boundary = i
            break
    limit = boundary if boundary is not None else len(text)
    indices = [i for i,u in enumerate(units) if offset <= u['text_offset'] < limit]
    known = [i for i in indices if i in anchors]
    if not known:
        return None, False
    row = anchors[known[-1]]
    end = row.get('end', row['start']) if row.get('has_end', True) else row['start']
    if type(end) not in (int, float) or not math.isfinite(end) or end < row['start']:
        end = row['start']
    complete = boundary is not None and known[-1] == indices[-1]
    if boundary is not None and not complete:
        following = [anchors[i]['start'] for i,u in enumerate(units)
                     if u['text_offset'] > boundary and i in anchors]
        if following:
            # A following sentence is already audible by this timestamp;
            # missing trailing words must not keep the old sentence eligible.
            return float(min(following)), True
    return float(end), complete


def grace_timing(timing, earliest_start_s, scope_end_s, *, scope_complete=True, playhead_s=None):
    """Start within the anchor's sentence, then finish every original phase.

    Sentence eligibility is separate from physical occupancy: core and hold
    may cross the sentence end, but the scheduler protects later reservations.
    All speech anchors get the SAME shift; core scaling stays unchanged.
    """
    shift = max(0., earliest_start_s-timing['start_s'])
    if timing['deadline_s']+shift > 300:
        raise ValueError('intent_outside_playback_window')
    if scope_end_s is None:
        raise ValueError('anchor_grace_boundary_pending')
    uncertain = timing['start_s']+shift >= scope_end_s and not scope_complete
    if timing['start_s']+shift >= scope_end_s:
        if scope_complete:
            raise ValueError('anchor_grace_scope_exceeded')
        if playhead_s is None:
            raise ValueError('anchor_grace_boundary_pending')
        if playhead_s-scope_end_s > UNKNOWN_SENTENCE_FRESHNESS_S:
            raise ValueError('anchor_grace_alignment_stale')
        # Unknown end is not an expired end. With fresh same-sentence
        # evidence, allow imminent submission, not speculative distant slots.
        if timing['start_s']+shift-playhead_s > UNKNOWN_SENTENCE_SUBMIT_S:
            raise ValueError('anchor_grace_boundary_pending')
    result = dict(timing)
    for key in ('start_s', 'arrival_s', 'end_s', 'deadline_s'):
        result[key] += shift
    result.update(alignment_mode='sentence_grace', anchor_shift_s=shift,
                  original_start_s=timing['start_s'], scope_end_s=scope_end_s,
                  scope_complete=scope_complete,
                  scope_rule='recent_sentence_evidence' if uncertain else 'start_before_sentence_end')
    return result
