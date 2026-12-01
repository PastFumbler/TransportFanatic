import os
import sys
import tempfile
from pathlib import Path

# Keep every test away from the real settings and caches, and import the
# script from the folder above.
os.environ["TRANSPORTFANATIC_HOME"] = tempfile.mkdtemp(prefix="transportfanatic-test-")
os.environ.pop("AISSTREAM_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
