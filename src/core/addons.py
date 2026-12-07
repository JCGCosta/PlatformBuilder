"""Addons: Python packages from the user's own machine (a folder with setup.py or pyproject.toml) that the concepts import.

They are installed in editable mode (pip install -e) in the same environment that runs the IDE and the generated API,
so editing the package folder is reflected without reinstalling."""
import importlib
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    tomllib = None


class AddonError(Exception):
    pass


def _name_from_pyproject(folder: Path):
    pyproject = folder / "pyproject.toml"
    if not pyproject.is_file():
        return None
    text = pyproject.read_text(encoding="utf-8", errors="replace")
    if tomllib is not None:
        try:
            return tomllib.loads(text).get("project", {}).get("name")
        except tomllib.TOMLDecodeError:
            return None
    match = re.search(r'^\s*name\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)  # first name = ... (the [project] one in practice)
    return match.group(1) if match else None


def _name_from_setup_py(folder: Path):
    setup_py = folder / "setup.py"
    if not setup_py.is_file():
        return None
    text = setup_py.read_text(encoding="utf-8", errors="replace")
    match = re.search(r'\bname\s*=\s*["\']([^"\']+)["\']', text)
    if match:
        return match.group(1)
    try:  # last resort: ask setuptools (runs the user's own setup.py)
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        out = subprocess.run([sys.executable, "setup.py", "--name"], cwd=folder, capture_output=True, text=True,
                             timeout=60, creationflags=flags).stdout.strip().splitlines()
        return out[-1].strip() if out else None
    except (OSError, subprocess.SubprocessError):
        return None


def package_name(folder) -> str:
    """The distribution name declared by the folder. Raises AddonError if it is not an installable package."""
    folder = Path(folder)
    if not folder.is_dir():
        raise AddonError(f"'{folder}' is not a folder.")
    if not ((folder / "setup.py").is_file() or (folder / "pyproject.toml").is_file()):
        raise AddonError(f"'{folder.name}' has no setup.py (or pyproject.toml), so it is not an installable Python package.")
    name = _name_from_pyproject(folder) or _name_from_setup_py(folder)
    if not name:
        raise AddonError(f"Could not find the package name in the setup.py / pyproject.toml of '{folder.name}'.")
    return name


def installed_version(name: str):
    """The installed version of a package, or None if it is not installed."""
    importlib.invalidate_caches()
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def pip_command(folder) -> list:
    return [sys.executable, "-m", "pip", "install", "-e", str(Path(folder))]
