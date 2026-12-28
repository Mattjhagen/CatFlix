"""MattFlix test package.

Run the whole suite from the project root with::

    python3 -m unittest discover -v
"""

import os

# Keep the public test suite hermetic: never read a real private checkout at
# the default path unless a test explicitly points at synthetic fixtures.
os.environ.setdefault("CATFLIX_INSIGHTS_DIR", "/nonexistent/catflix-insights-tests")
