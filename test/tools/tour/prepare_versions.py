"""Check or register the active tour without cloud calls or hardware.

Compatibility entry retained after removal of the StepFun tour version.
"""
import argparse
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from GuideBot.task.guide.assets import CONFIG, load_bundle
from GuideBot.task.guide.gestures import load_gestures
from GuideBot.task.guide.registration import prepare

def verify(config=CONFIG):
    bundle = load_bundle(config)
    gestures = load_gestures(bundle)
    if gestures is None:
        raise ValueError('Prepared tour gestures are missing')
    points = []
    for point in bundle['definition']['points']:
        count = sum(len(gestures['segments'][s['key']]['plans']) for s in point['segments'])
        points.append(dict(id=point['id'], segments=len(point['segments']), actions=count,
                           duration_s=sum(bundle['audio'][s['key']]['duration_s'] for s in point['segments'])))
    return bundle, dict(config=str(config), bundle_id=bundle['definition']['bundle_id'],
                        speech=bundle['definition']['speech'], points=points)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not args.check:
        prepare(CONFIG)
    print(json.dumps(dict(current=verify(CONFIG)[1]), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
