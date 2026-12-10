"""Locate the fixed non-interruptible departure tail in verified timestamps."""
MARKER = '接下来，我们来看园区入驻企业的情况。'


def tail_start(data):
    offset = data['text'].find(MARKER)
    if offset < 0:return None  # Edited script: keep interruption enabled.
    unit = next((u for u in data['units'] if u['text_offset'] >= offset), None)
    return unit['start'] if unit else None
