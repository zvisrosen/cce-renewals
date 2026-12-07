"""Loads tools/cce_compare.py as `cc` for the pipeline scripts."""
import importlib.util
from pathlib import Path
_p = Path(__file__).resolve().parent.parent / "cce_compare.py"
spec = importlib.util.spec_from_file_location("cc", _p); cc = importlib.util.module_from_spec(spec); spec.loader.exec_module(cc)
