"""Одноразово створює tests/audio: коротку тишу в п'яти форматах. Потрібен ffmpeg."""

import subprocess
from pathlib import Path

FOLDER = Path(__file__).parent / "audio"
CODECS = {
    "flac": ["-c:a", "flac", "-ar", "8000", "-sample_fmt", "s16"],
    "mp3": ["-c:a", "libmp3lame", "-b:a", "8k", "-ar", "8000", "-id3v2_version", "0"],
    "m4a": ["-c:a", "aac", "-b:a", "8k", "-ar", "8000"],
    "ogg": ["-c:a", "libvorbis", "-ar", "8000", "-q:a", "-1"],
    "opus": ["-c:a", "libopus", "-b:a", "6k"],
}

for suffix, codec in CODECS.items():
    for seconds in (10, 20, 30):
        command = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=cl=mono"]
        command += ["-t", str(seconds), "-map_metadata", "-1", *codec, "-fflags", "+bitexact"]
        subprocess.run([*command, str(FOLDER / f"{seconds}.{suffix}")], check=True)
