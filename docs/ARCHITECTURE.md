# 開発ガイド

Gen Interface JP Variable は、Inter と Noto Sans JP からデスクトップ用の TTF と Web 用の WOFF2 を生成します。
サイトへの導入方法は [README](../README.md) を参照してください。

[ビルドとテスト](#ビルドとテスト) · [フォントの設計](#フォントの設計) · [ベンチマーク](#ベンチマーク) · [リリース](#リリース) · [ファイルの検証方法](#ファイルの検証方法)

## ビルドとテスト

Apple Silicon Mac または x86_64 Linux で、Flakes を有効にした Nix を使います。
リポジトリのルートで、必要な形式の[ビルドコマンド](../flake.nix)を実行します。

| コマンド | 出力 |
| --- | --- |
| `nix build` | Web 通常版（`result/variable.css` と `result/w/*.woff2`） |
| `nix build .#webfont-lite -o result-lite` | Web 軽量版（`result-lite/`） |
| `nix build .#variable -o result-ttf` | デスクトップ版（`result-ttf/GenInterfaceJPVariable.ttf`） |
| `nix build .#release -o result-release` | 配布用 ZIP 3 個と `SHA256SUMS`（`result-release/`） |

変更後は次のコマンドで Python と Node.js のテストを実行し、依存関係、組版、CSS、配布用 ZIP を検査します。

```sh
nix flake check --no-update-lock-file -L
```

テストだけを実行する場合は `nix develop -c python -m pytest -q`（Python）または `nix develop -c node tests/test_server.mjs`（Node.js）を使います。

## フォントの設計

1. 本文用と見出し用に、それぞれ 8 段階の太さ（100〜800）の[元データを作ります](../src/font/build.py)。
2. 16 個の元データを[可変フォントにまとめ](../src/variable/build.py)、指定された太さと光学サイズに応じて字形や字間を補間します。
3. [デスクトップ版](../src/variable/desktop.py)は 1 個の TTF、[Web 版](../src/webfont/variable.py)は文字範囲ごとの WOFF2 と CSS として出力します。

### 光学サイズ（opsz）

- 本文の **14** から **8（Micro）** に下げると、[和文の横書きの字間](../src/variable/micro.py)が広がります。欧文と縦送りは本文のままです。
- **14** から **32（Display）** に上げると、欧文は見出し用の字形に変わり、和文は字間が詰まります。

和文は縮小と位置調整の後に一度だけ座標を丸めます。見出し用には本文の輪郭を平行移動し、字間を変えても形を保ちます。

### 約物幅（PNWD）

[`PNWD`](../src/variable/punctuation.py) は句読点や括弧の余白を調整します。横書きは 42 文字が対象です。

| 値 | 横書き | 縦書き（TTF・Web 通常版） |
| --- | --- | --- |
| 50 | 半角（0.5em） | 最大まで詰める |
| **83（既定）** | 光学サイズごとの字間を保つ | 最大の詰め量の 34% を適用 |
| 100 | 全角（1em） | 元の縦送りを保つ |

`ss09` を有効にすると、代替字形の幅が優先されます。
[約物幅の検査](../scripts/check_pnwd.py)では、縦書きの「‧」（U+2027）の位置や、`halt`・`vhal`・`fwid` との併用も確認します。

### 輪郭データの軽量化

太さ（`wght`）による輪郭の変化を、基準の太さからの差分として保存します。

| 出力 | 太さの基準と差分 |
| --- | --- |
| デスクトップ版の和文 | Regular（400）から 100 と 800 の両方向 |
| Web 版（漢字・かなを含むグループ） | Thin（100）から 800 の一方向 |
| Web 版の英数字 | [Inter の輪郭・送り幅・位置調整を移植](../src/webfont/inter.py) |
| Web 版のその他のグループ | Regular（400）から 100 と 800 の両方向 |

Thin を基準にすると、太さの両端を結ぶ差分が 1 本で済みます。CSS の `font-weight: normal` はどのグループでも 400 です。

[和文の輪郭を圧縮](../src/variable/variations.py)するときは、直線補間の誤差が全点で 3 単位以内（1em = 2,048 単位）の場合だけ、中間の補正を省きます。[文字の送り幅](../src/webfont/advances.py)は別に保持します。

### Web フォントの分割

ブラウザは `variable.css` の `unicode-range` を見て、ページに必要な WOFF2 を読み込みます。
[分割処理](../src/webfont/strategy.py)では、字間の調整が必要な文字をまとめてから、残りを小さく分けます。

1. 英数字は半角スペースや結合記号と、かなは主要な約物とまとめます。たとえば「す」と「。」を別々のファイルにすると、両者のカーニングが効かなくなります。
2. 「検索」「保存」など画面操作に使う漢字と、「年月日」など日付・時刻に使う漢字をそれぞれ独立させます。
3. 残りは [Google Fonts の分割定義](../vendor/nam-files/slices/japanese_default.txt) に従い、40 文字以上のグループを Unicode 順に二分します。定義外のグループは分けません。

CSS では各文字を一度だけ割り当て、[異体字](../src/webfont/coverage.py)は基底文字と同じファイルに残します。
通常版と軽量版は収録文字・CSS・ファイル構成が共通です。軽量版は縦書き機能と任意合字（`dlig`）を省きます。

## ベンチマーク

### 転送量の見積もり

```sh
nix build .#benchmark -o result-benchmark
```

[サンプル文面](../benchmarks/samples.json)ごとに、初回表示で必要な WOFF2 と Brotli 圧縮後の CSS の合計を算出します。

| 結果 | 比較する版 |
| --- | --- |
| `result-benchmark/benchmark.md` | 比較用と通常版 |
| `result-benchmark/lite/benchmark.md` | 通常版と軽量版 |

比較用は Google Fonts の分割定義と 2 軸のフォントを使います。通常版との差には、分割方法と補間データの両方が影響します。

### ブラウザでの実測

端末にインストールした Chromium で、通常版と軽量版を HTTP/2 で比較する例です。

```sh
nix run .#browser-benchmark -- --browser chromium --protocol h2 \
  --sample 記事本文 --next-sample 入力フォーム
```

記事の初回表示、再訪、入力フォームへの移動を既定で 3 回ずつ計測します。
中央値は `dist/browser/browser.md`、各試行の詳細は `dist/browser/browser.json` に出力します。

- **転送量** は CSS と WOFF2 の応答本体の合計です。HTML とヘッダーは含みません。
- **Ready** はページの読み込み開始から `document.fonts.ready` までの時間です。CSS の取得やレイアウトも含みます。

Chromium と Firefox は既定で HTTP/2 を使います。Safari は HTTP/1.1 が既定です。
Safari で HTTP/2 を使う場合は `--protocol h2` に加え、`127.0.0.1` 用の信頼済み証明書と秘密鍵を `--tls-cert` と `--tls-key` で指定します。

独自の文面は [samples.json](../benchmarks/samples.json) と同じ形式で用意し、`--samples my-samples.json` で指定します。

## リリース

[CI](../.github/workflows/ci.yml) は Linux でビルドと検査を行い、Chromium と Firefox で HTTP/2 と HTTP/1.1 を計測します。
GitHub Actions の `fonts` と `benchmark` から配布ファイルと計測結果を 7 日間取得できます。

**公開はタグの push で始まります。** `nix build .#release` や CI の手動実行では公開されません。

1. `pyproject.toml` の `project.version` を更新し、`nix develop -c uv lock` で `uv.lock` に反映します。
2. 両ファイルを含む PR の検査が通ったら、`main` にマージします。
3. 公開したいコミットがリモートの `main` の先頭にあることを確認し、次のコマンドでタグを作成して push します。

```sh
git fetch --no-tags origin main &&
commit=$(git rev-parse FETCH_HEAD) &&
version=$(git show "$commit:pyproject.toml" | sed -n 's/^version = "\(.*\)"$/\1/p') &&
test -n "$version" &&
git tag -a "v$version" -m "Gen Interface JP Variable v$version" "$commit" &&
git push origin "refs/tags/v$version"
```

CI はタグが `vX.Y.Z` 形式でバージョンと一致し、対象コミットが `main` の履歴にあることを確認します。
検査後、ZIP 3 個と `SHA256SUMS` にビルド証明を付け、[Releases](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases) に公開します。

リリース証明の検証は公開後に行われます。この段階で失敗した場合は、まず公開状態を確認してください。
公開済みのタグと配布ファイルは固定されるため、修正は新しいバージョンで公開します。

## ファイルの検証方法

同じリリースの ZIP 3 個と `SHA256SUMS` を同じディレクトリに置き、次のコマンドを実行します。

```sh
shasum -a 256 -c SHA256SUMS
```

1 ファイルだけ検証する場合は [GitHub CLI](https://cli.github.com/) を使います。
`tag` と `file` をダウンロードした版とファイル名に合わせてください。

```sh
repo=5h0utat0t2uka/gen-interface-jp-variable
tag=v0.15.0
file=gen-interface-jp-variable-webfont.zip

gh release verify "$tag" --repo "$repo"
gh release verify-asset "$tag" "$file" --repo "$repo"
gh attestation verify "$file" --repo "$repo" \
  --signer-workflow "$repo/.github/workflows/ci.yml" \
  --source-ref "refs/tags/$tag"
```

上から順に、リリースの証明、配布ファイルとの一致、指定したタグの CI でビルドされたことを確認します。
