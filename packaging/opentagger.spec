# PyInstaller: вікно й командний рядок в одній папці зі спільними бібліотеками.
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from opentagger import __version__

ICON = ROOT / "opentagger" / "gui" / "icon.ico"
FPCALC = Path(SPECPATH) / "bin" / "fpcalc.exe"
if not FPCALC.is_file():
    raise SystemExit("Нема packaging/bin/fpcalc.exe: спершу python packaging/fetch_fpcalc.py")

NUMBERS = (*map(int, __version__.split(".")), 0)
# Назва, яку показують властивості файлу й диспетчер завдань. 0x0422 — українська, 1200 — Unicode.
VERSION = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
    kids=[
        StringFileInfo([
            StringTable("042204B0", [
                StringStruct("ProductName", "OpenTagger"),
                StringStruct("FileDescription", "OpenTagger"),
                StringStruct("ProductVersion", __version__),
                StringStruct("FileVersion", __version__),
            ])
        ]),
        VarFileInfo([VarStruct("Translation", [0x0422, 1200])]),
    ],
)
FILES = [(str(ICON), "opentagger/gui")]
FILES += [(str(ROOT / name), ".") for name in ("LICENSE", "THIRD_PARTY.md")]


def program(script, name, console):
    analysis = Analysis(
        [str(ROOT / "opentagger" / script)],
        pathex=[str(ROOT)],
        binaries=[(str(FPCALC), ".")],
        datas=FILES,
        excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
    )
    exe = EXE(
        PYZ(analysis.pure),
        analysis.scripts,
        exclude_binaries=True,
        name=name,
        console=console,
        icon=str(ICON),
        version=VERSION,
    )
    return exe, analysis.binaries, analysis.datas


COLLECT(
    *program("gui/app.py", "OpenTagger", console=False),
    *program("__main__.py", "opentagger-cli", console=True),
    name="OpenTagger",
)
