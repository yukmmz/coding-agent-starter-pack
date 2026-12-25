---
name: pdf-tools
description: 文書や表を PDF にする。PDF をつなげる、分ける、ページを取り出す・消す・並べ替える・回す、中の文字を読む。「PDF にして」「印刷できる形にして」「この表を PDF で提出したい」「PDF を 1 つにまとめて」「3 ページ目だけ取り出して」「PDF の向きを直して」「PDF の文字を取り出して」と言われたときに使う。
---

# PDF セット

要るもの: uv と、Chrome か Edge（PDF を作るときだけ。Windows には Edge が最初から入っている）。

以下の `<スキル>` は、このファイルがあるフォルダの実際の場所にする。PowerShell では、行の終わりの `\` を除いて 1 行にする。

## 最初の準備

1. `uv --version` で、uv があるかを見る。無ければ、入れてよいかを聞く。
2. 短い文書を一時フォルダに作り、[PDF を作る](#pdf-を作る) を 1 回試す。初めては部品のダウンロードがあり、許可の画面が出ることを先に伝える。
3. `NO_BROWSER` と出たら、Chrome を自分で入れてもらうか、専用の小さなブラウザを入れるかを選んでもらう。後者は 100MB ほどのダウンロードになることを伝え、返事をもらってから行う。

    ```bash
    uv run --no-project --with playwright \
      playwright install chromium-headless-shell
    ```

## PDF を作る

```bash
uv run --no-project --with markdown python \
  "<スキル>/scripts/make_pdf.py" "案内.md"
```

- 扱えるもの: `.md`、`.txt`、`.csv`、`.tsv`。いくつか並べると、書いた順に 1 つの PDF になる。
- 名前を決めるときは `-o "売上.pdf"`。
- 7 列以上の CSV・TSV があると、自動で横向きになる。変えるときは `--portrait`（縦）か `--landscape`（横）。
- ほかに `--paper A3`、`--font-size 9`、`--no-heading`（表の名前を出さない）がある。
- Word・Excel・PowerPoint のファイルは、そのアプリの「PDF として保存」を案内する。見た目が崩れないため。

## PDF を編集する

```bash
uv run --no-project --with "pypdf[crypto]" python \
  "<スキル>/scripts/edit_pdf.py" \
  merge "表紙.pdf" "本文.pdf" -o "提出用.pdf"
```

`merge` の所を、したいことに合わせて変える。ページは 1 から数え、`1-3,5,8-` のように書く。

| したいこと | 書き方 |
|---|---|
| ページ数と大きさを見る | `info a.pdf` |
| 書いた順につなげる | `merge a.pdf b.pdf` |
| 1 ページずつ分ける | `split a.pdf` |
| 5 ページごとに分ける | `split a.pdf --every 5` |
| 4 ページ目から別にする | `split a.pdf --at 4` |
| 取り出す・並べ替える | `extract a.pdf 3,1,2` |
| ページを除く | `delete a.pdf 2,5-7` |
| 右に 90 度回す | `rotate a.pdf 90 --pages 2` |
| 文字を読む | `text a.pdf` |

- 元の PDF は変わらず、新しいファイルができる。
- つなげる順番がはっきりしないときは、順番の案を見せて確かめる。
- 文字が取れないページは、写真のように取り込まれたもの。そのページを画像として見て読む。
- 開くのにパスワードが要る PDF は、利用者に解除したものを用意してもらう。パスワードを会話に書いてもらわない。

## 同じ名前のファイルがあるとき

作る道具は、上書きせずに止まる。別の名前にするか、置き換えるかを聞く。
自分が今の作業で作った PDF の作り直しなら、聞かずに置き換えてよい。置き換える前に [backup-and-undo スキル](../backup-and-undo/SKILL.md) で控えを取り、`make_pdf.py` に `--overwrite` を付ける。`edit_pdf.py` では、別の名前で作る。

## 渡す前に

できた PDF を開いて、文字の化け、はみ出し、表の切れ方、ページ数を見る。
提出用なら、利用者にも開いて見てもらう。
