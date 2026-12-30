"""Windows COMSOL 2027 项目入口。默认只检查安装，不启动 COMSOL。"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import sys

ROOT_ENV = "RADIATOR_COMSOL_2027_ROOT"
TOOLS = ("comsol", "comsolbatch", "comsolmphserver", "comsolmcpserver")


def registry_root() -> Path:
    """仅读取 64 位注册表中厂商登记的 2027 安装根目录。"""
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\COMSOL\COMSOLv2027",
                        0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
        value, _ = winreg.QueryValueEx(key, "COMSOLROOT")
    return Path(value)


def file_version(exe: Path) -> tuple[int, ...]:
    """读取 PE 版本资源，不运行可执行文件。"""
    dll = ctypes.WinDLL("version", use_last_error=True)
    u32, ptr, wstr = ctypes.c_uint32, ctypes.c_void_p, ctypes.c_wchar_p
    dll.GetFileVersionInfoSizeW.argtypes = [wstr, ctypes.POINTER(u32)]
    dll.GetFileVersionInfoW.argtypes = [wstr, u32, u32, ptr]
    dll.VerQueryValueW.argtypes = [ptr, wstr, ctypes.POINTER(ptr), ctypes.POINTER(u32)]
    size = dll.GetFileVersionInfoSizeW(str(exe), None)
    if not size:
        raise OSError(f"读取版本长度失败：{exe}")
    buf = ctypes.create_string_buffer(size)
    dest, length = ptr(), u32()
    if not dll.GetFileVersionInfoW(str(exe), 0, size, buf):
        raise OSError(f"读取版本资源失败：{exe}")
    if not dll.VerQueryValueW(buf, "\\", ctypes.byref(dest), ctypes.byref(length)) or length.value < 16:
        raise ValueError(f"无固定版本资源：{exe}")
    sig, _, ms, ls = ctypes.cast(dest, ctypes.POINTER(u32 * 4)).contents
    if sig != 0xFEEF04BD:
        raise ValueError(f"版本资源签名不正确：{exe}")
    return ms >> 16, ms & 65535, ls >> 16, ls & 65535


def root_for(explicit=None, *, environ=None, lookup=registry_root) -> Path:
    env = os.environ if environ is None else environ
    supplied = explicit if explicit is not None else env.get(ROOT_ENV)
    root = Path(supplied) if supplied is not None else lookup()
    if not root.is_absolute():
        raise ValueError("安装根目录必须是 Multiphysics 文件夹的绝对路径")
    return root.resolve(strict=True)


def inspect_install(root: Path, get_version=file_version) -> dict:
    folder = root / "bin" / "win64"
    exes = {name: folder / (name + ".exe") for name in TOOLS}
    for path in exes.values():
        if not path.is_file():
            raise FileNotFoundError(f"安装不完整，缺少 {path}")
    versions = {get_version(path) for path in exes.values()}
    if len(versions) != 1 or next(iter(versions))[0] != 2027:
        raise ValueError(f"未找到同一构建的 COMSOL 2027 工具：{sorted(versions)}")
    return {"root": str(root), "version": ".".join(map(str, versions.pop())),
            "executables": {k: str(v) for k, v in exes.items()}}


@contextmanager
def scoped_path(root: Path):
    """仅独立 CLI 的当前进程及其子进程可见；退出恢复原值。"""
    original = os.environ.get("PATH")
    os.environ["PATH"] = str(root / "bin" / "win64") + (os.pathsep + original if original else "")
    try:
        yield
    finally:
        if original is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = original


def select_backend(runtime: dict, backends) -> str:
    for back in backends:
        build = ".".join(str(back[key]) for key in ("major", "minor", "patch", "build"))
        if Path(back["root"]).resolve() == Path(runtime["root"]) and build == runtime["version"]:
            return back["name"]
    raise RuntimeError("MPh 未识别同路径、同构建的 2027 安装；未启动会话，不回退至其他版本。")


def explicit_backend(runtime: dict):
    """从已核验的 PE 和厂商 INI 构造 MPh 1.3.1 的后端描述。"""
    root = Path(runtime["root"])
    folder = root / "bin" / "win64"
    lines = [line.strip() for line in (folder / "comsol.ini").read_text(encoding="utf-8-sig").splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    if lines.count("-vm") != 1 or lines.index("-vm") + 1 == len(lines):
        raise ValueError("comsol.ini 缺少唯一、完整的 -vm 项")
    jvm = (folder / lines[lines.index("-vm") + 1]).resolve(strict=True)
    if not jvm.is_relative_to(root) or not jvm.is_file() or jvm.name.lower() != "jvm.dll":
        raise ValueError("JVM 不是所选安装内的 jvm.dll")
    for name in ("plugins", "apiplugins"):
        if not any((root / name).glob("*.jar")):
            raise ValueError(f"缺少 Java API JAR：{root / name}")
    major, minor, patch, build = map(int, runtime["version"].split("."))
    name = f"{major}.{minor}" + (chr(ord("a") + patch - 1) if patch else "")
    return dict(name=name, major=major, minor=minor, patch=patch, build=build,
                root=root, jvm=jvm, server=[Path(runtime["executables"]["comsolmphserver"])])


@contextmanager
def project_backend(runtime: dict):
    """优先使用原生发现；仅为已知版本临时提供一项后端，不修改第三方文件。"""
    from importlib.metadata import version as package_version
    from mph import discovery
    import jpype

    root = Path(runtime["root"])
    if jpype.isJVMStarted():
        raise RuntimeError("请使用独立的新 Python 进程，避免干扰既有 JVM")
    with scoped_path(root):
        try:
            name = select_backend(runtime, discovery.find_backends())
        except RuntimeError:
            name = None
        if name is not None:
            yield (name, "native")
            return
        if package_version("MPh") != "1.3.1":
            raise RuntimeError("MPh 原生发现失败；仅对已核对的 1.3.1 启用显式适配")
        backend = explicit_backend(runtime)
        def only_selected(version=None):
            if version != backend["name"]:
                raise LookupError(f"拒绝未指定或不匹配的后端：{version}")
            return dict(backend)
        previous = discovery.backend
        try:
            discovery.backend = only_selected
            yield (select_backend(runtime, [discovery.backend(backend["name"])]), "project-explicit")
        finally:
            discovery.backend = previous


def start_verified_client(root=None, *, cores=None):
    """Start a native MPh client only after the 2027 build and backend match."""
    import mph
    runtime = inspect_install(root_for(root))
    with project_backend(runtime) as (name, _mode):
        return mph.start(version=name, cores=cores)


def mcp_command(runtime: dict, port: int) -> list[str]:
    """生成显式连接本机已启动的官方 COMSOL MCP 服务的命令，不启动程序。"""
    if not 1 <= port <= 65535:
        raise ValueError("MCP 连接端口须为 1 至 65535")
    return [runtime["executables"]["comsolmcpserver"], "-host", "localhost",
            "-port", str(port)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="覆盖注册表，以 Multiphysics 绝对路径为准")
    parser.add_argument("--probe-mph", action="store_true",
                        help="用 MPh 查询后端版本；不建模、不求解、不连接现有会话")
    parser.add_argument("--mcp-port", type=int, help="显式指定已启动的 COMSOL 服务端口，仅输出官方 MCP 命令")
    args = parser.parse_args(argv)
    try:
        root = root_for(args.root)
        report = inspect_install(root)
        if args.mcp_port is not None:
            report["mcp_command"] = mcp_command(report, args.mcp_port)
        if args.probe_mph:
            with project_backend(report) as (name, mode):
                report["mph_backend"] = name
                report["discovery"] = mode
                report["solver_started"] = False
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ImportError, RuntimeError, ValueError) as exc:
        print(f"检查失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
