"""Isolate the TLS material, browser trust and local benchmark server per run."""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time


@dataclass(frozen=True)
class Certificate:
    cert: Path
    key: Path
    # Only the ephemeral pair has a test CA. Supplied certs use normal browser trust.
    ca: Path | None = None


def ephemeral_certificate(root):
    """Issue a one-day leaf for the loopback IP. Never change system trust."""
    ca, signer = root / "ca.pem", root / "ca.key"
    key, csr, cert = root / "server.key", root / "request.pem", root / "server.pem"
    extensions = root / "server.ext"
    extensions.write_text(
        "basicConstraints=critical,CA:FALSE\nsubjectAltName=IP:127.0.0.1\n"
        "extendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature\n", encoding="ascii")
    request = ["openssl", "req", "-new", "-newkey", "ec", "-pkeyopt",
               "ec_paramgen_curve:P-256", "-noenc", "-quiet"]
    subprocess.run([*request, "-x509", "-days", "1", "-subj", "/CN=Font benchmark temporary CA",
                    "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
                    "-addext", "keyUsage=critical,keyCertSign", "-keyout", signer, "-out", ca],
                   check=True)
    subprocess.run([*request, "-subj", "/CN=127.0.0.1", "-keyout", key, "-out", csr], check=True)
    subprocess.run(["openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", signer,
                    "-days", "1", "-extfile", extensions, "-out", cert], check=True)
    signer.unlink()
    return Certificate(cert, key, ca)


def trust_flags(browser, profile, certificate):
    if not certificate or not certificate.ca:
        return []
    if browser == "chromium":
        pem = subprocess.check_output(["openssl", "x509", "-in", certificate.cert, "-pubkey", "-noout"])
        der = subprocess.check_output(["openssl", "pkey", "-pubin", "-outform", "DER"], input=pem)
        pin = base64.b64encode(hashlib.sha256(der).digest()).decode("ascii")
        return ["--ignore-certificate-errors-spki-list=" + pin]
    if browser != "firefox":
        raise ValueError("Automatic trust requires an isolated profile")
    database = "sql:" + str(profile)
    subprocess.run(["certutil", "-N", "-d", database, "--empty-password"], check=True)
    subprocess.run(["certutil", "-A", "-d", database, "-n", "Local font benchmark",
                    "-t", "C,,", "-i", certificate.ca], check=True)
    return []


@contextmanager
def certificate_for(args):
    if args.tls_cert:
        yield Certificate(args.tls_cert, args.tls_key)
    elif args.browser in ("chromium", "firefox"):
        with tempfile.TemporaryDirectory(prefix="font-tls-") as directory:
            yield ephemeral_certificate(Path(directory))
    else:
        yield None


def send(server, data):
    server.stdin.write(json.dumps(data, ensure_ascii=False) + "\n")
    server.stdin.flush()


def receive(messages, timeout, proc=None):
    deadline = time.monotonic() + timeout
    while True:
        try:
            line = messages.get(timeout=0.5)
        except queue.Empty:
            if proc and proc.poll() is not None:
                raise RuntimeError(f"Browser exited with code {proc.returncode}")
            if time.monotonic() >= deadline:
                raise TimeoutError("No benchmark response before the timeout")
        else:
            if line is None:
                raise RuntimeError("Benchmark server exited unexpectedly")
            return json.loads(line)


@contextmanager
def serve(config):
    """Exchange one JSON message per visit. Keep sample text out of argv and logs."""
    source = Path(__file__).with_name("server.mjs")
    messages = queue.Queue()
    with subprocess.Popen(["node", source], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          encoding="utf-8") as server:
        def collect():
            try:
                for line in server.stdout:
                    messages.put(line)
            finally:
                messages.put(None)

        reader = threading.Thread(target=collect, daemon=True)
        reader.start()
        try:
            send(server, config)
            origin = receive(messages, 30)["origin"]
            yield origin, server, messages
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
            reader.join()
