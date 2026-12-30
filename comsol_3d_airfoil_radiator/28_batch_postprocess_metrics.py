"""Compatibility entry point; implementation: airfoil_cfd.postprocess.batch_metrics."""
from pathlib import Path as _Path
import sys as _sys

_src = str(_Path(__file__).resolve().parents[1] / "src")
if _src not in _sys.path:
    _sys.path.insert(0, _src)
from airfoil_cfd.postprocess import batch_metrics as _impl

# Historical regular imports must return the same module object. For direct
# importlib.spec_from_file_location users, also make all public names available.
if __name__ == "__main__":
    _impl.main()
else:
    globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
    if __name__ in _sys.modules:
        _sys.modules[__name__] = _impl
