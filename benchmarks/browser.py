"""Measure generated bundles in real browsers over a private loopback origin."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
import errno
import html
import json
from pathlib import Path
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from benchmarks.benchmark import load_bundle
from benchmarks.transport import certificate_for, receive, send, serve, trust_flags

HERE = Path(__file__).resolve().parent
JS = (HERE / "measure.js").read_text(encoding="utf-8")
METRICS = ("woff2_requests", "body_bytes", "fonts_ready_ms", "fcp_ms", "lcp_ms", "cls",
           "browser_pss_kib", "loaded_faces", "height_px", "asset_connections")


@dataclass(frozen=True)
class Visit:
    bundle: str
    start_sample: str
    sample: str
    run: int
    cache: str
    namespace: int


def schedule(bundles, labels, repeats, next_sample):
    """Only cold, repeat and next in the same trial share cache keys."""
    namespace = 0
    for run in range(1, repeats + 1):
        for label in labels:
            for bundle in bundles:
                namespace += 1
                yield Visit(bundle, label, label, run, "cold", namespace)
                yield Visit(bundle, label, label, run, "repeat", namespace)
                if next_sample and next_sample != label:
                    yield Visit(bundle, label, next_sample, run, "next", namespace)


def page(text, assets):
    # The sample is text, never script or markup. Keep the paint target isolated.
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="data:,">
<link rel="stylesheet" href="{assets}variable.css">
<style>body{{margin:0}}article{{max-width:720px;padding:20px;white-space:pre-wrap;
overflow-wrap:anywhere;font:400 18px/1.6 "Gen Interface JP Variable",sans-serif;
font-kerning:normal;font-optical-sizing:none;font-variation-settings:"opsz" 14}}</style>
<script>{JS}</script><article id="sample">{html.escape(text)}</article></html>""".encode()


@contextmanager
def browser_profile():
    profile = tempfile.TemporaryDirectory(prefix="font-bench-")
    try:
        yield profile.name
    finally:
        # A browser child can write between directory enumeration and rmdir
        # even after the launcher exits. Only retry that specific race.
        for delay in (0.05, 0.1, 0.2, 0.4, None):
            try:
                profile.cleanup()
                break
            except OSError as exc:
                if exc.errno != errno.ENOTEMPTY or delay is None:
                    raise
                time.sleep(delay)


@contextmanager
def launch(browser, executable, url, certificate):
    if browser in ("manual", "safari"):
        if browser == "safari":
            subprocess.run(["open", "-a", "Safari", url], check=True)
        else:
            print(f"Open this URL in a foreground tab on this computer\n{url}", flush=True)
        yield None
        return
    choices = ["google-chrome", "chromium", "chromium-browser"] if browser == "chromium" else ["firefox"]
    binary = executable or next((shutil.which(b) for b in choices if shutil.which(b)), None)
    if not binary:
        raise SystemExit(f"Cannot find {browser}. Use --executable or --browser manual.")
    with browser_profile() as profile:
        flags = (["--headless", "--no-first-run", "--disable-background-networking",
                  "--window-size=1280,900", f"--user-data-dir={profile}"] if browser == "chromium"
                 else ["--headless", "--no-remote", "--profile", profile, "--width", "1280",
                       "--height", "900"])
        flags.extend(trust_flags(browser, profile, certificate))
        with subprocess.Popen([binary, *flags, url]) as proc:
            try:
                yield proc
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()


def process_pss(proc):
    """Linux proportional set size of the isolated browser tree, in KiB."""
    if not proc or sys.platform != "linux":
        return None
    # Some Linux builds omit /proc/<pid>/task/<tid>/children.
    children = defaultdict(list)
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            ppid = stat.read_text().rsplit(")", 1)[1].split()[1]
            children[int(ppid)].append(int(stat.parent.name))
        except (OSError, ValueError, IndexError):
            continue
    if proc.pid not in children:
        return None
    todo, seen, total = [proc.pid], set(), 0
    try:
        while todo:
            pid = todo.pop()
            if pid in seen:
                continue
            seen.add(pid)
            root = Path("/proc") / str(pid)
            data = (root / "smaps_rollup").read_text()
            total += int(re.search(r"^Pss:\s+(\d+)", data, re.M)[1])
            todo.extend(children[pid])
    except (OSError, TypeError):
        return None
    return total


def measured_row(visit, result, sent, bundle, text, proc):
    if "error" in result:
        raise RuntimeError(f"{visit.bundle}/{visit.sample}: {result['error']}")
    points = set(map(ord, text))
    expected = set(bundle.measure(points, 0)["files"])
    requests = [key for key, _ in sent if key.endswith(".woff2")]
    if visit.cache == "cold" and (not requests or not any(k == "variable.css" for k, _ in sent)):
        raise RuntimeError("Expected a cold stylesheet and font request")
    return {
        **result, **vars(visit),
        "browser_pss_kib": process_pss(proc),
        "body_bytes": sum(size for _, size in sent),
        "css_bytes": sum(size for k, size in sent if k == "variable.css"),
        "woff2_requests": len(requests),
        "woff2_bytes": sum(size for k, size in sent if k.endswith(".woff2")),
        "requests": sorted(k for k, _ in sent),
        "unexpected": sorted(set(requests) - expected),
        "missing_cold": sorted(expected - set(requests)) if visit.cache == "cold" else [],
        "unsupported": [f"U+{cp:04X}" for cp in sorted(points - bundle.urls.keys())],
    }


def validate_protocol(expected, message):
    """Check server negotiation and any protocol exposed by Resource Timing."""
    if message["protocol"] != expected:
        raise RuntimeError(f"Expected {expected}, served {message['protocol']}")
    result = message["result"]
    observed = [result.get("navigation_protocol")]
    observed.extend(r.get("next_hop_protocol") for r in result.get("resources", []))
    # Cached resources and privacy settings can leave the field empty.
    for protocol in observed:
        if protocol and protocol != expected:
            raise RuntimeError(f"Expected {expected}, browser reported {protocol}")


def run(args, directories, samples):
    bundles = {key: load_bundle(path) for key, path in directories.items()}
    if any(b.urls.keys() != bundles["standard"].urls.keys() for b in bundles.values()):
        raise ValueError("All compared bundles must cover the same characters")
    visits = list(schedule(bundles, args.sample or samples.keys(), args.runs, args.next_sample))
    root = "/" + secrets.token_urlsafe(24)

    def prepare(visit):
        prefix = f"{root}/{visit.namespace}/assets/"
        return dict(path=f"{root}/{visit.namespace}/{visit.cache}", prefix=prefix,
                    bundle=visit.bundle, html=page(samples[visit.sample], prefix).decode())

    first = prepare(visits[0])
    config = dict(protocol=args.protocol, first=first, latency=args.latency_ms, kbps=args.kbps,
                  bundles={k: dict(directory=str(path.resolve()), files=list(bundles[k].sizes))
                           for k, path in directories.items()})
    rows = []
    with certificate_for(args) as certificate:
        if certificate:
            config.update(cert=str(certificate.cert), key=str(certificate.key))
        with serve(config) as (origin, server, messages):
            url = origin + first["path"]
            with launch(args.browser, args.executable, url, certificate) as proc:
                for index, visit in enumerate(visits):
                    message = receive(messages, args.timeout, proc)
                    validate_protocol(args.protocol, message)
                    sent = [(item["file"], item["bytes"]) for item in message["sent"]]
                    row = measured_row(visit, message["result"], sent, bundles[visit.bundle],
                                       samples[visit.sample], proc)
                    row.update(protocol=message["protocol"],
                               asset_connections=len({s["connection"] for s in message["sent"]}))
                    rows.append(row)
                    print(f"[{index + 1}/{len(visits)}] {args.protocol} {visit.bundle} "
                          f"{visit.sample} {visit.cache} {row['body_bytes']:,} B  "
                          f"{row['fonts_ready_ms']:.1f} ms", flush=True)
                    send(server, prepare(visits[index + 1]) if index + 1 < len(visits) else None)
                if not receive(messages, 5).get("finished"):
                    raise RuntimeError("Missing final response")
    return rows


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["bundle"], row["start_sample"], row["sample"], row["cache"]].append(row)
    summary = []
    for (bundle, start, sample, cache), trials in groups.items():
        item = dict(bundle=bundle, start_sample=start, sample=sample, cache=cache, runs=len(trials))
        for key in METRICS:
            values = [row[key] for row in trials]
            item[key] = statistics.median(values) if None not in values else None
        item["warnings"] = sum(bool(r["missing_cold"] or r["unexpected"] or r["unsupported"])
                               for r in trials)
        summary.append(item)
    return summary


def markdown(report):
    def display(value, digits=1):
        return "—" if value is None else f"{value:.{digits}f}"

    def label(text):
        return " ".join(html.escape(text).splitlines()).replace("|", r"\|")

    lines = [
        "## ブラウザ実測",
        "",
        f"{report['browser']} · {report['protocol']} ({report['scheme']}) · {report['runs']} 回の中央値 · 追加遅延 {report['latency_ms']} ms · "
        + (f"共有帯域 {report['kbps']} kbit/s" if report["kbps"] else "帯域制限なし"),
        "",
        "| 版 | サンプル | 訪問 | 接続数 | WOFF2 件数 | CSS + WOFF2 kB | Ready ms | FCP ms | LCP ms | CLS | 注意 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in report["median"]:
        title = label(r["sample"])
        if r["cache"] == "next":
            title = label(r["start_sample"]) + " → " + title
        values = [r["bundle"], title, r["cache"], str(r["asset_connections"]), str(r["woff2_requests"]),
                  display(r["body_bytes"] / 1000), display(r["fonts_ready_ms"]),
                  display(r["fcp_ms"]), display(r["lcp_ms"]), display(r["cls"], 4),
                  str(r["warnings"])]
        lines.append("| " + " | ".join(values) + " |")
    lines.extend([
        "",
        "接続数は CSS・WOFF2 を送った接続の数、転送量は応答本体の合計です。Ready はナビゲーション開始から "
        "document.fonts.ready までの時間です。LCP と CLS は初期表示の観測期間に限ります。",
        "未取得値は — で示します。注意欄は未収録文字や想定と異なるリクエストがあった試行数です。",
        "ブラウザ、表示領域、行幅、メモリ、リクエストの詳細は browser.json に記録しています。",
    ])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--webfont", type=Path, required=True)
    parser.add_argument("--lite", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--samples", type=Path, default=HERE / "samples.json")
    parser.add_argument("--sample", action="append", help="Sample label, repeatable. Defaults to all.")
    parser.add_argument("--next-sample", help="Also visit this sample using the same cache.")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--browser", choices=("chromium", "firefox", "safari", "manual"),
                        default="safari" if sys.platform == "darwin" else "chromium")
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--protocol", choices=("h2", "http/1.1"),
                        help="Default h2 for isolated browsers, http/1.1 for Safari/manual.")
    parser.add_argument("--tls-cert", type=Path, help="Trusted PEM chain for 127.0.0.1")
    parser.add_argument("--tls-key", type=Path, help="Matching PEM private key")
    parser.add_argument("--latency-ms", type=int, default=0)
    parser.add_argument("--kbps", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=90, help="Seconds per navigation")
    parser.add_argument("--output", type=Path, default=Path("dist/browser"))
    args = parser.parse_args()
    if min(args.runs, args.timeout) < 1 or min(args.latency_ms, args.kbps) < 0:
        parser.error("Use positive runs/timeout and nonnegative latency/bandwidth")
    if args.browser == "safari" and sys.platform != "darwin":
        parser.error("Safari requires macOS")
    if args.executable and args.browser not in {"chromium", "firefox"}:
        parser.error("--executable requires chromium or firefox")
    isolated = args.browser in {"chromium", "firefox"}
    if not args.protocol:
        args.protocol = "h2" if isolated else "http/1.1"
    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("Supply --tls-cert and --tls-key together")
    if args.protocol == "h2" and not isolated and not args.tls_cert:
        parser.error("Safari/manual h2 requires a trusted --tls-cert and --tls-key for 127.0.0.1")
    samples = json.loads(args.samples.read_text(encoding="utf-8"))
    if not isinstance(samples, dict) or not samples or any(
        not k.strip() or not isinstance(v, str) or not v.strip() for k, v in samples.items()
    ):
        parser.error("Expected a nonempty JSON object of sample names and texts")
    for key in [*(args.sample or []), args.next_sample]:
        if key is not None and key not in samples:
            parser.error(f"Unknown sample: {key}")
    if args.sample and len(args.sample) != len(set(args.sample)):
        parser.error("Specify each --sample only once")
    samples = {k: re.sub(r"[\t\n\r\f]", " ", v) for k, v in samples.items()}
    directories = {"standard": args.webfont}
    if args.lite:
        directories["lite"] = args.lite
    if args.reference:
        directories["reference"] = args.reference
    rows = run(args, directories, samples)
    report = dict(browser=args.browser, protocol=args.protocol, runs=args.runs,
                  scheme="https" if isolated or args.tls_cert else "http", latency_ms=args.latency_ms,
                  kbps=args.kbps, median=summarize(rows), visits=rows)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "browser.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (args.output / "browser.md").write_text(markdown(report), encoding="utf-8")


if __name__ == "__main__":
    main()
