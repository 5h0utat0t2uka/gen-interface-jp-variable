"""Build reproducible, flat release archives for desktop, standard Web and Lite Web fonts."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

NOTICES = ("NOTICE.txt", "OFL-Inter.txt", "OFL-NotoSansJP.txt")
PREFIX = "gen-interface-jp-variable"


def archive(root: Path, dest: Path, files: list[str]) -> str:
    with ZipFile(dest, "w") as bundle:
        for name in sorted(files):
            data = (root / name).read_bytes()
            if not data:
                raise ValueError(f"Empty release file: {name}")
            entry = ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, data, compress_type=ZIP_DEFLATED)
    with ZipFile(dest) as bundle:
        if bundle.testzip() is not None or set(bundle.namelist()) != set(files):
            raise ValueError(f"Invalid release archive: {dest}")
    return f"{hashlib.sha256(dest.read_bytes()).hexdigest()}  {dest.name}\n"


def web_files(web: Path) -> list[str]:
    chunks = sorted(f"w/{path.name}" for path in (web / "w").glob("*.woff2"))
    if not chunks or chunks != [f"w/{n:03}.woff2" for n in range(len(chunks))]:
        raise ValueError("Missing or non-contiguous WOFF2 chunks")
    css = (web / "variable.css").read_text(encoding="utf-8")
    if css.count("@font-face") != len(chunks) or any(f'"./{p}"' not in css for p in chunks):
        raise ValueError("Stylesheet and WOFF2 paths differ")
    return [*NOTICES, "variable.css", *chunks]


def package(ttf: Path, web: Path, lite: Path, out: Path) -> None:
    files = web_files(web)
    if web_files(lite) != files or (web / "variable.css").read_bytes() != (lite / "variable.css").read_bytes():
        raise ValueError("Standard and Lite must share CSS and WOFF2 paths")
    out.mkdir(parents=True, exist_ok=True)
    hashes = archive(ttf, out / f"{PREFIX}-ttf.zip", [*NOTICES, "GenInterfaceJPVariable.ttf"])
    hashes += archive(web, out / f"{PREFIX}-webfont.zip", files)
    hashes += archive(lite, out / f"{PREFIX}-webfont-lite.zip", files)
    (out / "SHA256SUMS").write_text(hashes, encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ttf", "web", "lite", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    package(args.ttf, args.web, args.lite, args.out)
