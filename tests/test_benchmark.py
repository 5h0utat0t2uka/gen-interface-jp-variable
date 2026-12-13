import json
import sys
from pathlib import Path

import pytest

from benchmarks.benchmark import compare, load_bundle, main


def bundle(path, groups):
    (path / "w").mkdir(parents=True)
    rules = []
    for index, (ranges, size) in enumerate(groups):
        name = f"w/{index:03}.woff2"
        (path / name).write_bytes(b"x" * size)
        rules.append(f'@font-face{{src:url("./{name}") format("woff2");unicode-range:{ranges};}}')
    (path / "variable.css").write_text("\n".join(rules), encoding="utf-8")
    return path


def test_compare_counts_urls_once_and_reports_missing_codepoints(tmp_path):
    a = load_bundle(bundle(tmp_path / "a", [("U+20,U+41-43,U+20BB7", 500)]))
    b = load_bundle(bundle(tmp_path / "b", [("U+20,U+41-43", 100), ("U+20BB7", 450)]))
    result = compare(a, b, {"Latin": "A AB\nB", "混在": "A𠮷★"})
    latin, mixed = result["samples"]
    assert latin["optimized"]["woff2_requests"] == 1
    assert latin["optimized"]["woff2_bytes"] == 100
    assert latin["optimized"]["total_bytes"] == 100 + result["optimized"]["css_br_bytes"]
    assert latin["unsupported"] == []
    assert mixed["unsupported"] == ["U+2605"]
    assert mixed["optimized"]["woff2_requests"] == 2
    assert mixed["saved_bytes"] < 0
    assert result["optimized"]["largest_file"] == "w/001.woff2"
    assert result["optimized"]["woff2_bytes"] == 550
    assert result["optimized"]["codepoints"] == 5


@pytest.mark.parametrize("ranges", ["U+41-40", "U+110000", "U+41,U+41", "U+G"])
def test_invalid_range_is_not_silently_counted(tmp_path, ranges):
    with pytest.raises(ValueError):
        load_bundle(bundle(tmp_path / "bad", [(ranges, 20)]))


def test_different_coverage_cannot_look_like_a_saving(tmp_path):
    a = load_bundle(bundle(tmp_path / "a", [("U+41-42", 30)]))
    b = load_bundle(bundle(tmp_path / "b", [("U+41", 10)]))
    with pytest.raises(ValueError, match="identical"):
        compare(a, b, {"test": "B"})


def test_unreferenced_file_is_rejected(tmp_path):
    path = bundle(tmp_path / "bad", [("U+41", 5)])
    (path / "w/001.woff2").touch()
    with pytest.raises(ValueError, match="counts differ"):
        load_bundle(path)


def test_cli_writes_deterministic_private_text_free_reports(tmp_path, monkeypatch):
    path = bundle(tmp_path / "fonts", [("U+20-7E", 100)])
    samples = tmp_path / "input.json"
    samples.write_text('{"A|B":"not included in the report"}', encoding="utf-8")
    out = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", [
        "benchmark.py", "--reference", str(path), "--webfont", str(path),
        "--samples", str(samples), "--output", str(out),
    ])
    main()
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    main()
    assert first == {p.name: p.read_bytes() for p in out.iterdir()}
    assert all(b"not included" not in content for content in first.values())
    assert json.loads(first["benchmark.json"])["samples"][0]["saved_percent"] == 0
    assert b"A\\|B" in first["benchmark.md"]


def test_default_samples_are_valid():
    samples = json.loads((Path(__file__).parents[1] / "benchmarks/samples.json").read_text(encoding="utf-8"))
    assert all(isinstance(text, str) and text.strip() for text in samples.values())
