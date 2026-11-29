"""Speech timing policy. No geometry or kinematic duration estimates."""
import math

# Cut online audio at confirmed punctuation ends; offline preparation aligns full audio.
ALIGNMENT_OPTIONS = dict(window=120., step=.5, tail=.1, resync_every=0., final_repair=False, punctuation_window=True)
BACKEND_OPTIONS = dict(threads=1, reuse_predictor=True, quantized=False, count_offset=-1)

TRANSITION_S = 1.0
DEADLINE_GUARD_S = .1  # Includes the native 50 ms deadline check; not motion time.


def phases(asset):
    meta = asset['metadata']
    profile = meta.get('timing_profile')
    core = 0.
    if asset['frames'] > 1:
        if profile:
            weights = profile['phase_weights']
            core = profile['minimum_total_ms']/1000 * weights['core']/sum(weights.values())
        else:
            core = meta['nominal_duration_ms']/1000
    hold = 0.
    if profile:
        # A fixed entry already covers part of the approved total. Only retain
        # a hold when needed for that floor; semantic holds are requested separately.
        hold = max(0., profile['minimum_total_ms']/1000-TRANSITION_S-core)
    return TRANSITION_S, math.ceil(core*1000)/1000, math.ceil(hold*1000)/1000


def compile_intent(asset, keyframes, anchors, hold_s=0., *, allow_negative_start=False):
    """Fit one uniform core scale to speech keyframes, never below approval."""
    entry, minimum, saved_hold = phases(asset)
    points = asset['points']
    times = asset['metadata'].get('keyframe_times_ms')
    if not times:
        times = [0.]
        for duration,_ in points[1:]:
            times.append(times[-1]+duration)
    first, last = times[0], times[-1]
    weights = asset['metadata'].get('timing_profile', {}).get('frame_weights')
    if weights:
        positions = [0.]
        for weight in weights:
            positions.append(positions[-1]+weight/sum(weights))
    else:
        positions = [(t-first)/(last-first) if last > first else 0. for t in times]
    fractions = [positions[row['frame']] for row in keyframes]
    targets = [anchors[row['unit']]['start'] for row in keyframes]
    core = minimum
    if len(targets) > 1:
        span = fractions[-1]-fractions[0]
        if span <= 0:
            raise ValueError('keyframes_not_increasing')
        fitted = (targets[-1]-targets[0])/span
        if fitted + .001 < minimum:
            raise ValueError('keywords_too_close_for_approved_core')
        core = max(minimum, fitted)
    arrival = targets[0]-fractions[0]*core
    if any(abs(arrival+fraction*core-target) > .025 for fraction,target in zip(fractions,targets)):
        raise ValueError('inconsistent_keyframe_timing')
    start = arrival-entry
    hold = max(saved_hold, hold_s)
    end = arrival+core+hold
    if (start < 0 and not allow_negative_start) or end+DEADLINE_GUARD_S > 300 or core > 600:
        raise ValueError('intent_outside_playback_window')
    return dict(start_s=start, arrival_s=arrival, end_s=end,
                transition_s=entry, core_s=core, hold_s=hold,
                deadline_s=end+DEADLINE_GUARD_S)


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
