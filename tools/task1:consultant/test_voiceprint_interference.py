#!/usr/bin/env python3
"""Register one speaker, then test background speech in the same Qwen session."""
import sys

from test_conversation import main


if __name__ == '__main__':
    raise SystemExit(main(['--verify-voiceprint', *sys.argv[1:]]))
