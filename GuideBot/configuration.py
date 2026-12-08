"""Resolve owned configuration and task-provided prompts."""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
USER_CONFIG_DIRECTORY = REPO / 'GuideBot'


def read_prompt(name, directory=USER_CONFIG_DIRECTORY):
    directory = Path(directory)
    if directory == USER_CONFIG_DIRECTORY:
        if name.startswith('actions/'):
            return (directory / 'actions/prompts' / name.split('/', 1)[1]).read_text(encoding='utf-8').strip()
        if name in ('conversation/prompt.md', 'tour/prompt.md'):
            config = directory / 'conversation/config/conversation.json'
            provider = json.loads(config.read_text()).get('provider', 'qwen') if config.is_file() else 'qwen'
            task = 'consultant' if name.startswith('conversation/') else 'guide'
            return (directory / 'task' / task / 'audio' / provider / 'prompt.md').read_text(encoding='utf-8').strip()
        if name.startswith('tour/'):
            return (directory / 'task/guide/config' / name.split('/', 1)[1]).read_text(encoding='utf-8').strip()
    return (directory / name).read_text(encoding='utf-8').strip()
