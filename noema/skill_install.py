"""Installazione della skill 'noema-archivist' per assistenti compatibili con le Agent Skills."""
from __future__ import annotations

import shutil
from pathlib import Path

SKILL_SRC = Path(__file__).parent / "skill" / "noema-archivist"


def install(target: str = "claude", dest: str | None = None) -> list[Path]:
    """target: 'claude' (~/.claude/skills), 'project' (./.claude/skills), 'folder' (dest)."""
    if target == "claude":
        base = Path.home() / ".claude" / "skills"
    elif target == "project":
        base = Path.cwd() / ".claude" / "skills"
    else:
        if not dest:
            raise ValueError("--dest obbligatorio con --target folder")
        base = Path(dest).expanduser()
    out = base / "noema-archivist"
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SKILL_SRC, out)
    return [out]


def package_zip(dest: str | Path) -> Path:
    """Crea uno zip della skill (per il caricamento nelle app che accettano skill in formato .zip)."""
    dest = Path(dest)
    base = dest.with_suffix("")
    return Path(shutil.make_archive(str(base), "zip", SKILL_SRC.parent, SKILL_SRC.name))
