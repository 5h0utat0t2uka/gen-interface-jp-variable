"""Adapt the vendored Japanese frequency groups for multilingual web pages."""

from collections.abc import Iterable

from webfont.build import WebFontSubset, build_google_japanese_subset_plan

# A space, an uppercase N, or a common punctuation mark should never pull in
# kana or kanji for an English page. Keep the alphabet together for kerning.
_LATIN = set(range(0x20, 0x7F)) | set(map(ord, "\u00a0¥‘’“”–—"))
# The kana blocks are split before the na row. Avoid putting the entire
# syllabary (and the associated OpenType substitutions) in one large file.
_GROUPS = (
    ("latin", _LATIN),
    ("hiragana-a", range(0x3040, 0x306A)),
    ("hiragana-na", range(0x306A, 0x30A0)),
    ("katakana-a", range(0x30A0, 0x30CA)),
    ("katakana-na", range(0x30CA, 0x3100)),
    ("punctuation", tuple(map(ord, "　、。「」『』【】〈〉《》…！？（）［］：；％＆＋／－〜～※，．‧"))),
    ("interface", tuple(map(ord, "検索結果一覧詳細表示情報設定確認変更登録更新保存削除追加編集選択戻次開閉入力送信取消内容画面利用終了"))),
    ("calendar", tuple(map(ord, "年月日時分秒曜火水木金土午前後点今週間"))),
)


def build_subset_plan(font_codepoints: Iterable[int]) -> list[WebFontSubset]:
    """Assign each supported code point exactly once, retaining fallback coverage."""
    supported = set(font_codepoints)
    remaining = supported.copy()
    plan = []
    for name, candidates in _GROUPS:
        points = remaining.intersection(candidates)
        if points:
            plan.append(WebFontSubset(name, tuple(sorted(points)), "shared web text"))
            remaining.difference_update(points)

    # Start with the complete reference plan so removing common characters
    # cannot reshuffle the fallback buckets. Keep small remainders together.
    for group in build_google_japanese_subset_plan(supported):
        points = tuple(cp for cp in group.codepoints if cp in remaining)
        if not points:
            continue
        if len(points) < 40 or group.name.startswith("google-japanese-extra-"):
            plan.append(WebFontSubset(group.name, points, group.note))
        else:
            mid = len(points) // 2
            for i, part in enumerate((points[:mid], points[mid:])):
                plan.append(WebFontSubset(f"{group.name}-{i}", part, group.note))
    return plan
