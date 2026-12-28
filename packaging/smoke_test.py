"""Перевіряє зібрану програму: повний цикл CLI зі справжнім пулом процесів і запуск вікна.

python packaging/smoke_test.py dist/OpenTagger
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from tests.library import make_audio
from tests.mbdump import sample_catalog


def main() -> None:
    program = Path(sys.argv[1]).absolute()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        check(program, Path(folder))
    print("Зібрана програма працює")


def check(program: Path, folder: Path) -> None:
    env = {**os.environ, "OPENTAGGER_HOME": str(folder / "home"), "PYTHONUTF8": "1"}

    def run(*args: object) -> str:
        done = subprocess.run(
            [program / "opentagger-cli.exe", *map(str, args)],
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=180,
            check=False,
        )
        print("$", *args, "→", done.returncode, flush=True)
        if done.returncode:
            raise SystemExit(done.stdout + done.stderr)
        return done.stdout

    dump = sample_catalog().dump.write(folder / "mbdump.tar.bz2")
    run("db", "build", dump)
    run("settings", "covers", "off")
    library = folder / "Музика"
    # Понад 300 треків: від цієї кількості розпізнавання йде в пулі процесів.
    for number in range(310):
        make_audio(library / f"{number:03}" / "a.mp3", 10, title="Snow", artist="Anna Lind")
    assert "усі: 310" in run("scan", library)
    run("apply")
    assert (library / "Singles" / "Anna Lind - Snow.mp3").exists()
    run("undo")
    assert len(list(library.rglob("a.mp3"))) == 310

    fpcalc = next(program.rglob("fpcalc.exe"))
    sound = subprocess.run([fpcalc, "-json", library / "000" / "a.mp3"], capture_output=True)
    assert b"fingerprint" in sound.stdout

    window = subprocess.Popen(
        [program / "OpenTagger.exe"], env={**env, "QT_QPA_PLATFORM": "offscreen"}
    )
    time.sleep(8)
    assert window.poll() is None, "вікно закрилося одразу після запуску"
    window.kill()
    window.wait()


if __name__ == "__main__":
    main()
