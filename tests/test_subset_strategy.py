from webfont.build import build_google_japanese_subset_plan
from webfont.strategy import build_subset_plan


def test_web_groups_are_disjoint_and_preserve_rare_characters():
    latin = set(range(32, 127)) | set(map(ord, "¥\u00a0‘’“”–—"))
    points = latin | set(map(ord, "あいなわアイナワ。、検索設定年月日髙﨑𠮷")) | {0x10FFFF}
    plan = build_subset_plan(points)
    assert plan == build_subset_plan(reversed(sorted(points)))
    by_name = {group.name: set(group.codepoints) for group in plan}
    assert len(by_name) == len(plan)
    assert all(by_name.values())
    assert set.union(*by_name.values()) == points
    assert sum(len(g.codepoints) for g in plan) == len(points)
    assert by_name["latin"] == latin
    for name, text in [
        ("kana-punctuation", "あいなわアイナワ。、"),
        ("interface", "検索設定"), ("calendar", "年月日"),
    ]:
        assert by_name[name] == set(map(ord, text))


def test_kana_and_punctuation_share_one_css_range_group():
    # Cover pairs formerly split between files as well as combining marks.
    points = set(range(0x3040, 0x3100)) | set(map(ord, "　、。「」『』【】〈〉《》…！？（）［］：；％＆＋／－〜～※，．‧"))
    group, = build_subset_plan(points)
    assert set(group.codepoints) == points


def test_secondary_split_preserves_frequency_bands_and_avoids_tiny_fragments():
    # Use actual data, including the fallback characters omitted from nam-files.
    import unicodedata
    points = {cp for cp in range(0x4E00, 0xA000) if unicodedata.name(chr(cp), "")}
    ref = build_google_japanese_subset_plan(points)
    subsets = build_subset_plan(points)
    assert len(ref) < len(subsets) <= 2 * len(ref) + 2
    assert {cp for g in subsets for cp in g.codepoints} == points
    for group in ref:
        children = [g for g in subsets if g.name.startswith(group.name + "-")]
        if children:
            assert len(children) == 2
            a, b = children
            assert 20 <= len(a.codepoints) <= len(b.codepoints) <= len(a.codepoints) + 1
            assert set(a.codepoints + b.codepoints) <= set(group.codepoints)
        if group.name.startswith("google-japanese-extra-"):
            assert group in subsets


def test_one_character_does_not_create_empty_subsets():
    assert build_subset_plan([]) == []
    for char in ("A", "な", "。", "髙", "𠮷"):
        only, = build_subset_plan([ord(char)])
        assert only.codepoints == (ord(char),)
