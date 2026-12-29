"""MattFlix 2.7 interactive graphical prototype launcher.

Examples:
    python3 v27_prototype.py
    python3 v27_prototype.py --section youtube --fixture
    QT_QPA_PLATFORM=offscreen python3 v27_prototype.py --section live --screenshot assets/validation-v2.7/v27-live.png
"""

from __future__ import annotations

from v27_qt import main

if __name__ == "__main__":
    raise SystemExit(main())
