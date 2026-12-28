# PyInstaller: вікно й командний рядок в одній папці зі спільними бібліотеками.
from pathlib import Path

ROOT = Path(SPECPATH).parent
FPCALC = Path(SPECPATH) / "bin" / "fpcalc.exe"
if not FPCALC.is_file():
    raise SystemExit("Нема packaging/bin/fpcalc.exe: спершу python packaging/fetch_fpcalc.py")

DOCS = [(str(ROOT / name), ".") for name in ("LICENSE", "THIRD_PARTY.md")]


def program(script, name, console):
    analysis = Analysis(
        [str(ROOT / "opentagger" / script)],
        pathex=[str(ROOT)],
        binaries=[(str(FPCALC), ".")],
        datas=DOCS,
        excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
    )
    exe = EXE(
        PYZ(analysis.pure),
        analysis.scripts,
        exclude_binaries=True,
        name=name,
        console=console,
    )
    return exe, analysis.binaries, analysis.datas


COLLECT(
    *program("gui/app.py", "OpenTagger", console=False),
    *program("__main__.py", "opentagger-cli", console=True),
    name="OpenTagger",
)
