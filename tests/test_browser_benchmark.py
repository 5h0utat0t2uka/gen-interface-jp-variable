"""Exercise cache isolation and accounting without a browser inside a Nix build."""
import errno
import os
from pathlib import Path
import sys

import pytest

from benchmarks import browser
from benchmarks.benchmark import Bundle


def test_profile_cleanup_retries_a_late_write(monkeypatch):
    delays = []
    rmdir = os.rmdir

    def write_after_scan(path, *args, **kwargs):
        if not delays:
            (default / "late-write").touch()
        return rmdir(path, *args, **kwargs)

    monkeypatch.setattr(browser.time, "sleep", delays.append)
    with browser.browser_profile() as profile:
        default = Path(profile) / "Default"
        default.mkdir()
        monkeypatch.setattr(os, "rmdir", write_after_scan)
    assert len(delays) == 1
    assert not Path(profile).exists()


@pytest.mark.parametrize("error, retries", [(errno.ENOTEMPTY, 4), (errno.EIO, 0)])
def test_profile_cleanup_reports_errors(error, retries, tmp_path, monkeypatch):
    delays = []

    def fail(*args, **kwargs):
        raise OSError(error, "cannot remove profile")

    monkeypatch.setattr(browser.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(browser.time, "sleep", delays.append)
    with pytest.raises(OSError) as caught:
        with browser.browser_profile():
            monkeypatch.setattr(os, "rmdir", fail)
    assert caught.value.errno == error
    assert len(delays) == retries


def test_only_the_same_trial_shares_asset_urls():
    visits = list(browser.schedule(["standard", "lite"], ["article", "form"], 2, "form"))
    assert len(visits) == 20
    assert len({v.namespace for v in visits}) == 8
    for i in range(1, 9):
        group = [v for v in visits if v.namespace == i]
        assert len({(v.run, v.start_sample, v.bundle) for v in group}) == 1
        assert group[0].cache == "cold" and group[1].cache == "repeat"
        assert group[0].sample == group[1].sample == group[0].start_sample
        if group[0].sample == "article":
            assert (group[2].sample, group[2].cache) == ("form", "next")
        else:
            assert len(group) == 2


def test_actual_responses_include_duplicates_and_exclude_cached_resources():
    bundle = Bundle({65: "w/001.woff2"}, {"w/001.woff2": 42}, b"css")
    cold, repeat = browser.schedule(["standard"], ["A"], 1, None)
    cached = {"resources": [{"encoded_bytes": 42, "transfer_bytes": 0}]}
    sent = [("variable.css", 4), ("w/002.woff2", 3), ("w/002.woff2", 3)]
    first = browser.measured_row(cold, cached, sent, bundle, "A★", None)
    assert (first["body_bytes"], first["css_bytes"], first["woff2_bytes"]) == (10, 4, 6)
    assert first["woff2_requests"] == 2
    assert first["unexpected"] == ["w/002.woff2"]
    assert first["missing_cold"] == ["w/001.woff2"]
    assert first["unsupported"] == ["U+2605"]
    second = browser.measured_row(repeat, cached, [], bundle, "A", None)
    assert second["body_bytes"] == second["woff2_requests"] == 0
    assert second["missing_cold"] == [] and second["browser_pss_kib"] is None


def test_failed_or_empty_cold_visits_are_not_savings():
    cold, _ = browser.schedule(["standard"], ["test"], 1, None)
    bundle = Bundle({}, {}, b"")
    with pytest.raises(RuntimeError, match="font error"):
        browser.measured_row(cold, {"error": "font error"}, [], bundle, "A", None)
    with pytest.raises(RuntimeError, match="cold"):
        browser.measured_row(cold, {}, [("variable.css", 4)], bundle, "A", None)


def test_medians_keep_unknowns_and_different_starting_pages_separate():
    rows = []
    for visit in browser.schedule(["lite"], ["x|y", "b"], 3, "end"):
        if visit.cache == "next":
            rows.append({**vars(visit), **dict.fromkeys(browser.METRICS, 0),
                         "fonts_ready_ms": [1, 50, 2][visit.run - 1],
                         "lcp_ms": None if visit.run == 1 else 2,
                         "missing_cold": [], "unsupported": [], "unexpected": visit.run == 2})
    summary = browser.summarize(rows)
    assert len(summary) == 2
    for item in summary:
        assert item["fonts_ready_ms"] == 2 and item["warnings"] == 1
        assert item["lcp_ms"] is None and item["cls"] == 0
    md = browser.markdown(dict(browser="manual", protocol="h2", scheme="https", runs=3,
                               latency_ms=0, kbps=0, median=summary))
    assert r"x\|y → end" in md and "—" in md


def test_sample_is_text_and_protocols_are_collected():
    output = browser.page('<script>alert("test")</script>', "/assets/").decode()
    assert '<script>alert(' not in output and "&lt;script&gt;" in output
    assert output.index("variable.css") < output.index("document.fonts.ready")
    assert "nextHopProtocol" in output


@pytest.mark.parametrize("server, navigation, font", [
    ("http/1.1", "h2", "h2"), ("h2", "http/1.1", "h2"), ("h2", "h2", "http/1.1"),
])
def test_protocol_fallback_is_an_error(server, navigation, font):
    message = {"protocol": server, "result": {
        "navigation_protocol": navigation, "resources": [{"next_hop_protocol": font}]}}
    with pytest.raises(RuntimeError, match="Expected h2"):
        browser.validate_protocol("h2", message)


def test_cache_hits_need_not_have_a_resource_protocol():
    browser.validate_protocol("h2", {"protocol": "h2", "result": {
        "navigation_protocol": "h2", "resources": [{"next_hop_protocol": None}]}})


@pytest.mark.parametrize("engine, protocol", [
    ("chromium", "h2"), ("firefox", "h2"), ("manual", "http/1.1"),
])
def test_protocol_defaults(engine, protocol, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", [
        "browser", "--browser", engine, "--webfont", ".", "--output", str(tmp_path)])
    monkeypatch.setattr(browser, "run", lambda *args: [])
    browser.main()
    assert protocol in (tmp_path / "browser.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("flags", [
    ["--protocol", "h3"], ["--browser", "manual", "--protocol", "h2"],
    ["--tls-cert", "a"], ["--tls-key", "b"],
    ["--kbps", "-1"], ["--runs", "0"], ["--sample", "unknown"],
    ["--next-sample", "unknown"], ["--sample", "English", "--sample", "English"],
])
def test_invalid_settings_fail_before_launch(flags, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["browser", "--webfont", ".", *flags])
    with pytest.raises(SystemExit) as exc:
        browser.main()
    assert exc.value.code == 2
