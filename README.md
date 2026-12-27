# Gen Interface JP Variable

[![Release](https://img.shields.io/github/v/release/5h0utat0t2uka/gen-interface-jp-variable)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest)
[![CI](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/ci.yml)
[![CodeQL](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/github-code-scanning/codeql)

[![Code license: MIT](https://img.shields.io/badge/code-MIT-blue)](LICENSE)
[![Font license: OFL 1.1](https://img.shields.io/badge/fonts-OFL_1.1-blue)](#出典とライセンス)

[Gen Interface JP](https://github.com/yamatoiizuka/gen-interface-jp) をベースにした非公式の可変フォントです。
欧文には Inter、和文には Noto Sans JP を使用しています。
本文と見出し（Display）を 1 ファミリーに収録し、太さと光学サイズを独立して調整できます。

| 軸 | 範囲 | デスクトップ用 TTF の既定値 |
| --- | --- | --- |
| 太さ（`wght`） | 100〜800 | 400 |
| 光学サイズ（`opsz`） | 14（本文）〜32（Display） | 14 |

Web では通常の太さ（`font-weight: normal`）は 400 です。漢字・ひらがな・カタカナを含む WOFF2 は内部の基準を 100 にしていますが、CSS の指定方法は変わりません。

`opsz` を大きくすると欧文の字形が変わり、和文では漢字やかなの字間が詰まります。
通常版と Lite 版の両方で利用できます。v0.10.1 以前の配布ファイルは `wght` のみに対応しています。

## ダウンロード

| 用途 | 最新版のダウンロード | 内容 |
| --- | --- | --- |
| 縦書きや任意合字を使う Web サイト | [Web フォント 通常版（ZIP）](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest/download/gen-interface-jp-variable-webfont.zip) | CSS と文字範囲ごとに分割した WOFF2 |
| 横書き専用の Web サイト | [Web フォント Lite 版（ZIP）](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest/download/gen-interface-jp-variable-webfont-lite.zip) | `gen-interface-jp-variable-webfont-lite.zip`。縦書き機能と任意合字を省略 |
| デスクトップアプリでの利用 | [デスクトップ用フォント（ZIP）](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases/latest/download/gen-interface-jp-variable-ttf.zip) | 可変フォントの TTF ファイル 1 個 |

各 ZIP には著作権表示とライセンスが含まれています。過去のバージョンと各 ZIP のチェックサム（`SHA256SUMS`）は [Releases](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases) から取得できます。

<details>
<summary>ダウンロードしたファイルの検証方法</summary>

同じリリースのフォント用 ZIP すべてと `SHA256SUMS` を同じディレクトリに保存し、次のコマンドを実行します。

```sh
shasum -a 256 -c SHA256SUMS
```

リリースに **Immutable** と表示されている場合は、[GitHub CLI](https://cli.github.com/) でファイルを 1 個ずつ検証することもできます。`tag` をダウンロード元のタグに、`file` を確認する ZIP または `SHA256SUMS` に置き換えます。

```sh
repo=5h0utat0t2uka/gen-interface-jp-variable
tag=vX.Y.Z
file=gen-interface-jp-variable-webfont.zip

gh release verify "$tag" --repo "$repo"
gh release verify-asset "$tag" "$file" --repo "$repo"
gh attestation verify "$file" --repo "$repo" \
  --signer-workflow "$repo/.github/workflows/ci.yml" \
  --source-ref "refs/tags/$tag"
```

最初の 2 コマンドは GitHub が発行したリリースの証明と配布ファイルの一致を確認します。最後のコマンドは、そのファイルを指定したタグの CI がビルドしたことを確認します。v0.13.0 以前にはこれらの証明はありません。

</details>

## Web サイトで使う

通常版と Lite 版からどちらか一方を選びます。両版の収録文字、可変軸、CSS は共通です。
Lite 版も横書きのカーニングや濁点の合成に対応しています。縦書きや任意合字（`dlig`）を使う場合は通常版を選んでください。

Web フォントの ZIP をプロジェクトのルートに置きます。以下は通常版の例です。
Lite 版では ZIP 名を `gen-interface-jp-variable-webfont-lite.zip` に読み替えてください。
`variable.css` は相対パスで WOFF2 を参照するため、`w/` と同じ階層に置いてください。

### Next.js（App Router）

ZIP を `src/fonts/` 以下に展開します。著作権表示とライセンスは、サイトから参照できるように `public/licenses/` 以下にもコピーします。

```sh
mkdir -p src/fonts/gen-interface-jp-variable
unzip gen-interface-jp-variable-webfont.zip -d src/fonts/gen-interface-jp-variable
mkdir -p public/licenses/gen-interface-jp-variable
cp src/fonts/gen-interface-jp-variable/*.txt public/licenses/gen-interface-jp-variable/
```

[ルートレイアウト](https://nextjs.org/docs/app/getting-started/css#global-css)（例：`src/app/layout.tsx`）の先頭で `variable.css` をインポートします。
以下は `@/` が `src/` を指す場合の例です。

```tsx
import "@/fonts/gen-interface-jp-variable/variable.css";
```

エイリアスを使わない場合は、`src/app/layout.tsx` から `import "../fonts/gen-interface-jp-variable/variable.css";` と指定できます。
Turbopack の本番ビルドでは、CSS と参照先の WOFF2 にハッシュ付きのファイル名が付くため、`<link>` の追加やフォント用のキャッシュ設定は不要です。

### HTML・Astro（公開ディレクトリから配信する場合）

以下は `public/` がサイトのルートとして配信される場合の例です。

```sh
mkdir -p public/fonts/gen-interface-jp-variable
unzip gen-interface-jp-variable-webfont.zip -d public/fonts/gen-interface-jp-variable
```

HTML の `<head>` でスタイルシートを読み込みます。サイトをサブパスで公開する場合は、`href` にそのパスを含めてください。

```html
<link rel="stylesheet" href="/fonts/gen-interface-jp-variable/variable.css" />
```

### フォントの指定（共通）

サイトの CSS（Next.js では `globals.css` など）で `font-family` に `"Gen Interface JP Variable"` を指定します。`font-weight` には 650 のような中間の値も使えます。

```css
body {
  font-family: "Gen Interface JP Variable", sans-serif;
  font-weight: 400;
  font-optical-sizing: auto;
}

h1 {
  font-weight: 650;
}
```

対応ブラウザでは [`font-optical-sizing: auto`](https://developer.mozilla.org/ja/docs/Web/CSS/Reference/Properties/font-optical-sizing)（初期値）で文字サイズに応じて光学サイズが変わります。旧版から更新すると、同じ文字サイズでも字間や折り返しが変わることがあります。

従来の本文用の設定を維持して見出しだけを Display にする場合は、次のように固定できます。
`opsz` はフォント内の光学サイズを指定する値です。画面上の文字の大きさは `font-size` で指定します。

```css
body {
  font-optical-sizing: none;
  font-variation-settings: "opsz" 14;
}

h1 {
  font-weight: 650;
  font-variation-settings: "opsz" 32;
}
```

中間のデザインには `"opsz" 23` のような値も指定できます。
ブラウザは `variable.css` の `unicode-range` に基づいて、ページに使う文字に応じた WOFF2 を読み込みます。
各ファイルに両軸が含まれるため、太さや光学サイズごとに別の CSS や WOFF2 を読み込む必要はありません。
更新時は `variable.css` と `w/` を同じバージョンのものにまとめて入れ替えてください。

## デスクトップで使う

デスクトップ用の ZIP を展開し、`GenInterfaceJPVariable.ttf` を OS にインストールします。
可変フォントに対応したアプリで「Gen Interface JP Variable」を選び、ウェイトと光学サイズを調整します。
既定は本文用の Regular（`wght` 400、`opsz` 14）です。

## ソースからビルドする

Apple Silicon 搭載の Mac と x86_64 Linux で、Nix を使ってフォントを生成できます。
ビルド手順とテスト方法は [開発ガイド](docs/ARCHITECTURE.md) を参照してください。

### Web フォントの転送量を比較する

本文と Display の計 16 個のマスターから、比較用と配布用の Web フォントを生成します。英語、記事、設定画面、フォームなどの文面で、初回読み込みに必要な容量とファイル数を比較できます。

```sh
nix build .#benchmark -o result-benchmark
cat result-benchmark/benchmark.md         # 比較用 → 通常版
cat result-benchmark/lite/benchmark.md    # 通常版 → Lite 版
```

結果は CSS の文字範囲と生成ファイルの実サイズから算出した推定値です。
実際の転送量や描画時間を調べるには、インストール済みのブラウザで通常版と Lite 版を計測できます。macOS は Safari、Linux は Chromium 系が既定です。

```sh
# Chrome または Chromium を使って HTTP/2 で測る
nix run .#browser-benchmark -- --browser chromium --protocol h2 \
  --sample 記事本文 --next-sample 入力フォーム
cat dist/browser/browser.md
```

初回、再訪、別ページへの遷移をそれぞれ 3 回測ります。Firefox では `--browser firefox` を指定します。
Chromium 系と Firefox は HTTP/2 が既定です。比較用に `--protocol http/1.1` も選べます。
Safari は HTTP/1.1 が既定で、HTTP/2 には端末で信頼済みのローカル証明書が必要です。測定中はタブを前面に保ってください。
[計測条件と各指標の読み方](docs/ARCHITECTURE.md#ブラウザでの実測) と [独自の文面を使う方法](docs/ARCHITECTURE.md#独自の文面を使う) も参照してください。

## 出典とライセンス

- ビルドコードとドキュメントは [MIT License](LICENSE) です。元プロジェクトの作者は Yamato Iizuka 氏です。
- 生成フォントは SIL Open Font License 1.1 です。再配布時は `NOTICE.txt`、`OFL-Inter.txt`、`OFL-NotoSansJP.txt` を同梱してください。
- 入力フォントのライセンスは [Inter](vendor/fonts/Inter-4.1/LICENSE.txt) と [Noto Sans JP](vendor/fonts/Noto_Sans_JP/OFL.txt) を参照してください。
- 日本語の分割定義は [googlefonts/nam-files](https://github.com/googlefonts/nam-files) のデータを使用しています（[Apache License 2.0](vendor/nam-files/LICENSE)）。
