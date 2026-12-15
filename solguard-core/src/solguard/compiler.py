"""Resolves compiler paths, WSL paths and project import mappings for the existing adapters."""

import os
from pathlib import Path


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _win_to_wsl_path(path: str) -> str:
    p = Path(path).resolve()
    drive = p.drive.rstrip(":").lower()
    if not drive:
        return p.as_posix()
    rest = p.as_posix()[len(p.drive) :].lstrip("/")
    return f"/mnt/{drive}/{rest}"


def _pick_wsl_solc_version(pragma: str) -> str | None:
    import re

    versions = re.findall(r"(\d+\.\d+\.\d+)", pragma)
    if not versions:
        return None
    exact_pin = "^" not in pragma and ">=" not in pragma and ">" not in pragma and "<" not in pragma
    minor_defaults = {
        "0.4": "0.4.25",
        "0.5": "0.5.17",
        "0.6": "0.6.12",
        "0.7": "0.7.6",
        "0.8": "0.8.20",
    }
    if exact_pin:
        return versions[0]
    major_minor = ".".join(versions[0].split(".")[:2])
    return minor_defaults.get(major_minor, versions[0])


def _find_project_root(file_path: str) -> Path | None:
    try:
        cur = Path(file_path).resolve().parent
    except OSError:
        return None
    markers = (
        "remappings.txt",
        "foundry.toml",
        "hardhat.config.js",
        "hardhat.config.ts",
        "node_modules",
    )
    for _ in range(6):
        if any(_safe_exists(cur / m) for m in markers):
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def discover_solc_remappings(
    file_path: str, *, use_wsl: bool = False
) -> tuple[Path | None, list[str]]:
    root = _find_project_root(file_path)
    if root is None:
        return None, []

    def _fmt(p: Path) -> str:
        return _win_to_wsl_path(str(p)) if use_wsl else str(p)

    remaps: list[str] = []
    remap_file = root / "remappings.txt"
    if _safe_exists(remap_file):
        try:
            for line in remap_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                lhs, rhs = line.split("=", 1)
                rhs_path = Path(rhs)
                if not rhs_path.is_absolute():
                    rhs_path = (root / rhs_path).resolve()
                remaps.append(f"{lhs.strip()}={_fmt(rhs_path)}/")
        except OSError:
            pass

    nm = root / "node_modules"
    if _safe_exists(nm):
        try:
            for entry in nm.iterdir():
                if entry.is_dir() and entry.name.startswith("@"):
                    prefix = f"{entry.name}/"
                    if not any(r.startswith(prefix) for r in remaps):
                        remaps.append(f"{prefix}={_fmt(entry.resolve())}/")
        except OSError:
            pass

    args: list[str] = list(remaps)
    if args:
        args.extend(["--allow-paths", _fmt(root)])
    return root, args


def resolve_solc_cmd(file_path: str, pragma: str | None = None) -> tuple[list[str], str]:
    import shutil

    if pragma is None:
        try:
            content = Path(file_path).read_text(encoding="utf-8", errors="replace")
            from solguard.datasets.sanitize import extract_pragma_version

            pragma = extract_pragma_version(content)
        except Exception:
            pragma = None

    pragma = pragma or ""
    use_wsl = False
    prefix: list[str] | None = None
    target_arg = file_path

    if "0.8" in pragma or "^0.8" in pragma:
        p8 = Path.home() / ".solc-select" / "artifacts" / "solc-0.8.37" / "solc.exe"
        if _safe_exists(p8):
            prefix = [str(p8)]

    if prefix is None and ("0.4" in pragma or "^0.4" in pragma):
        p4 = Path.home() / ".solc-select" / "artifacts" / "solc-0.4.26" / "solc.exe"
        if _safe_exists(p4):
            prefix = [str(p4)]

    if prefix is None and any(m in pragma for m in ("0.5", "0.6", "0.7")):
        ver = _pick_wsl_solc_version(pragma)
        if ver and shutil.which("wsl"):
            wsl_bin = os.environ.get("SOLGUARD_WSL_SOLC", "solc").format(version=ver)
            use_wsl = True
            prefix = ["wsl", wsl_bin]
            target_arg = _win_to_wsl_path(file_path)

    if prefix is None:
        prefix = ["solc"]

    _, extra_args = discover_solc_remappings(file_path, use_wsl=use_wsl)
    return [*prefix, *extra_args], target_arg


def resolve_solc_bin(file_path: str, pragma: str | None = None) -> str:
    cmd, _ = resolve_solc_cmd(file_path, pragma)
    return cmd[0]
