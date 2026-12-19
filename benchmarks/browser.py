"""Measure generated bundles in real browsers over a private loopback origin."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import brotli

from benchmarks.benchmark import load_bundle

HERE = Path(__file__).resolve().parent
JS = (HERE / "measure.js").read_text(encoding="utf-8")
METRICS = ("woff2_requests", "body_bytes", "fonts_ready_ms", "fcp_ms", "lcp_ms", "cls",
           "browser_pss_kib", "loaded_faces", "height_px")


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


class Link:
    """One shared byte budget across concurrent CSS and WOFF2 responses."""

    def __init__(self, latency_ms, kbps):
        self.delay = latency_ms / 1000
        self.rate = kbps * 1000 / 8
        self.available = 0
        self.lock = threading.Lock()

    def send(self, stream, body):
        time.sleep(self.delay)
        if not self.rate:
            stream.write(body)
            return
        for start in range(0, len(body), 8192):
            chunk = body[start:start + 8192]
            with self.lock:
                finish = max(time.monotonic(), self.available) + len(chunk) / self.rate
                self.available = finish
            time.sleep(max(0, finish - time.monotonic()))
            stream.write(chunk)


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


def assets_for(directory, bundle):
    # Only serve the exact paths accepted by load_bundle. Preload outside timed visits.
    return {"variable.css": brotli.compress(bundle.css, quality=5),
            **{name: (directory / name).read_bytes() for name in bundle.sizes}}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass  # The random URL is a capability. Do not log it or the sample.

    def respond(self, body, mime, *, asset=False, compressed=False):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public,max-age=3600,immutable" if asset else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if mime == "text/css":
            self.send_header("Vary", "Accept-Encoding")
        if compressed:
            self.send_header("Content-Encoding", "br")
        if mime.startswith("text/html"):
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'self' 'unsafe-inline'; "
                             "script-src 'unsafe-inline'; font-src 'self'; img-src data:; "
                             "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        if asset:
            self.server.link.send(self.wfile, body)
        else:
            self.wfile.write(body)

    def do_GET(self):
        server = self.server
        if self.headers.get("Host") != server.host:
            return self.send_error(403)
        if self.path == server.path:
            return self.respond(page(server.text, server.prefix), "text/html; charset=utf-8")
        if not self.path.startswith(server.prefix):
            return self.send_error(404)
        key = self.path[len(server.prefix):]
        if key not in server.assets:
            return self.send_error(404)
        body = server.assets[key]
        css = key == "variable.css"
        compressed = css and "br" in (s.strip() for s in self.headers.get("Accept-Encoding", "").split(","))
        if css and not compressed:
            body = brotli.decompress(body)
        # Record actual server responses, including repeated or unexpected requests.
        server.sent.append((key, len(body)))
        self.respond(body, "text/css" if css else "font/woff2", asset=True, compressed=compressed)

    def do_POST(self):
        server = self.server
        if (self.path != server.path or self.headers.get("Host") != server.host
                or self.headers.get("Origin") != server.origin
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 2_000_000:
                return self.send_error(413)
            result = json.loads(self.rfile.read(size))
            if not isinstance(result, dict):
                return self.send_error(400)
        except ValueError:
            return self.send_error(400)
        server.reports.put(result)
        # The driver inspects this visit before permitting the next navigation.
        next_path = server.resume.get(timeout=30)
        self.respond(json.dumps({"next": next_path}).encode(), "application/json")
        if not next_path:
            server.finished.set()


class Server(ThreadingHTTPServer):
    request_queue_size = 64

    def __init__(self, link):
        super().__init__(("127.0.0.1", 0), Handler)
        self.link = link
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.root = "/" + secrets.token_urlsafe(24)
        self.reports = queue.Queue()
        self.resume = queue.Queue()
        self.finished = threading.Event()

    def prepare(self, visit, text, assets):
        self.path = f"{self.root}/{visit.namespace}/{visit.cache}"
        self.prefix = f"{self.root}/{visit.namespace}/assets/"
        self.text, self.assets, self.sent = text, assets, []
        return self.path


@contextmanager
def launch(browser, executable, url):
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
    with tempfile.TemporaryDirectory(prefix="font-bench-") as profile:
        flags = (["--headless", "--no-first-run", "--disable-background-networking",
                  "--window-size=1280,900", f"--user-data-dir={profile}"] if browser == "chromium"
                 else ["--headless", "--no-remote", "--profile", profile, "--width", "1280",
                       "--height", "900"])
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


def run(args, directories, samples):
    bundles = {key: load_bundle(path) for key, path in directories.items()}
    if any(b.urls.keys() != bundles["standard"].urls.keys() for b in bundles.values()):
        raise ValueError("All compared bundles must cover the same characters")
    assets = {k: assets_for(directory, bundles[k]) for k, directory in directories.items()}
    visits = list(schedule(bundles, args.sample or samples.keys(), args.runs, args.next_sample))
    rows = []
    with Server(Link(args.latency_ms, args.kbps)) as server:
        def prepare(visit):
            return server.prepare(visit, samples[visit.sample], assets[visit.bundle])

        url = server.origin + prepare(visits[0])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with launch(args.browser, args.executable, url) as proc:
                for index, visit in enumerate(visits):
                    deadline = time.monotonic() + args.timeout
                    while True:
                        try:
                            result = server.reports.get(timeout=0.5)
                            break
                        except queue.Empty:
                            if proc and proc.poll() is not None:
                                raise RuntimeError(f"Browser exited with code {proc.returncode}")
                            if time.monotonic() >= deadline:
                                raise TimeoutError(f"No result for {visit.bundle}/{visit.sample}")
                    next_path = None
                    try:
                        row = measured_row(visit, result, server.sent, bundles[visit.bundle],
                                           samples[visit.sample], proc)
                        rows.append(row)
                        print(f"[{index + 1}/{len(visits)}] {visit.bundle} {visit.sample} {visit.cache} "
                              f"{row['body_bytes']:,} B  {row['fonts_ready_ms']:.1f} ms", flush=True)
                        if index + 1 < len(visits):
                            next_path = prepare(visits[index + 1])
                    finally:
                        server.resume.put(next_path)
                if not server.finished.wait(5):
                    raise RuntimeError("Missing final response")
        finally:
            server.shutdown()
            thread.join()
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
        f"{report['browser']} · {report['runs']} 回の中央値 · 追加遅延 {report['latency_ms']} ms · "
        + (f"共有帯域 {report['kbps']} kbit/s" if report["kbps"] else "帯域制限なし"),
        "",
        "| 版 | サンプル | 訪問 | WOFF2 件数 | CSS + WOFF2 kB | Ready ms | FCP ms | LCP ms | CLS | 注意 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in report["median"]:
        title = label(r["sample"])
        if r["cache"] == "next":
            title = label(r["start_sample"]) + " → " + title
        values = [r["bundle"], title, r["cache"], str(r["woff2_requests"]),
                  display(r["body_bytes"] / 1000), display(r["fonts_ready_ms"]),
                  display(r["fcp_ms"]), display(r["lcp_ms"]), display(r["cls"], 4),
                  str(r["warnings"])]
        lines.append("| " + " | ".join(values) + " |")
    lines.extend([
        "",
        "転送量はサーバーが送った応答本体のみです。Ready はナビゲーション開始から "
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
    report = dict(browser=args.browser, runs=args.runs, latency_ms=args.latency_ms,
                  kbps=args.kbps, median=summarize(rows), visits=rows)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "browser.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (args.output / "browser.md").write_text(markdown(report), encoding="utf-8")


if __name__ == "__main__":
    main()
