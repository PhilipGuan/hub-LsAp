"""让 tests/ 能直接 import 项目内的 core / lg_pipeline。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
