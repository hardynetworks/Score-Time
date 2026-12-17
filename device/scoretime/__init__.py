"""Score Time LED display service."""
import os
import sys

# shared/ (ESPN client, demo data) lives next to device/ and server/ in the repo.
_SHARED = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "shared"))
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)
