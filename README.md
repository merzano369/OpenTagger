<div align="center">

<img src="packaging/icon.svg" width="112" alt="OpenTagger icon">

# OpenTagger

**Cleans up a messy music library: fixes tags, renames and sorts files, and sets duplicates aside.<br>You see every change first, and you can undo it later.**

**English** · [Українська](README.uk.md)

[![Download](https://img.shields.io/github/v/release/merzano369/OpenTagger?label=download&color=f26a1b)](https://github.com/merzano369/OpenTagger/releases/latest)
[![Tests](https://github.com/merzano369/OpenTagger/actions/workflows/ci.yml/badge.svg)](https://github.com/merzano369/OpenTagger/actions/workflows/ci.yml)
[![Installer](https://github.com/merzano369/OpenTagger/actions/workflows/build.yml/badge.svg)](https://github.com/merzano369/OpenTagger/actions/workflows/build.yml)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/main-dark.png">
  <img src="docs/screenshots/main-light.png" alt="Main window: a list of files with their status, the old path and the new path">
</picture>

<sub>Each file has a status, its current path and its new path. The panel on the right helps with doubtful tracks. The interface is currently in Ukrainian only.</sub>

</div>

## What it does

OpenTagger is a free, open-source Windows program for large, mixed music folders. It compares your files with a copy of the [MusicBrainz](https://musicbrainz.org/) database stored on your computer.

- **Fixes tags**: title, artist, album, track number, year and cover art.
- **Renames and sorts files** using a template you choose, such as `Artist/Album/01 - Title`.
- **Finds duplicates**, keeps the best-quality copy and moves the others to a separate folder.
- **Collects singles** and stray album tracks in a `Singles` folder. When the rest of an album appears, its tracks move back.
- **Checks doubtful tracks by sound** with [AcoustID](https://acoustid.org/) (optional, needs a free key).
- **Can take the genre from your folder names**.

Supported formats: FLAC, MP3, M4A, OGG and OPUS.

## Your files stay safe

- Nothing changes until you press Apply.
- Doubtful tracks are left alone until you decide.
- Tags, covers, names and folders can all be restored, even after a restart.
- Duplicates are moved, never deleted.
- If the computer shuts down halfway, OpenTagger offers to finish the job or roll it back.

It is still a new program, so try it on a **copy** of your library first.

## Pros and cons

| 👍 Pros | 👎 Cons |
|---|---|
| Local database: no waiting for a server on every track | The database takes about 13 GB, and building it needs more space for a while |
| Shows the full list of changes before touching any file | The interface is in Ukrainian only |
| Undo works for whole operations, even after a restart | New project, not yet tested on many real libraries |
| Finds duplicates and keeps the best copy | Five audio formats only |
| Asks you when it is not sure | No manual tag editor: you choose from the matches it finds |
| Free and open source, with a window and a command line | The installer is not signed, so Windows may show a warning |

## How it compares

| | OpenTagger | [MusicBrainz Picard](https://picard.musicbrainz.org/) | [beets](https://beets.io/) | [Mp3tag](https://www.mp3tag.de/en/) |
|---|---|---|---|---|
| **Best for** | Cleaning up a large mixed library | Careful tagging, album by album | People who like the command line | Editing tags by hand |
| **Interface** | Window and command line | Window | Command line | Window |
| **MusicBrainz lookup** | Local database | Online, [about 1 request per second](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) | Online, [1 request per second by default](https://beets.readthedocs.io/en/stable/plugins/musicbrainz.html) | Online |
| **Undo saved changes** | Yes, even after a restart | No built-in option found | No built-in option found | Yes, but [not after a restart](https://community.mp3tag.de/t/where-is-undo-data-stored/69239) |
| **Duplicates** | Keeps the best copy, moves the rest | [Not designed for this](https://picard-docs.musicbrainz.org/en/v3.0/about_picard/introduction.html) | [Plugin](https://beets.readthedocs.io/en/stable/plugins/duplicates.html) | No dedicated tool found |
| **Recognition by sound** | Yes, with a free key | Yes | [Plugin](https://beets.readthedocs.io/en/stable/plugins/chroma.html) | Not built in |
| **Disk space for data** | About 13 GB | Small | Small | Small |
| **Maturity** | New | Established | Established | Established |

<sub>Based on official documentation and user forums, December 2026. Found a mistake? Please open an issue.</sub>

**Choose something else if** you want to edit tags by hand (Mp3tag), need the exact edition of every album (Picard), or want many plugins and scripts (beets).

## Speed

Measured on a Ryzen 5 5600G with an NVMe drive:

| Task | Result |
|---|---|
| Scan 1,000 tracks | 4 seconds |
| Scan 100,000 tracks (synthetic test data) | 4 min 21 s |
| Search in the full database of 41.6 million recordings | 95% of searches under 10 ms |
| Build the database (once) | 45 minutes |

The test files contained almost no audio, so applying changes to real music takes longer. Full results: [BENCHMARKS.md](BENCHMARKS.md) (in Ukrainian).

## Install

You need 64-bit Windows and about 32 GB of free space for the first setup: 8 GB for the download and 24 GB for the build. The finished database takes about 13 GB.

1. Download `OpenTagger-…-setup.exe` from the [latest release](https://github.com/merzano369/OpenTagger/releases/latest).
2. Run the installer. If SmartScreen appears, choose **More info → Run anyway**.

<details>
<summary><b>Run from source</b> (Python 3.11 or newer)</summary>

```
git clone https://github.com/merzano369/OpenTagger.git
cd OpenTagger
pip install .
opentagger-gui
```

For recognition by sound, put `fpcalc` from [Chromaprint](https://acoustid.org/chromaprint) in your `PATH`. The installer already includes it.

</details>

## First steps

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/welcome-dark.png">
  <img align="right" width="380" src="docs/screenshots/welcome-light.png" alt="Welcome window with five steps">
</picture>

1. **Build the database.** The program downloads MusicBrainz data and prepares it. You only do this once, and you can pause the download.
2. **Drop your music folder** into the window.
3. **Review the list.** For doubtful tracks, pick the right match on the right or keep the file as it is.
4. **Press Apply** («Застосувати»).
5. **Changed your mind?** Press Undo («Скасувати останнє»).

<br clear="right">

### Many wrong tags?

Add a free [AcoustID key](https://acoustid.org/new-application) in the settings, then turn on «Не довіряти наявним тегам» (Don't trust existing tags). OpenTagger will check every track by sound. AcoustID allows 3 requests per second, so 10,000 tracks take about an hour the first time.

<details>
<summary><b>Settings and database windows</b></summary>
<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/settings-dark.png">
  <img src="docs/screenshots/settings-light.png" alt="Settings window">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/setup-dark.png">
  <img src="docs/screenshots/setup-light.png" alt="Database setup window">
</picture>

</details>

<details>
<summary><b>Command line</b></summary>
<br>

The installed version is called `opentagger-cli.exe`.

```
opentagger db update                   download fresh data and build the database
opentagger db build mbdump.tar.bz2     build it from a file you already have
opentagger scan "D:\Music"             make a plan without changing any files
opentagger preview --filter doubt      show doubtful tracks
opentagger candidates 15               show matches for row 15
opentagger choose 15 2                 accept match 2 for row 15
opentagger keep 15                     leave the file as it is
opentagger apply                       apply the plan
opentagger history                     list past operations
opentagger undo                        undo the last operation
opentagger recover                     finish an interrupted operation
opentagger settings                    show or change settings
```

</details>

## For developers

```
pip install -e .[dev,build]
ruff check . && mypy && pytest
```

More documentation, in Ukrainian: [database design](docs/database.md), [decisions and what is not yet verified](DECISIONS.md), [requirements](PLAN.md).

## License

[GPL-3.0-or-later](LICENSE). Third-party components are listed in [THIRD_PARTY.md](THIRD_PARTY.md). Music data comes from [MusicBrainz](https://musicbrainz.org/).
