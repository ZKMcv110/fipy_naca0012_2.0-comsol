"""无需安装的统一项目入口。"""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from airfoil_cfd.project.cli import main

if __name__=="__main__":
    raise SystemExit(main())
