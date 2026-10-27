import sys
from pathlib import Path

# Make sure vendored packages are available
vendor_dir = Path(__file__).resolve().parents[2] / "temboardui" / "_vendor"
sys.path[:0] = [str(vendor_dir)]
