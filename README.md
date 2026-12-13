# Gen Interface JP Variable

[Gen Interface JP](https://github.com/yamatoiizuka/gen-interface-jp) をベースにした非公式の可変フォントです。
欧文に Inter、和文に Noto Sans JP を使用します。標準スタイルのウェイト軸（`wght`）は 100〜800、既定値は 400 です。

## Web サイトで使う

[Releases](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/releases) から使いたいバージョンの
`gen-interface-jp-variable-webfont.zip` を取得します。初回公開前は下記の Nix ビルド手順で同じファイルを生成できます。

Next.js や Astro では、プロジェクトのルートで次のように展開します。

```sh
unzip gen-interface-jp-variable-webfont.zip -d public/fonts/gen-interface-jp-variable
```

共通レイアウトの `<head>` で CSS を読み込みます。サイトをサブパスで公開する場合は、そのパスを先頭に付けてください。

```html
<link rel="stylesheet" href="/fonts/gen-interface-jp-variable/variable.css" />
```

```css
body {
  font-family: "Gen Interface JP Variable", sans-serif;
  font-weight: 400;
}

h1 {
  font-weight: 650;
}
```

`variable.css` が `unicode-range` で文字ごとに読み込む WOFF2 を指定します。
ウェイト別の CSS は不要です。CSS と `w/` の位置関係を保ち、同梱の著作権表示とライセンスも一緒に配置してください。
更新時は CSS とフォントをセットで入れ替えてください。

## デスクトップで使う

`gen-interface-jp-variable-ttf.zip` を展開し、`GenInterfaceJPVariable.ttf` をインストールします。
可変フォントに対応したアプリでウェイトを調整できます。

## Nix でビルドする

Flakes を有効にした Nix を使用します。対象は Apple Silicon Mac（`aarch64-darwin`）と Linux（`x86_64-linux`）です。

```sh
nix build .#variable -o result-variable
nix build .#webfont -o result-webfont
nix build .#release -o result-release
nix flake check --no-update-lock-file -L
```

| 出力 | 内容 |
| --- | --- |
| `result-variable/` | 可変 TTF、著作権表示、ライセンス |
| `result-webfont/` | `variable.css`、`w/*.woff2`、著作権表示、ライセンス |
| `result-release/` | 配布用 ZIP 2 個と `SHA256SUMS` |

必要な出力だけビルドできます。`nix build` の既定は Web フォントです。
別のプロジェクトに直接コピーする場合は、次のパスをコピー先に合わせて変更します。

```sh
dest=../my-app/public/fonts/gen-interface-jp-variable
mkdir -p "$dest"
cp -R result-webfont/. "$dest/"
```

## CI とリリース

[CI](https://github.com/5h0utat0t2uka/gen-interface-jp-variable/actions/workflows/ci.yml) は
`main` への push、`main` 宛てのプルリクエスト、手動実行、リリースタグの push で動きます。
Linux と macOS でテストとビルドを行い、Linux 版の成果物を 7 日間保存します。

公開する際は `pyproject.toml` の `project.version` と `uv.lock` を揃え、変更を `main` に反映します。
バージョン変更時には `nix develop` に入ってから編集し、`uv lock` でロックファイルを更新します。
以下はバージョンが `0.8.1` の場合の公開例です。

```sh
git switch main
git pull --ff-only
git tag -a v0.8.1 -m 'Gen Interface JP Variable v0.8.1'
git push origin refs/tags/v0.8.1
```

タグが `vX.Y.Z` 形式でバージョンと一致し、対象コミットが `main` の履歴に含まれることを確認します。
両 OS の検査に合格すると GitHub Release が公開されます。手動実行では公開されません。
両方の ZIP と `SHA256SUMS` を同じディレクトリにダウンロードした場合、`shasum -a 256 -c SHA256SUMS` で検証できます。

ビルドの構成、依存関係の更新、Fork 時の設定は [開発ガイド](docs/ARCHITECTURE.md) を参照してください。

## 出典とライセンス

- ビルドコードとドキュメントは [MIT License](LICENSE) です。元プロジェクトの作者は Yamato Iizuka 氏です。
- 生成フォントは SIL Open Font License 1.1 です。再配布時は `NOTICE.txt`、`OFL-Inter.txt`、`OFL-NotoSansJP.txt` を同梱してください。
- 入力フォントのライセンスは [Inter](vendor/fonts/Inter-4.1/LICENSE.txt) と [Noto Sans JP](vendor/fonts/Noto_Sans_JP/OFL.txt) を参照してください。
- 日本語の分割定義は [googlefonts/nam-files](https://github.com/googlefonts/nam-files) のデータを使用しています（[Apache License 2.0](vendor/nam-files/LICENSE)）。
