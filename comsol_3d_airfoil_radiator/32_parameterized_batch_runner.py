"""历史入口兼容层；唯一实现位于 airfoil_cfd.cfd3d.parameterized_runner。"""
from pathlib import Path as _Path
import sys as _sys

_src = str(_Path(__file__).resolve().parents[1] / "src")
if _src not in _sys.path:
    _sys.path.insert(0, _src)
from airfoil_cfd.cfd3d import parameterized_runner as _impl

if __name__ == "__main__":
    _impl.main()
else:
    globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
    if __name__ in _sys.modules and __name__ != "<run_path>":
        _sys.modules[__name__] = _impl
