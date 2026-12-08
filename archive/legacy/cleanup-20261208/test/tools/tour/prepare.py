"""Register verified tour audio; never starts hardware or plays audio."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from GuideBot.task.guide.assets import CONFIG, plan
from GuideBot.task.guide.registration import prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=CONFIG)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--gestures', action='store_true', help='Explicitly preplan quote-keyframe gestures with DeepSeek and local GPU alignment')
    args = parser.parse_args()
    if args.dry_run:
        result = prepare(args.config, dry_run=True)
    elif plan(args.config)['speech']['model'] == 'seeduplex-1.2.6.1':
        result = prepare(args.config)
    else:
        from GuideBot.conversation.knowledge import load_secret
        from GuideBot.conversation.providers.stepfun.tts import StepFunTTS
        client = StepFunTTS(load_secret())
        try:
            result = prepare(args.config, client=client)
        finally:
            client.close()
    if args.gestures and not args.dry_run:
        if plan(args.config)['speech']['model'] == 'seeduplex-1.2.6.1':
            from GuideBot.task.guide.assets import load_bundle
            from GuideBot.task.guide.gestures import load_gestures
            gestures = load_gestures(load_bundle(args.config))
            if gestures is None:
                raise ValueError('Imported tour has no prepared gestures')
            result['gestures'] = dict(segments=len(gestures['segments']),
                actions=sum(len(s['plans']) for s in gestures['segments'].values()))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        from GuideBot.task.guide.assets import load_bundle
        from GuideBot.task.guide.gestures import prepare_gestures
        from GuideBot.actions.catalog import Catalog
        from GuideBot.actions.semantic_planner import SemanticPlanner
        catalog=Catalog()
        planner=SemanticPlanner(catalog,mode='preplan')
        try:
            result['gestures']=prepare_gestures(load_bundle(args.config),planner,catalog=catalog)
        finally:
            planner.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
