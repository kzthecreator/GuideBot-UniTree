#!/usr/bin/env python3
"""Try the Task 1 parallel query path with text input."""
import argparse
import asyncio
from datetime import datetime
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from GuideBot.conversation.providers.qwen.protocol import settings
from GuideBot.task.consultant.live_queries import BEIJING
from GuideBot.task.consultant.parallel_search import ParallelSearch


async def run(questions):
    cfg = settings()
    search = ParallelSearch(url=cfg['url'], secret=cfg['secret'])
    loop = asyncio.get_running_loop()
    for question in questions:
        started = time.monotonic()
        evidence = await search.collect(question)
        prompt = search.context(question, datetime.now(BEIJING).date())
        answer = await loop.run_in_executor(
            None, search.timed, lambda: search.chat(prompt + '\n' + search.instructions(evidence)))
        print(json.dumps(dict(question=question, **evidence, answer=answer,
                              total_seconds=round(time.monotonic() - started, 2)),
                         ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('questions', nargs='+')
    asyncio.run(run(parser.parse_args().questions))
