"""Compare two generated webfont directories without a network connection."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re

import brotli


@dataclass
class Bundle:
    urls: dict[int, str]
    sizes: dict[str, int]
    css: bytes

    def summary(self):
        largest = max(self.sizes, key=self.sizes.get)
        return {
            "codepoints": len(self.urls),
            "files": len(self.sizes),
            "woff2_bytes": sum(self.sizes.values()),
            "largest_file": largest,
            "largest_bytes": self.sizes[largest],
            "css_bytes": len(self.css),
            "css_br_bytes": len(brotli.compress(self.css, quality=5)),
        }

    def measure(self, points, css_bytes):
        files = sorted({self.urls[cp] for cp in points if cp in self.urls})
        size = sum(self.sizes[name] for name in files)
        return {
            "files": files,
            "woff2_requests": len(files),
            "woff2_bytes": size,
            "total_bytes": size + css_bytes,
        }


def load_bundle(directory: Path) -> Bundle:
    """Read the generated CSS, not the planner, so old releases can be compared."""
    css = (directory / "variable.css").read_bytes()
    urls = {}
    sizes = {}
    for line in css.decode("utf-8").splitlines():
        match = re.search(r'url\("\./(w/[0-9]+\.woff2)"\)[^;]*;unicode-range:([^;]+);', line)
        if not match or line.count("@font-face") != 1:
            raise ValueError(f"Unexpected variable.css format in {directory}")
        name, ranges = match.groups()
        size = (directory / name).stat().st_size
        if not size or name in sizes:
            raise ValueError(f"Empty or repeated file: {name}")
        sizes[name] = size
        for token in ranges.split(","):
            span = re.fullmatch(r"U\+([0-9A-F]{1,6})(?:-([0-9A-F]{1,6}))?", token.strip())
            if not span:
                raise ValueError(f"Invalid unicode-range: {token}")
            start = int(span[1], 16)
            end = int(span[2] or span[1], 16)
            if not start <= end <= 0x10FFFF:
                raise ValueError(f"Invalid interval: {token}")
            for cp in range(start, end + 1):
                if cp in urls:
                    raise ValueError(f"Overlapping unicode-range: U+{cp:04X}")
                urls[cp] = name
    if not sizes or len(sizes) != len(list((directory / "w").glob("*.woff2"))):
        raise ValueError(f"CSS and WOFF2 file counts differ in {directory}")
    return Bundle(urls, sizes, css)


def compare(reference: Bundle, optimized: Bundle, samples: dict[str, str]):
    if reference.urls.keys() != optimized.urls.keys():
        raise ValueError("Reference and optimized CSS must cover identical code points")
    if not isinstance(samples, dict) or not samples:
        raise ValueError("Expected a nonempty JSON object of sample names and texts")
    before, after = reference.summary(), optimized.summary()
    rows = []
    for label, text in samples.items():
        if not label.strip() or not isinstance(text, str) or not text.strip():
            raise ValueError(f"Invalid sample: {label!r}")
        # Treat ordinary HTML whitespace as spaces. Each distinct URL counts once.
        points = set(map(ord, re.sub(r"[\t\n\r\f]", " ", text)))
        a = reference.measure(points, before["css_br_bytes"])
        b = optimized.measure(points, after["css_br_bytes"])
        saved = a["total_bytes"] - b["total_bytes"]
        rows.append({
            "name": label,
            "unsupported": [f"U+{cp:04X}" for cp in sorted(points - reference.urls.keys())],
            "reference": a,
            "optimized": b,
            "saved_bytes": saved,
            "saved_percent": round(100 * saved / a["total_bytes"], 2),
        })
    return {"reference": before, "optimized": after, "samples": rows}


def markdown(report):
    a, b = report["reference"], report["optimized"]
    lines = [
        "## Web フォントの比較",
        "",
        "| 指標 | 従来 | 最適化後 |",
        "| --- | ---: | ---: |",
    ]
    for label, key in [
        ("収録コードポイント", "codepoints"), ("WOFF2 数", "files"),
        ("WOFF2 合計（B）", "woff2_bytes"), ("最大 WOFF2（B）", "largest_bytes"),
        ("CSS（B）", "css_bytes"), ("CSS Brotli q5（B）", "css_br_bytes"),
    ]:
        lines.append(f"| {label} | {a[key]:,} | {b[key]:,} |")
    lines.extend([
        "",
        "初回読み込みの推定値。転送量は WOFF2 と Brotli q5 の CSS の合計（1 kB = 1,000 B）。",
        "件数は WOFF2 のみ。未収録の文字は転送量から除外します。",
        "",
        "| サンプル | 従来 kB | 最適化後 kB | 削減率 | WOFF2 件数（従来 → 最適化後） | 未収録文字数 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in report["samples"]:
        a, b = row["reference"], row["optimized"]
        label = " ".join(row["name"].splitlines()).replace("|", r"\|")
        lines.append(
            f"| {label} | {a['total_bytes']/1000:,.1f} | {b['total_bytes']/1000:,.1f} "
            f"| {row['saved_percent']:.1f}% | {a['woff2_requests']} → {b['woff2_requests']} "
            f"| {len(row['unsupported'])} |"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "webfont", "samples", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    report = compare(
        load_bundle(args.reference), load_bundle(args.webfont),
        json.loads(args.samples.read_text(encoding="utf-8")),
    )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "benchmark.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (args.output / "benchmark.md").write_text(markdown(report), encoding="utf-8")


if __name__ == "__main__":
    main()
