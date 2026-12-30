# Gen Interface JP Variable

[![Release](https://img.shields.io/github/v/release/5h0utat0t2uka/gen-interface-jp-variable)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest) [![Downloads](https://img.shields.io/github/downloads/5h0utat0t2uka/gen-interface-jp-variable/total)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases)
[![CI](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/ci.yml)
[![CodeQL](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/github-code-scanning/codeql)

[![Code license: MIT](https://img.shields.io/badge/code-MIT-blue)](LICENSE)
[![Font license: OFL 1.1](https://img.shields.io/badge/fonts-OFL_1.1-blue)](#ライセンス)

[Gen Interface JP](https://github.com/yamatoiizuka/gen-interface-jp) をベースにした可変フォントです。
欧文には Inter、和文には Noto Sans JP を使用しています。

## ダウンロード

| 最新版（ZIP） | 用途 |
| --- | --- |
| [Web 通常版](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest/download/gen-interface-jp-variable-webfont.zip) | 縦書きや任意合字（`dlig`）を使うサイト向け |
| [Web 軽量版](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest/download/gen-interface-jp-variable-webfont-lite.zip) | 縦書き機能と任意合字を省いた軽量版 |
| [デスクトップ版](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest/download/gen-interface-jp-variable-ttf.zip) | アプリ用の可変フォント（TTF） |

[ファイルの検証方法](docs/ARCHITECTURE.md#ファイルの検証方法)

## Web で使う

通常版か Lite 版の ZIP を公開ディレクトリの `fonts/` に展開し、`variable.css` と `w/` を同じ階層に置きます。
HTML の `<head>` で CSS を読み込みます。

```html
<link rel="stylesheet" href="/fonts/variable.css" />
```

```css
body {
  font-family: "Gen Interface JP Variable", sans-serif;
}

h1 {
  font-weight: 650;
  font-variation-settings: "PNWD" 70;
}
```

## 可変軸

| 軸 | 範囲 | 使い方 |
| --- | --- | --- |
| 太さ（`wght`） | 100〜800 | `font-weight` で指定。標準は 400 |
| 光学サイズ（`opsz`） | 8〜32 | 小さい文字は 8、本文は 14、見出しは 32 が目安 |
| 約物幅（`PNWD`） | 50〜100 | 横書きの句読点や括弧は 50 で半角、83 で標準、100 で全角 |

対応ブラウザでは文字サイズに応じて光学サイズが自動で変わります。
光学サイズも指定する場合は `font-variation-settings: "opsz" 14, "PNWD" 70;` のようにまとめて書きます。`PNWD` は大文字で指定します。

[ビルドとテストの手順](docs/ARCHITECTURE.md)

## ライセンス

- コードとドキュメントは [MIT License](LICENSE) です。
- フォントは SIL Open Font License 1.1（[Inter](vendor/fonts/Inter-4.1/LICENSE.txt)・[Noto Sans JP](vendor/fonts/Noto_Sans_JP/OFL.txt)）です。再配布時は ZIP 内の `NOTICE.txt`、`OFL-Inter.txt`、`OFL-NotoSansJP.txt` を同梱してください。
- 日本語の分割定義には [googlefonts/nam-files](https://github.com/googlefonts/nam-files)（[Apache License 2.0](vendor/nam-files/LICENSE)）を使用しています。
