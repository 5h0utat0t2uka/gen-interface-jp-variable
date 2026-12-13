# Gen Interface JP Variable

[Gen Interface JP](https://github.com/yamatoiizuka/gen-interface-jp) をベースにした非公式の実験版です。通常版を対象に、太さを 100〜800 の範囲で連続的に変更できます。標準値は 400 です。Display 版と既存の npm 配布処理は静的フォント用です。

## ビルド

Apple Silicon の macOS と x86_64 Linux を対象にしています。Nix の Flakes を有効にしてください。Nix では Python 3.13 を使用し、uv2nix が既存の `uv.lock` を読み込みます。`uv sync` は不要です。

```sh
nix develop
nix build .#variable -o result-variable
nix build .#webfont -o result-webfont
nix flake check
```

- `result-variable/GenInterfaceJPVariable.ttf` がデスクトップ用の可変フォントです。
- Web 用は `result-webfont/` の中身をライセンスとともに配信します。`variable.css` が相対パスで `w/` の WOFF2 ファイルを参照します。
- `nix flake check` では Python テストに加えて TTF の可変軸、サブセットの収録文字、CSS とファイルの対応を確認します。

Next.js では、例えば出力一式を `public/fonts/gen/` にコピーし、ルートレイアウトで `<link rel="stylesheet" href="/fonts/gen/variable.css" />` を読み込みます。

```css
body {
  font-family: "Gen Interface JP Variable", sans-serif;
  font-weight: 425;
}
```

## 生成方法

欧文は全ウェイトを Inter Variable の `opsz=14` から生成します。両端は元の設計どおり 125 と 775 に補正し、中間の字形は静的版と多少異なる可能性があります。和文は元のウェイト補正と字詰めを継承します。8 個のマスターから fontTools で可変フォントを生成し、上流と同じ日本語用分割定義を適用します。本番導入前に中間ウェイトや約物の表示を確認してください。

## 以下は元プロジェクトの説明です

# Gen Interface JP

<p><strong><a href="https://github.com/yamatoiizuka/gen-interface-jp/blob/main/README.md">English</a></strong> | 日本語</p>

[![](https://data.jsdelivr.com/v1/package/npm/gen-interface-jp/badge)](https://www.jsdelivr.com/package/npm/gen-interface-jp)

Gen Interface JP は、デジタルインターフェースのために設計された、欧文と和文の調和を目指す書体です。  
明快な UI 用書体である Inter に Noto Sans JP の和文グリフを合わせ、多言語環境で一貫した読みやすさを実現します。

## Overview

### 2 Families

- **Gen Interface JP**: 汎用／本文用
- **Gen Interface JP Display**: 見出し用

### 8 Weights

- 100: Thin
- 200: ExtraLight
- 300: Light
- 400: Regular
- 500: Medium
- 600: SemiBold
- 700: Bold
- 800: ExtraBold

### Web Fonts

Web プロジェクトにおいて、head 内のスタイルシートの読み込みのみで Web フォントを使用できます。  
[Google Fonts と同様のサブセット化](https://developers.googleblog.com/google-fonts-launches-japanese-support/)により、単一フォントデータと比べ高速な表示を実現しています。

#### Gen Interface JP

```html
<!-- 
 index.html 
 100.css ... 800.css
 -->
<head>
  <link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin />
  <link
    rel="stylesheet"
    href="https://cdn.jsdelivr.net/npm/gen-interface-jp@latest/cdn/400.css"
  />
</head>
```

```css
/* style.css */
body {
  font-family: "Gen Interface JP", sans-serif;
  font-weight: 400; /* 100–800 */
}
```

#### Gen Interface JP Display

```html
<!-- 
 index.html 
 display-100.css ... display-800.css
 -->
<head>
  <link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin />
  <link
    rel="stylesheet"
    href="https://cdn.jsdelivr.net/npm/gen-interface-jp@latest/cdn/display-800.css"
  />
</head>
```

```css
/* style.css */
h1,
h2 {
  font-family: "Gen Interface JP Display", sans-serif;
  font-weight: 800; /* 100–800 */
}
```

### CSS List

- `all.css`: 全 16 ウェイトの CSS
- `400.css`: Gen Interface JP Regular (400) の CSS
- `display-400.css`: Gen Interface JP Display Regular (400) の CSS

jsDelivr から直接読む場合は `cdn/*.css`、npm install 後やセルフホストでは
相対 `./w/...` の WOFF2 参照を保つ通常の `.css` を使用してください。

## Repository

```text
src/
  font/       # 中核のフォント生成
  webfont/    # Web フォント配信用 CSS + subset WOFF2
  release/    # GitHub Release / npm 配信用の梱包
site/         # ランディングページ兼フォント表示確認サイト
vendor/
  fonts/      # Inter と Noto Sans JP の入力フォント
  nam-files/  # Web フォント分割用の googlefonts/nam-files データ
docs/
  ARCHITECTURE.ja.md  # ビルドパイプラインの全体仕様
```

このリポジトリの主成果物は `src/font/` で生成するフォントファミリーです。`src/webfont/` と `src/release/` は、その生成物から派生する配信・公開用の工程です。生成物は `dist/` 配下に置かれ、リポジトリにはコミットしません。

ビルドパイプラインや内部仕様の詳細は [`docs/ARCHITECTURE.ja.md`](docs/ARCHITECTURE.ja.md) を参照してください。

## Quick Start

```bash
make font     # dist/ttf/ にフォントを生成
make site     # サイトをビルド (site/dist/)
make serve    # サイトのローカル開発サーバー
```

webfont サブセット化、リリース梱包、テスト、npm 公開などの全コマンドは [`docs/ARCHITECTURE.ja.md`](docs/ARCHITECTURE.ja.md) の「コマンド」を参照してください。

## License

このリポジトリのソースコードは [MIT License](LICENSE)、生成されたフォント本体は [SIL Open Font License 1.1](https://scripts.sil.org/OFL) です。　　

`vendor/` 配下は、それぞれに同梱のライセンスに従います。

## References

- [Noto Sans JP](https://github.com/notofonts/noto-cjk)
- [Inter](https://github.com/rsms/inter)
