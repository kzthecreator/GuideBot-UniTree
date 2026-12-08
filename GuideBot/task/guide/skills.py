"""Provider-owned skill definitions; no model-facing instructions in code."""
import json
from GuideBot.configuration import REPO


def resume_tool(provider):
    if provider not in {'qwen','stepfun','doubao'}:
        raise ValueError('Unknown guide provider')
    path=REPO/'GuideBot/task/guide/providers'/provider/'skills.json'
    config=json.loads(path.read_text(encoding='utf-8'))
    if 'tour_resume' not in config['tools']:
        raise ValueError('Guide task requires tour_resume')
    tool=config.get('definitions',{}).get('tour_resume',{})
    if (tool.get('name')!='tour_resume' or tool.get('type')!='function'
            or not isinstance(tool.get('description'),str)
            or not isinstance(tool.get('parameters'),dict)):
        raise ValueError('Invalid tour_resume definition: '+str(path))
    return tool
