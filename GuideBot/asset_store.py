"""Validated scene recordings; no implicit synthesis during a competition."""
import hashlib
import json
from pathlib import Path

from GuideBot.configuration import REPO

SCENES = {'point_1': 'guide_point1_sandbox', 'point_2': 'guide_point2_company_wall'}


def scene_path(point_id):
    if point_id == 'point_0':
        return REPO / 'archive/legacy/audio/point0-before-merge-20261208'
    return REPO / 'assets/audio' / SCENES[point_id]


def legacy_scene_path(point_id):
    """Unmerged source for the explicitly retained three-point diagnostics."""
    if point_id == 'point_1':
        return REPO / 'archive/legacy/audio/point1-before-merge-20261208'
    return scene_path(point_id)


def action_signature(catalog):
    from GuideBot.configuration import read_prompt
    value = json.dumps({k:v['metadata'] for k,v in sorted(catalog.assets.items())}, sort_keys=True)
    return hashlib.sha256((value + read_prompt('actions/preplan_prompt.md')).encode()).hexdigest()


class AssetStore:
    def __init__(self, root=REPO / 'assets/audio'):
        self.root = Path(root)

    def get(self, ident):
        if Path(ident).name != ident:
            raise ValueError('Invalid asset ID')
        path = self.root / ident
        text = (path / 'text.txt').read_text(encoding='utf-8').strip()
        if not text or text == '请配置':
            raise ValueError('请配置讲稿：' + str(path / 'text.txt'))
        manifest = json.loads((path / 'asset.json').read_text())
        if manifest.get('status') != 'ready':
            raise ValueError('Recording is not ready: ' + ident)
        audio = path / 'audio.wav'
        if hashlib.sha256(audio.read_bytes()).hexdigest() != manifest.get('audio_sha256'):
            raise ValueError('Recording hash differs: ' + ident)
        if hashlib.sha256(text.encode()).hexdigest() != manifest.get('text_sha256'):
            raise ValueError('Recording text has changed: ' + ident)
        for filename, field in [('timestamps.json','timestamps_sha256'),('actions.json','actions_sha256')]:
            if manifest.get(field) and hashlib.sha256((path/filename).read_bytes()).hexdigest() != manifest[field]:
                raise ValueError('Derived recording file changed: ' + ident + '/' + filename)
        from GuideBot.task.guide.resume_planner import ResumePlanner
        planner = ResumePlanner(path / 'timestamps.json')
        if planner.text != text:
            raise ValueError('Timestamp transcript differs: ' + ident)
        from GuideBot.task.guide.gestures import validate_segment
        from GuideBot.actions.catalog import Catalog
        actions = json.loads((path / 'actions.json').read_text())['prepared']
        if actions['text'] != text:
            raise ValueError('Action transcript differs: ' + ident)
        catalog = Catalog()
        if manifest.get('action_signature') not in (None, action_signature(catalog)):
            raise ValueError('Action library or planning rules have changed: ' + ident)
        validate_segment(actions, catalog, planner.data['duration_s'])
        return dict(id=ident, path=path, text=text, manifest=manifest, actions=actions,
                    timestamps=planner.data, audio=audio)
