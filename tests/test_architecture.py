"""Правила розділу 4.1, які можна перевірити машиною."""

from __future__ import annotations

import ast
import re
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).parent.parent / "opentagger"
MODULES = {
    ".".join(("opentagger", *path.relative_to(ROOT).with_suffix("").parts)): path
    for path in ROOT.rglob("*.py")
    if path.name != "__init__.py"
}
SQL = re.compile(
    r"\b(SELECT\s.+\sFROM|INSERT\s+(OR\s+\w+\s+)?INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM"
    r"|CREATE\s+(TABLE|INDEX)|PRAGMA)\b",
    re.DOTALL,
)


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
    return found


def test_no_import_cycles() -> None:
    graph = {name: _imports(path) & MODULES.keys() for name, path in MODULES.items()}
    TopologicalSorter(graph).prepare()


def test_sql_lives_only_in_db() -> None:
    for name, path in MODULES.items():
        if name.startswith("opentagger.db."):
            continue
        assert "sqlite3" not in _imports(path), name
        strings = [
            node.value
            for node in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        assert not [text for text in strings if SQL.search(text)], name


def test_logic_does_not_know_about_interface() -> None:
    for name, path in MODULES.items():
        if name.startswith("opentagger.gui.") or name in ("opentagger.cli", "opentagger.__main__"):
            continue
        used = _imports(path)
        assert not [i for i in used if i.startswith(("PySide6", "opentagger.gui"))], name
        assert "opentagger.cli" not in used, name
