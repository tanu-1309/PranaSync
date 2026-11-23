"""Check the MedGemma endpoint from the command line. Prints the status and, if it is set up, whether it answers. Never prints the key or the address.

    python scripts/check_medgemma.py          # status only (no request)
    python scripts/check_medgemma.py --live   # one tiny real request (this can cost a little on a paid endpoint)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from prana.ai import medgemma  # noqa: E402

if __name__ == "__main__":
    print(json.dumps(medgemma.ready(force=True) if "--live" in sys.argv else medgemma.status(), indent=2))
