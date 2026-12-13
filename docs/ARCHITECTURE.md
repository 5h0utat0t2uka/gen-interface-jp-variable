# 開発ガイド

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

## ビルドの流れ

1. [flake.nix](../flake.nix) が `flake.lock` の Nix 入力と `uv.lock` の Python パッケージを使い、uv2nix で Python 3.13 の環境を構築します。元フォントと日本語の分割定義は `vendor/` に固定しています。
2. [font.build](../src/font/build.py) が Inter Variable と Noto Sans JP から 100 刻みで 8 個の中間マスターを作ります。これらはビルド中だけ使用します。
3. [variable.build](../src/variable/build.py) が各マスターのグリフ順と文字マップを照合し、マーク位置の並びを揃えてから fontTools varLib で 1 個の可変 TTF を生成します。
4. [webfont.build](../src/webfont/build.py) が `japanese_default.txt` の順に文字を割り当て、未割り当ての文字を追加で分割します。各 WOFF2 はウェイト軸を維持し、生成した CSS が各ファイルの文字範囲を指定します。
5. [package_release.py](../scripts/package_release.py) が配布ファイルを選別し、ZIP 内の順序・時刻・パーミッションを固定して、2 個の ZIP と SHA-256 の一覧を生成します。

## 検証

`nix flake check --no-update-lock-file -L` で現在のプラットフォームに対して以下を実行します。

| 検査 | 内容 |
| --- | --- |
| `lock` | オフラインで `uv lock --check` を実行 |
| `tests` | pytest で生成処理と文字の分割を検査 |
| `fonts` | 可変 TTF の欧文・かな・漢字の変化量、各 WOFF2 の軸と文字マップ、CSS の一致を確認 |
| `release` | WOFF2 の連番と参照先、アーカイブの構成と CRC を確認 |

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
両 OS の検査に合格すると、GitHub Releases に TTF と Web フォントの ZIP、`SHA256SUMS` を公開します。
