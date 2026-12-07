"""pytest 引导：保证无论从哪个目录启动，backend/ 都在 sys.path 上。"""
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
