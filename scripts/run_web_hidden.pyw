from __future__ import annotations

from pathlib import Path
import os
import sys
import traceback


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = PROJECT_ROOT / "web_server.log"

os.chdir(PROJECT_ROOT)
sys.path.insert(0, str(PROJECT_ROOT))

log_file = LOG_PATH.open("a", encoding="utf-8", buffering=1)
sys.stdout = log_file
sys.stderr = log_file

try:
    from audiobook_creator.web.server import main

    raise SystemExit(main())
except BaseException:
    traceback.print_exc()
    raise

