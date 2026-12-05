"""Compatibility entry for the current transition policy."""
import runpy
from pathlib import Path
if __name__=="__main__":runpy.run_path(str(Path(__file__).with_name('promote_adaptive_timing.py')),run_name="__main__")
