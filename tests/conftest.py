"""Shared test setup. All tests are SIMULATED or LOCAL-FIXTURE tests; none touch Galaxy, OpenAI or a phone carrier."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Use a pre-installed Chromium when available (e.g. cloud dev containers).
if not os.getenv('BROWSER_EXECUTABLE') and Path('/opt/pw-browsers/chromium').exists():
    os.environ['BROWSER_EXECUTABLE'] = '/opt/pw-browsers/chromium'
