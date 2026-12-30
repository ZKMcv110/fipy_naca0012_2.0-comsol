"""旧入口兼容层；正式实现位于 src/airfoil_cfd，不在此重复维护。"""
from pathlib import Path as _Path
import sys as _sys

_src = str(_Path(__file__).resolve().parents[1] / "src")
if _src not in _sys.path:
    _sys.path.insert(0, _src)
from airfoil_cfd.validation import core_benchmark as _impl

if __name__ == "__main__":
    _impl.main()
else:
    # 保留 import、直接文件加载与历史测试，同时常规 import 共享正式模块状态。
    globals().update({k:v for k,v in vars(_impl).items() if not k.startswith("__")})
    if __name__ in _sys.modules and __name__ != "<run_path>":
        _sys.modules[__name__] = _impl
