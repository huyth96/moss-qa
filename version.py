"""Version shown in the window and written into every bug report."""
from pathlib import Path

VERSION = "2.3.1"


def full() -> str:
    """'2.3.0 · 1a2b3c4' in a built program: build.ps1 packs the commit it was built from."""
    try:
        commit = (Path(__file__).resolve().parent / "commit.txt").read_text(encoding="utf-8").strip()
    except OSError:
        commit = ""
    return f"{VERSION} · {commit}" if commit else VERSION
