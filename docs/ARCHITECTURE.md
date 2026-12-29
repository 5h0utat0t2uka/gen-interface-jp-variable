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
2. [font.build](../src/font/build.py) が Inter Variable と Noto Sans JP から本文と Display の各 8 ウェイトの中間マスターを作ります。和文の輪郭を一度だけ丸める組と、Web の英数字・比較用に従来の処理を使う組があります。
3. [variable.build](../src/variable/build.py) が各マスターのグリフ順と文字マップを照合し、マーク位置の並びを揃えてから fontTools varLib で中間 TTF を生成します。`wght` は 100〜800、`opsz` は本文の 14 が既定値です。配布用の和文には [Micro の字間調整](../src/variable/micro.py) を加え、光学サイズを 8〜32 に広げます。配布用には約物幅（`PNWD`）を追加します。比較用の `unmapped` は従来の 2 軸で `opsz` 14〜32 を維持します。
4. [variable.desktop](../src/variable/desktop.py) が Regular 基準の中間 TTF から、文字を分割せずに配布用 TTF を作ります。
5. [webfont.strategy](../src/webfont/strategy.py) が文字をグループに分け、[webfont.variable](../src/webfont/variable.py) が可変 WOFF2 と `variable.css` を生成します。
6. [package_release.py](../scripts/package_release.py) が配布ファイルを選別し、ZIP 内の順序・時刻・パーミッションを固定して、3 個の ZIP と SHA-256 の一覧を生成します。

## Micro・本文・Display の統合

本文と Display の 2 種類のマスターを使います。Inter Variable の光学サイズをそれぞれ 14、32 に設定します。和文は同じウェイトの Noto Sans JP を共有し、縮小率 92.5%、ベースライン補正、小書きかなの余白、約物の処理を両端で維持します。

| 追加トラッキング（1,000 UPM 基準） | 本文（14） | Display（32） |
| --- | ---: | ---: |
| 漢字など | +30 | 0 |
| かな・主要約物 | +45 | 0 |
| 和文の縦送り | +9 | 0 |

`opsz` 8〜14 では和文の横送りだけを変えます。8 では本文の横送りに、漢字などは 27 単位、かな・主要約物は 40 単位を加えます（出力は 2,048 UPM）。14 まで線形に減らし、14 で追加分がゼロになります。全角スペース、異体字、合成かな、`ss09` の代替字形も、本文と Display の送り幅の差から同じ基準で分類します。結合記号や字間調整の対象外の文字には加算しません。

`HVAR` と `gvar` の横方向のファントムポイントに同じ差分を持たせ、追加の余白を文字の左右に振り分けます。輪郭の形、縦送り、Inter の光学サイズは本文のままです。英数字の WOFF2 では Inter の移植後に、`fwid` などで選ばれる和文の代替字形にも同じ処理を適用します。

`opsz` 14〜32 では本文と Display の字形とメトリクスを補間します。配布用 TTF の既定インスタンスは本文用の Regular です。Web で各サイズを比較するときはブラウザの自動調整を無効にして `opsz` を明示してください。

## 約物幅（PNWD）

[約物幅の処理](../src/variable/punctuation.py) は、Micro を追加した中間フォントと、Inter を移植した後の英数字グループに適用します。軸の範囲は 50〜100、既定値は 83 です。既存の名前付きインスタンスは 83 に設定します。通常版と Lite 版の全ファイルで同じ軸を公開します。

- 横書きでは `PALT_FEATURE_CHARS` から「〒＃＄＆＊￥」を除いた 42 文字を調整します。50 で 1,024 単位、100 で 2,048 単位、83 で元の幅です。83 はすべての文字が 0.83em になる指定ではありません。両端で Micro と Display の字間調整を打ち消すため、`opsz` と `PNWD` の組み合わせにも差分を持たせます。
- `HVAR` と `gvar` の横方向のファントムポイントを更新します。括弧の開閉に応じた余白は `ss09` のメトリクスに従い、「？」の半角時の位置は Regular の輪郭を基準にします。`halt` は軸による変化を相殺して `ss09` と同じ詰めを維持します。
- 縦書きは静的マスターの `vhal` を基準に、100 で元の縦送り、50 で元の縦送りから 947 単位を引いた値とします。既定の 83 では調整量の 34% を `vmtx` に反映し、残りを GPOS の `vert` と `vhal` で調整します。元の位置と送りを持つ `ss09` の代替字形にはこの変化を重ねません。専用の縦字形を持たない 8 文字は横組み用の約物幅の差分を除いた複製に置換し、軸を動かしても列の左右にずれないようにします。
- 英数字の WOFF2 では、分割前の文字マップを参照して `fwid` で選ばれる全角約物にも同じ軸を適用します。Lite 版は横組みのみです。

## デスクトップ用 TTF

デスクトップ版と Web 版の和文には同じマスターを使います。Noto Sans JP の輪郭に縮小・位置調整を適用した後、座標を最後に一度だけ整数に丸めます。Display の和文は本文の輪郭を字間の違いに応じて整数単位で平行移動します。

配布用 TTF は Regular（400）基準です。和文の輪郭には [Web 版と共通の処理](../src/variable/variations.py) を使い、400 から 100・800 への 2 本の差分にまとめます。誤差が 3 単位を超える場合は中間の補正も残します。光学サイズに依存する差分と縦横の送り幅は維持します。

Inter 由来のグリフは合成時に改名された字形や代替字形も含めて照合し、輪郭差分の簡略化から除外します。ただし、1 つの TTF では欧文と和文が Noto Sans JP に基づくウェイト軸の変換（`avar`）を共有します。従来の TTF と比べて、一部のウェイトでは欧文の輪郭や送り幅にも丸めの差が生じます。

## Web フォントの分割

比較元の `webfont-reference` は [Google Fonts の日本語分割定義](../vendor/nam-files/slices/japanese_default.txt) を使い、定義外の文字も追加のグループに収録します。現在の入力では計 128 ファイルです。

既定の `webfont` では、最初に以下の文字を独立させます。

- 印字可能な ASCII（半角スペースを含む）、改行しないスペース、円記号、欧文の引用符やダッシュ、Inter が英数字と組み合わせて位置を調整する結合記号 20 文字
- ひらがな・カタカナ（U+3040〜U+30FF）と[主要な和文の約物・記号](../src/webfont/strategy.py)をまとめた 1 グループ
- 検索や編集などの操作に使う漢字と、日付や時刻の漢字の 2 グループ

「す。」や「アノ」のようにカーニングが効く文字同士が別のファイルに分かれると、字間の調整が失われます。
かなと約物をまとめると、合成用の濁点や合字、縦書き用の字形も保持できます。かなを少しだけ使うページでも、このグループ全体が読み込まれます。

残りの文字は元のグループを維持し、40 文字以上のグループを Unicode 順で二等分します。分割後に 20 文字を下回る小さなファイルが増えないようにしています。
Google の定義外のグループは分割せず、空のグループは出力しません。現在の入力では 247 ファイルです。
分割数とファイル名は入力や分割定義で変わるため、利用する側では `variable.css` を参照してください。

各コードポイントを CSS 上で一度だけ割り当て、全範囲が TTF の Unicode 文字マップと一致することを検証します。JIS 水準による文字の除外はありません。
fontTools が右から左に書く言語のために保持する鏡像文字は、WOFF2 内で重複する場合があります。

### 異体字と描画用の参照文字

通常版と Lite 版は、[OpenType の `cmap` 形式 14](https://learn.microsoft.com/en-us/typography/opentype/spec/cmap#format-14-unicode-variation-sequences) にある異体字の指定を、基底文字と同じ WOFF2 に残します。現在の TTF には 13,416 通りの対応があり、うち 333 通りが通常とは異なるグリフを指定します。セレクタ単体の割り当てと、文字に続けて指定する異体字の対応は別に扱います。

[サブセット生成処理](../src/webfont/coverage.py) では CoreText での描画を考慮し、各ファイルに `X` と `o` の輪郭・補間データと `post` 形式 2 のグリフ名を保持します。濁点・半濁点や声調記号（U+3099〜309A、U+302A〜302D）を含むグループには、`GDEF` のマーク分類が残るよう U+0301 も保持します。これらの参照文字を CSS の範囲に追加することはありません。参照文字だけに必要な代替字形は除きますが、本文の組版でも使うグリフや複合グリフの部品は残します。

配信時のリクエスト数を維持する一方、各ファイルに参照用の字形を収録する分、総容量は増えます。実際の転送量はページごとにベンチマークで確認できます。

## Web フォントの補間データ

通常版と Lite 版で同じ最適化を行います。比較用の `webfont-reference` では全グループにウェイト軸を変換する前の中間 TTF（`unmapped`）を使い、以下の補間データの変換は行いません。

### 英数字・半角スペース・記号

英数字はピリオドと半角スペース、数字と英字（`0V` や `1y`）の間でもカーニングが効くように、同じ WOFF2 に収録します。たとえば `x` と下点（U+0323）を同じファイルに入れると、Inter の位置指定で下点を配置できます。日本語の文中に半角スペースだけが含まれる場合も、このファイルが読み込まれることがあります。

通常版・Lite 版の `latin` グループには [Inter 4.1 の元データ](../src/webfont/inter.py) を使います。`unmapped` のサブセットと Inter のグリフ名を照合し、合成時に改名されたグリフや複合グリフの部品を対応付けます。輪郭と補間差分（`glyf`・`gvar`）、横送り（`hmtx`・`HVAR`）、位置調整（`GPOS`）を移植します。ofl-font-baker 0.4.12 が保持するグリフ分類とマークのフィルタリング集合（`GDEF`）は Inter と一致することを検査します。位置調整は対象グリフと処理の種類で対応付け、軸順とグリフ順に合わせて参照先を変換します。英数字以外の WOFF2、比較用 Web フォント、デスクトップ用 TTF にはこの処理を適用しません。

CSS は従来どおり `font-weight: 100 800` で、`opsz` は 8〜32 です。太さ 100 と 800 は Inter の 125 と 775 に合わせ、それぞれ 200 と 700 まで直線的に変化させます。200〜700 は Inter と同じウェイトを指定します。

[OpenType の avar v1](https://learn.microsoft.com/en-us/typography/opentype/spec/avar) は正規化座標の両端を固定するため、英数字の WOFF2 内部だけ `fvar` の範囲を 99.375〜801 に広げ、100 と 800 を範囲の内側に置きます。既定値は 400 です。

[ウェイトの調整](../src/webfont/calibrate.py) では、100〜800 の各整数ウェイトについて、前後の F2DOT14 座標から近接する 2 点を探します。Inter の連続的な設計座標との誤差を整数位置と両端で評価し、整数位置に 4 倍の重みを付けます。候補を実際にシリアライズして HarfBuzz で読み、Inter の正規化座標と一致するものだけを採用します。最後にマップの単調性を確認します。これにより小数ウェイトの補間時にも元の曲線を近似できます。

全角・半角の代替字形など、合成フォント側に残る差分は本文・Display 各 8 点で新しいウェイト軸に合わせます。異体字選択（`aalt`）、全角（`fwid`）、半角（`hwid`）を除いても到達できるグリフと Inter 由来のグリフは、[差分の再符号化](../src/variable/variations.py) から除外します。その他の対応する単純グリフは中間の補正を残して再符号化します。縦送りと和文用の位置調整も維持します。

Inter が閉じ引用符（U+2019・U+201D）と同じ字形に割り当てる U+02BC・U+02EE を、英数字 WOFF2 内の文字マップにも残します。U+02EE を除くと Linux 版 Chromium で U+201D の描画位置が変わる場合があります。CSS の `unicode-range` は変更せず、これらの修飾文字は従来のグループから読み込みます。

### かな・漢字などのグループ

[分割処理](../src/webfont/variable.py) は、漢字・ひらがな・カタカナ（Unicode の Script が `Hani`・`Hira`・`Kana`）を含むグループに Thin（100）基準の中間 TTF を使います。記号のみのグループなどには Regular（400）基準の中間 TTF を使います。どちらも Noto Sans JP の `fvar` と `avar` から 8 ウェイトの設計座標を求めます。CSS で指定するウェイトは共通で、`normal` は 400 です。

#### 輪郭差分と送り幅

[補間データの変換](../src/variable/variations.py) では、Thin 基準なら 100 から 800 までの差分を 1 本、Regular 基準なら 400 から 100・800 への差分を 2 本使います。漢字の差分も 1 単位の精度を保ち、4 単位刻みの丸めは行いません。

- 本文側に 7 組のウェイト差分がある単純グリフのうち、全点の差分と補間の適用範囲を確認できるものを対象にします。光学サイズに依存する差分は残します。
- 直線補間と元の輪郭との差が全マスターの全点で X・Y とも 3 単位以内なら、中間の輪郭差分を省きます。超える場合は補正を残し、各座標の誤差を 0.5 単位以内に抑えます。基準は各ウェイト軸に対応する中間 TTF で、1 em は 2,048 単位です。
- [IUP](https://fonttools.readthedocs.io/en/latest/varLib/iup.html) で差分を省く場合は、送り幅などに関わる仮想点も含め、全点を完全に復元できることを確認します。合字や縦書きの字形にも同じルールを適用します。

Thin 基準の[横送り](../src/webfont/advances.py)は、本文・Display の各 8 ウェイトの幅を `HVAR` に記録し、`gvar` の仮想点にも反映します。かな・約物に含まれる「…」「‧」には、Regular 基準のデータから変換した Inter の差分を使います。ブラウザでのピクセル単位の丸めにより、一部の漢字の表示幅が 1 px 変わる場合があります。

検証時は光学サイズ 8・11・14・23・32 で、Web 用中間 TTF と WOFF2 の輪郭を HarfBuzz で照合します。Thin 基準では 100・800 で完全一致、400 で各座標の差が 3 単位以内であることを求めます。Regular 基準では 400 で完全一致を求めます。また、以前の分割変更で差が出た漢字 11 字を含む文面をまとめ直し、基準輪郭・補間差分・横方向のメトリクスが変わらないことを検査します。

#### 生成手順

Nix は中間 TTF を自動生成します。Python で直接実行する場合、`--precise` は `dist/ttf` の中間マスターを置き換えるため、先に英数字と比較用の `dist/unmapped` を作ります。

```sh
export PYTHONPATH="$PWD/src"
python -m font.build all
python -m variable.build font --output dist/unmapped
python -m font.build all --precise
python -m variable.build font --mapped --output dist/mapped
python -m variable.desktop --mapped-input dist/mapped --output dist/variable
python -m variable.build web --mapped-input dist/mapped --output dist/webfont
python -m variable.build check --mapped-input dist/mapped --output dist/webfont
```

`web` は `dist/unmapped` を英数字の生成に使い、`check` は `dist/variable` の配布用 TTF と送り幅を照合します。`--reference` の場合はどちらも `dist/unmapped` を使い、`--mapped-input` を省略します。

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

同じ元フォントと依存関係を使って比較用と配布用の Web フォントをビルドし、[サンプル文面](../benchmarks/samples.json) ごとに比較します。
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

### ブラウザでの実測

[計測ツール](../benchmarks/browser.py) は `127.0.0.1` の一時サーバーから通常版と Lite 版を配信し、[計測ページ](../benchmarks/measure.js) で実際の読み込みと描画を記録します。Nix がフォント、Python、Node.js、OpenSSL、NSS ツールを用意します。ブラウザは端末にインストールされているものを起動します。

Chromium 系と Firefox の既定は **HTTP/2** です。`--protocol http/1.1` を選んでも同じサーバーと HTTPS を使います。
実行ごとに有効期間 1 日のローカル証明書を作り、Chromium 系はその公開鍵だけを一時プロファイルで許可し、Firefox は一時プロファイルの NSS データベースに専用の発行元を登録します。OS や既存のプロファイルの信頼設定は変更しません。実行終了時に一時ファイルを削除します。

Safari と手動計測の既定は平文の HTTP/1.1 です。HTTP/2 を使うときは、端末がすでに信頼している `127.0.0.1` 用の PEM 証明書チェーンと対応する秘密鍵を指定してください。ファイルをリポジトリや Nix ストアに入れる必要はありません。

```sh
# macOS の Safari で記事を開き、再訪後にフォームへ移動する
nix run .#browser-benchmark -- --browser safari --sample 記事本文 --next-sample 入力フォーム

# 端末で信頼済みの証明書を使う場合
nix run .#browser-benchmark -- --browser safari --protocol h2 \
  --tls-cert "$HOME/.config/font-benchmark/loopback.pem" \
  --tls-key "$HOME/.config/font-benchmark/loopback-key.pem" --sample 記事本文

# 共有帯域を 1.6 Mbit/s に制限し、各応答に 50 ms の遅延を追加して比較する
for protocol in h2 http/1.1; do
  nix run .#browser-benchmark -- --browser chromium --protocol "$protocol" \
    --sample 記事本文 --next-sample 入力フォーム --runs 5 \
    --kbps 1600 --latency-ms 50 --output "dist/slow/${protocol%%/*}"
done

# 比較用の Web フォントも含めて計測する
nix build .#webfont-reference -o result-reference
nix run .#browser-benchmark -- --browser firefox --reference result-reference
```

- `chromium` と `firefox` は一時プロファイルでヘッドレス実行します。`--executable` でブラウザの実行ファイルを指定できます。`safari` は macOS の Safari を開き、`manual` は同じ端末のブラウザで開く URL を表示します。測定中はタブを前面に保ち、操作を控えてください。1 ページの制限時間は `--timeout` で変更できます（既定 90 秒）。
- `--sample` は複数指定でき、省略時は全サンプルを使います。`--samples` で下記の JSON を指定できます。表示は 18 px、ウェイト 400、`opsz` 14、本文幅は最大 720 px です。
- 各版・文面・試行で CSS と WOFF2 の URL を変えます。初回（`cold`）のあと、同じ URL で再訪（`repeat`）し、異なる `--next-sample` があればキャッシュを共有したまま次の文面（`next`）を読み込みます。試行ごとにブラウザのプロセスや OS のキャッシュは初期化しません。

`dist/browser/browser.md` は各条件の中央値、`browser.json` は各試行と中央値を収録します。既定は 3 回です。同じブラウザ、表示領域、回線設定で比べてください。
[配信サーバー](../benchmarks/server.mjs) は、開始前に CSS と WOFF2 をメモリに読み込み、試行ごとに URL を分離します。HTTPS では TLS の ALPN と HTTP のバージョンを照合し、HTTP/2 からのフォールバックは許可しません。
ブラウザが報告した [`nextHopProtocol`](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming/nextHopProtocol) は HTML の `navigation_protocol`、各 CSS・WOFF2 の `resources[].next_hop_protocol` に記録します。指定と一致しない場合は計測を中止します。キャッシュなどでブラウザが値を返さなかった場合は `null` とし、サーバーが確認した `protocol` と区別します。

| 指標 | 読み方 |
| --- | --- |
| 接続数 | その訪問で CSS・WOFF2 を送った接続の数（`asset_connections`）。キャッシュだけで表示できた場合は 0 です。 |
| WOFF2 件数・転送量 | サーバーで数えた取得件数と CSS・WOFF2 の応答本体の合計。CSS はブラウザが対応していれば Brotli 品質 5。HTML とヘッダーは含みません。追加遅延は CSS・WOFF2 の各応答に適用し、全ストリームと接続で帯域を共有します。輻輳やパケット損失は再現しません。 |
| Ready | ナビゲーション開始から [`document.fonts.ready`](https://developer.mozilla.org/en-US/docs/Web/API/FontFaceSet/ready) の解決まで。CSS の取得やレイアウトも含みます。 |
| FCP・LCP・CLS | 最初のコンテンツ描画、最大要素の描画、レイアウトのずれ。Ready 後に描画を 2 フレームと 350 ms 待って観測を終了します。初期表示の参考値で、実サイトでの利用中の変動までは含みません。未取得は JSON で `null`、表では「—」です。 |
| 注意 | 未収録文字や推定との差があった試行数。JSON の `unsupported`、`missing_cold`、`unexpected` で確認できます。フォントの読み込み失敗やタイムアウトは計測エラーになります。 |
| その他の JSON 項目 | ブラウザ情報、表示領域、行幅、高さ、[リソースごとの時間と転送量](https://developer.mozilla.org/en-US/docs/Web/API/PerformanceResourceTiming/transferSize) を保存します。`browser_pss_kib` は Linux で取得できた場合のブラウザと子プロセス全体の PSS（KiB）です。フォント以外の使用量も含みます。 |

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
| `fonts` | 本文・Display の各マスターと可変 TTF の比較、各 WOFF2 の軸・文字マップ・送り幅、かなと約物の字間、CSS の一致を確認 |
| `fonts-lite` | Lite 版の軸・文字マップ・横送り・字間と、除外対象の機能やテーブルが残っていないことを確認 |
| `release` | WOFF2 の連番と参照先、アーカイブの構成と CRC を確認 |

[マスターとの照合](../scripts/check_masters.py) では、配布用 TTF と各中間 TTF を本文・Display の各 8 ウェイトに設定します。静的マスターに対し、約物幅の既定値による調整を加味した全収録文字の縦送りが一致し、横送りとサンプル文のグリフ配置の差が丸めを考慮して 1 フォント単位以内であることを確認します。ウェイト 400 ではこれらも完全一致を求めます。

[約物幅の検査](../scripts/check_pnwd.py) では、デスクトップ用 TTF と実際に CSS が選ぶ通常版・Lite 版の WOFF2 を使い、ウェイト 100・400・800、光学サイズ 8・14・32、約物幅 50・66.5・83・91.5・100 で送りと位置を検証します。`ss09`、`halt`、`vhal`、`fwid` との組み合わせや、U+2027 の縦位置も対象です。

[組版の検査](../src/webfont/metrics.py) では、通常版・Lite 版の英数字 WOFF2 を復元し、100〜800 の全 701 整数ウェイトと光学サイズ 8・11・14・23・32 の全 3,505 組で Inter と照合します。Inter の下限 14 を考慮した正規化座標、CSS 対象の 123 文字の輪郭と横送り、結合記号を重ねたときの位置、カーニングを有効・無効にしたサンプル文字列の配置が一致することを確認します。通常版の縦送りは配布用 TTF と照合します。小数ウェイトについても 1/16 刻みで確認し、正規化座標の差が 1/16,384 以内であることを求めます。

各 WOFF2 の異体字対応表とグリフ名を TTF と照合し、HarfBuzz による字形選択も確認します。通常と異なるグリフについては送り幅と Regular の輪郭も検査します。通常版では合成用の濁点・半濁点と声調記号の縦組み位置も比較します。これらはフォントデータと組版の検査です。CoreText の描画確認には macOS 上のブラウザが必要です。

さらに 8 ウェイトと中間の 175・450・675、光学サイズ 8・11・14・23・32 の全 55 組で英数字グループの結合記号を除く 103 文字の全ペアを検査します。`kern` の有効・無効と `tnum` 併用時は Inter と完全一致を求めます。`fwid`・`hwid` 併用時は配布用 TTF と比較し、軸の変換による横送りの丸め差のみ 1 フォント単位まで許容します。

その他のグループは同じ 55 組で Web 用中間 TTF と比較します。配布用 TTF との横送りの差が 1 単位以内であることと、通常版では縦送りが一致することも確認します。
全収録文字の横方向の送り幅（通常版は縦方向も）に加えて、かな・約物グループ内の全 2 文字の組み合わせを HarfBuzz で横組みし、各グリフの送り幅と位置を照合します。
`kern` を有効にし、標準設定、`ss09` 併用、`halt` 併用の 3 通りを検査します。「キロメートル」と「アパート」では、`dlig` を要求した場合に通常版では合字が使われ、Lite 版では合字を無効にした TTF と同じ組版になることを照合します。比較用の `webfont-reference` はこの検査の対象外です。

テストだけを実行する場合は `nix develop -c python -m pytest -q` を使います。
`nix flake check --all-systems --no-build` では両 OS の定義を評価できます。各 OS の実ビルドには、その OS 上で `nix flake check --no-update-lock-file -L` を実行します。

## 依存関係の管理

[Dependabot](../.github/dependabot.yml) の対象は GitHub Actions、Nix、uv です。
毎週日曜 04:00（日本時間）に更新を確認し、通常のバージョン更新に 7 日間のクールダウンを設定しています。
GitHub Actions と Nix はそれぞれ 1 グループ、uv はマイナー・パッチ更新をまとめます。
手動で更新するときは Nix 入力には `nix flake update`、Python パッケージには開発シェル内で `uv lock --upgrade` を使用し、差分と CI の結果を確認します。
元フォントや分割定義の更新は手動で行い、ライセンスも確認してください。

## Fork の初期設定

- GitHub の Actions タブでワークフローが無効なら有効にします。
- Settings → Advanced Security で Dependabot version updates を有効にします。
- 初回の公開前に **Settings → General → Releases → Enable release immutability** を有効にします。[GitHub の設定手順](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)に従ってください。対象は有効化後に公開するリリースです。
- [CI](../.github/workflows/ci.yml) の通常の検査は `contents: read` で実行します。タグ公開ジョブだけに、公開用の `contents: write` とビルド証明用の `id-token: write`、`attestations: write` を付与します。管理者トークンを CI に登録する必要はありません。

## CI とリリース

[CI](../.github/workflows/ci.yml) は `main` への push、`main` 宛てのプルリクエスト、手動実行、リリースタグの push で動作します。
現在は Linux（`ubuntu-24.04`）でテストとビルドを行い、配布ファイルを `fonts` アーティファクトとして 7 日間保存します。
macOS のジョブはランナーの割り当てが安定するまで一時停止しています。再開するには `ci.yml` の `matrix.os` にある `- macos-26` のコメントを外します。
Linux では静的な比較に加え、Chromium 系と Firefox で HTTP/2 と HTTP/1.1 の両方を使い、英語・記事本文から入力フォームまでの計測を各 1 回実行します。読み込み失敗は検出し、時間のしきい値は設けません。結果はジョブのサマリーに表示され、Markdown と JSON を `benchmark` アーティファクトから 7 日間取得できます。HTTP/2 の結果は `browser/<ブラウザ名>/`、HTTP/1.1 は `browser/http1/<ブラウザ名>/` にあります。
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
`matrix.os` で有効なすべての OS の検査に合格すると、GitHub Releases に以下の 4 ファイルを公開します。

- `gen-interface-jp-variable-ttf.zip`
- `gen-interface-jp-variable-webfont.zip`
- `gen-interface-jp-variable-webfont-lite.zip`
- `SHA256SUMS`

### 公開時の証明と検証

1. 公開ジョブは Linux で検査した ZIP 3 個の SHA-256 を再計算し、ファイル名も含めて `SHA256SUMS` と一致することを確認します。
2. [actions/attest](https://github.com/actions/attest) が ZIP 3 個と `SHA256SUMS` を対象にビルドの来歴を証明します（Artifact Attestation）。証明の発行に失敗すると公開処理は始まりません。
3. タグが検査したコミットを指していることを再確認します。[gh release create](https://cli.github.com/manual/gh_release_create) は 4 ファイルを下書きにアップロードしてから公開します。
4. リポジトリで不変性が有効な場合、GitHub は公開時にタグと配布ファイルを固定し、タグ・コミット・配布ファイルを結び付ける証明（Release Attestation）を自動発行します。証明は GitHub に保存され、配布ファイルの構成は変わりません。

CI は公開後に `gh release verify` でリリースの証明を確認します。この段階で失敗した場合、リリースはすでに公開されています。設定と公開状態を確認し、[検証コマンド](#ファイルの検証方法)を再実行してください。公開済みのファイルに修正が必要な場合は、新しいバージョンとタグで公開します。

### ファイルの検証方法

同じリリースのフォント用 ZIP すべてと `SHA256SUMS` を同じディレクトリに保存し、次のコマンドを実行します。

```sh
shasum -a 256 -c SHA256SUMS
```

[GitHub CLI](https://cli.github.com/) でファイルを 1 個ずつ検証することもできます。`tag` をダウンロード元のタグに、`file` を確認する ZIP または `SHA256SUMS` に置き換えます。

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

最初の 2 コマンドは GitHub が発行したリリースの証明と配布ファイルの一致を確認します。最後のコマンドは、そのファイルを指定したタグの CI がビルドしたことを確認します。
