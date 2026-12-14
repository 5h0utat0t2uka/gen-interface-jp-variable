# 開発ガイド

## Nix でビルドする

Flakes を有効にした Nix を使用します。対象は Apple Silicon Mac（`aarch64-darwin`）と Linux（`x86_64-linux`）です。

```sh
nix build .#variable -o result-variable
nix build .#webfont -o result-webfont
nix build .#webfont-lite -o result-webfont-lite
nix build .#release -o result-release
nix flake check --no-update-lock-file -L
```

| 出力 | 内容 |
| --- | --- |
| `result-variable/` | 可変 TTF、著作権表示、ライセンス |
| `result-webfont/` | `variable.css`、`w/*.woff2`、著作権表示、ライセンス |
| `result-webfont-lite/` | 横書き専用の Lite 版。通常版と同じファイル構成 |
| `result-release/` | 配布用 ZIP 3 個と `SHA256SUMS` |

必要な出力だけビルドできます。`nix build` の既定は Web フォントです。
別のプロジェクトに直接コピーする場合は、次のパスをコピー先に合わせて変更します。

```sh
dest=../my-app/public/fonts/gen-interface-jp-variable
mkdir -p "$dest"
cp -R result-webfont/. "$dest/"
```

## ビルドの流れ

1. [flake.nix](../flake.nix) が `flake.lock` の Nix 入力と `uv.lock` の Python パッケージを使い、uv2nix で Python 3.13 の環境を構築します。元フォントと日本語の分割定義は `vendor/` に固定しています。
2. [font.build](../src/font/build.py) が Inter Variable と Noto Sans JP から 100 刻みで 8 個の中間マスターを作ります。これらはビルド中だけ使用します。
3. [variable.build](../src/variable/build.py) が各マスターのグリフ順と文字マップを照合し、マーク位置の並びを揃えてから fontTools varLib で 1 個の可変 TTF を生成します。
4. [webfont.strategy](../src/webfont/strategy.py) が文字をグループに分け、[webfont.variable](../src/webfont/variable.py) が可変 WOFF2 と `variable.css` を生成します。
5. [package_release.py](../scripts/package_release.py) が配布ファイルを選別し、ZIP 内の順序・時刻・パーミッションを固定して、3 個の ZIP と SHA-256 の一覧を生成します。

## Web フォントの分割

比較元の `webfont-reference` は [Google Fonts の日本語分割定義](../vendor/nam-files/slices/japanese_default.txt) を使い、定義外の文字も追加のグループに収録します。現在の入力では計 128 ファイルです。

既定の `webfont` では、最初に以下の文字を独立させます。

- 印字可能な ASCII（半角スペースを含む）、改行しないスペース、円記号、欧文の引用符やダッシュ
- ひらがな・カタカナ（U+3040〜U+30FF）と[主要な和文の約物・記号](../src/webfont/strategy.py)をまとめた 1 グループ
- 検索や編集などの操作に使う漢字と、日付や時刻の漢字の 2 グループ

「す。」や「アノ」のようにカーニングが効く文字同士が別のファイルに分かれると、字間の調整が失われます。
かなと約物をまとめると、合成用の濁点や合字、縦書き用の字形も保持できます。かなを少しだけ使うページでも、このグループ全体が読み込まれます。

残りの文字は元のグループを維持し、40 文字以上のグループを Unicode 順で二等分します。分割後に 20 文字を下回る小さなファイルが増えないようにしています。
Google の定義外のグループは分割せず、空のグループは出力しません。現在の入力では 247 ファイルです。
分割数とファイル名は入力や分割定義で変わるため、利用する側では `variable.css` を参照してください。

各コードポイントを CSS 上で一度だけ割り当て、全範囲が TTF の Unicode 文字マップと一致することを検証します。JIS 水準による文字の除外はありません。
fontTools が右から左に書く言語のために保持する鏡像文字は、WOFF2 内で重複する場合があります。

## Web フォントの補間データ

[補間データの変換](../src/webfont/variations.py) は、通常版・Lite 版ともに文字を分割した後、WOFF2 に圧縮する直前に行います。
英数字・円記号などを収録する `latin` グループは、ブラウザで文字列の幅が変わることを避けるため変換しません。
デスクトップ用 TTF と比較用の `webfont-reference` も従来の補間データを使います。

1. `gvar` の各点について、既定の 400 から 100・800 への変化をそれぞれ直線で表します。
2. 中間ウェイトでは直線からの差を記録します。前の位置で生じた丸め誤差を次の補正に反映し、各点の X・Y 座標の誤差をそれぞれ 0.5 フォント単位以内に抑えます。1 em は 2,048 単位です。
3. 送り幅などに関わる 4 個の仮想点は、元の変化量と適用範囲を維持します。

変換対象は、8 マスターに対応する 7 組の差分を持ち、補間の適用範囲が想定どおりの単純グリフです。
複合グリフ自体や、差分が省略されているグリフは対象外です。
丸めにより画素単位の描画結果には差が生じることがあります。かな・約物は両版で同じグループにまとめます。

## Web フォントの Lite 版

通常版は任意合字（`dlig`）と縦書き用の字形（`vert`・`vrt2`）を保持します。
Lite 版は全サブセットで、[分割処理](../src/webfont/build.py) が置換先のグリフを集める前に、任意合字と縦書き専用の機能を除外します。
縦書き用のメトリクス（`vhea`・`vmtx`・`VVAR`・`VORG`）も省きます。縦書きの表示には通常版を使用してください。

`python -m variable.build` の `web` と `check` では、Lite 版には `--lite` を指定します。`--reference` とは併用できません。
両版の `variable.css` と WOFF2 の相対パスが一致することを ZIP 作成時に検査します。

## ベンチマーク

```sh
nix build .#benchmark -o result-benchmark
cat result-benchmark/benchmark.md
cat result-benchmark/lite/benchmark.md
```

同じ TTF と依存関係を使って比較用と配布用の Web フォントをビルドし、[サンプル文面](../benchmarks/samples.json) ごとに比較します。
[ベンチマーク](../benchmarks/benchmark.py) は生成された CSS と WOFF2 を読み、次の値を算出します。出力先ごとに次の 2 組を比較します。

- ルートでは `webfont-reference` と通常版を比較します。分割方法と補間データの両方の違いが含まれます。
- `lite/` では通常版と Lite 版を比較します。どちらも同じ文字分割と補間データの最適化を使います。

どちらの比較も次の条件で計算します。

- **全体**　収録コードポイント数、WOFF2 の数・合計容量・最大容量、CSS の圧縮前後の容量。
- **文面ごと**　キャッシュが空のときに文字範囲が一致する WOFF2 を各 1 回計上し、CSS の Brotli 圧縮サイズ（品質 5）を 1 回加算します。WOFF2 件数に CSS は含みません。
- **削減率**　従来と比べた転送量の減少割合です。負の値は増加を示します。分割によって転送量が減っても、リクエスト数が増える場合があります。

一覧は `benchmark.md`、バイト数・対象ファイル名・未収録のコードポイントなどの詳細は `benchmark.json` に出力します。
両方式で文字範囲が異なる場合は比較を中止します。未収録の文字はフォールバック先の通信量を含めず、別途表示します。
実際の通信量はブラウザの文字選択、キャッシュ、配信時の CSS の結合・圧縮で変わります。HTTP ヘッダー、遅延、描画時間は測定していません。

### 独自の文面を使う

UTF-8 の JSON オブジェクトで、サンプル名と表示テキストを指定します。例として `my-samples.json` に次の内容を保存します。

```json
{
  "案内": "本日は通常どおり開館しています。",
  "English": "Opening hours: 9:00 AM – 5:00 PM"
}
```

```sh
nix build .#webfont-reference -o result-reference
nix build .#webfont -o result-webfont
nix develop -c python benchmarks/benchmark.py \
  --reference result-reference --webfont result-webfont \
  --samples my-samples.json --output dist/benchmark
```

`--reference` には展開した旧版の Web フォントも指定できます。このツールは本プロジェクトの ZIP に含まれる形式の `variable.css` と `w/` を読みます。

## 検証

`nix flake check --no-update-lock-file -L` で現在のプラットフォームに対して以下を実行します。

| 検査 | 内容 |
| --- | --- |
| `lock` | オフラインで `uv lock --check` を実行 |
| `tests` | pytest で生成処理と文字の分割を検査 |
| `fonts` | 可変 TTF の欧文・かな・漢字の変化量、各 WOFF2 の軸・文字マップ・送り幅、かなと約物の字間、CSS の一致を確認 |
| `fonts-lite` | Lite 版の軸・文字マップ・横送り・字間と、除外対象の機能やテーブルが残っていないことを確認 |
| `release` | WOFF2 の連番と参照先、アーカイブの構成と CRC を確認 |

[組版の検査](../src/webfont/metrics.py) では、配布用 WOFF2 と分割前の可変 TTF を 100〜800 の 8 ウェイトと中間の 450 で比較します。
全収録文字の横方向の送り幅（通常版は縦方向も）に加えて、かな・約物グループ内の全 2 文字の組み合わせを HarfBuzz で横組みし、各グリフの送り幅と位置を照合します。
`kern` を有効にし、標準設定、`ss09` 併用、`halt` 併用の 3 通りを検査します。「キロメートル」と「アパート」では、`dlig` を要求した場合に通常版では合字が使われ、Lite 版では合字を無効にした TTF と同じ組版になることを照合します。比較用の `webfont-reference` はこの検査の対象外です。

テストだけを実行する場合は `nix develop -c python -m pytest -q` を使います。
`nix flake check --all-systems --no-build` では両 OS の定義を評価できます。各 OS の実ビルドは CI で実行します。

## 依存関係の管理

[Dependabot](../.github/dependabot.yml) の対象は GitHub Actions、Nix、uv です。
毎週日曜 04:00（日本時間）に更新を確認し、通常のバージョン更新に 7 日間のクールダウンを設定しています。
GitHub Actions と Nix はそれぞれ 1 グループ、uv はマイナー・パッチ更新をまとめます。
手動で更新するときは Nix 入力には `nix flake update`、Python パッケージには開発シェル内で `uv lock --upgrade` を使用し、差分と CI の結果を確認します。
元フォントや分割定義の更新は手動で行い、ライセンスも確認してください。

## Fork の初期設定

- GitHub の Actions タブでワークフローが無効なら有効にします。
- Settings → Advanced Security で Dependabot version updates を有効にします。
- [CI](../.github/workflows/ci.yml) は通常の検査に `contents: read`、タグ公開ジョブだけに `contents: write` を付与します。リリースには GitHub が発行する `GITHUB_TOKEN` を使います。

## CI とリリース

[CI](../.github/workflows/ci.yml) は `main` への push、`main` 宛てのプルリクエスト、手動実行、リリースタグの push で動作します。
Linux と macOS でテストとビルドを行い、Linux で作成した配布ファイルを `fonts` アーティファクトとして 7 日間保存します。
Linux ではベンチマークも実行します。結果はジョブのサマリーに表示され、Markdown と JSON を `benchmark` アーティファクトから 7 日間取得できます。
手動実行では成果物の確認まで行えます。

新しいバージョンを公開する手順は次のとおりです。

1. `nix develop` で開発シェルを起動し、`pyproject.toml` の `project.version` を更新します。
2. `uv lock` で `uv.lock` を更新し、両ファイルの変更を `main` に反映します。
3. 公開対象のコミットに `vX.Y.Z` 形式のタグを付け、リモートに push します。

以下のコマンドは、最新の `main` からバージョンを読み取って公開用のタグを作成します。

```sh
git switch main &&
git pull --ff-only &&
version=$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml) &&
test -n "$version" &&
git tag -a "v$version" -m "Gen Interface JP Variable v$version" &&
  git push origin "refs/tags/v$version"
```

CI はタグと `project.version` が一致し、対象コミットが `main` の履歴に含まれていることを確認します。
両 OS の検査に合格すると、GitHub Releases に以下の 4 ファイルを公開します。

- `gen-interface-jp-variable-ttf.zip`
- `gen-interface-jp-variable-webfont.zip`
- `gen-interface-jp-variable-webfont-lite.zip`
- `SHA256SUMS`
