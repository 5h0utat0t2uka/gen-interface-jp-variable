"""Exercise cache isolation and accounting without a browser inside a Nix build."""
import io
import sys
from types import SimpleNamespace

import brotli
import pytest

from benchmarks import browser
from benchmarks.benchmark import Bundle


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
    md = browser.markdown(dict(browser="manual", runs=3, latency_ms=0, kbps=0, median=summary))
    assert r"x\|y → end" in md and "—" in md


def test_sample_is_text_and_assets_are_prepared_outside_the_measurement(tmp_path):
    output = browser.page('<script>alert("test")</script>', "/assets/").decode()
    assert '<script>alert(' not in output and "&lt;script&gt;" in output
    assert output.index("variable.css") < output.index("document.fonts.ready")
    bundle = Bundle({65: "a"}, {"a": 1}, b"css")
    (tmp_path / "a").write_bytes(b"x")
    assets = browser.assets_for(tmp_path, bundle)
    assert brotli.decompress(assets["variable.css"]) == b"css"
    assert assets["a"] == b"x"


def test_responses_share_bandwidth_even_when_their_delays_overlap(monkeypatch):
    delays = []
    monkeypatch.setattr(browser, "time", SimpleNamespace(monotonic=lambda: 0, sleep=delays.append))
    link = browser.Link(50, 8)
    stream = io.BytesIO()
    link.send(stream, b"x" * 1000)
    link.send(stream, b"y" * 500)
    assert delays == [0.05, 1, 0.05, 1.5]
    assert len(stream.getvalue()) == 1500


@pytest.mark.parametrize("flags", [
    ["--kbps", "-1"], ["--runs", "0"], ["--sample", "unknown"],
    ["--next-sample", "unknown"], ["--sample", "English", "--sample", "English"],
])
def test_invalid_settings_fail_before_launch(flags, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["browser", "--webfont", ".", *flags])
    with pytest.raises(SystemExit) as exc:
        browser.main()
    assert exc.value.code == 2
