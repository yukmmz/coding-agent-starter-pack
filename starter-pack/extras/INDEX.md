# 追加機能の入れ方

「追加機能『〇〇』を導入して」と頼まれたら、表から選び、下の手順で入れる。名前が少し違っても、内容が合うものを選ぶ。

| 追加機能 | フォルダ |
|---|---|
| 音声入力を整える | [voice-input](voice-input/SKILL.md) |
| PDF セット | [pdf-tools](pdf-tools/SKILL.md) |
| Discord で知らせる | [discord-notify](discord-notify/SKILL.md) |
| やることリスト | [todo-list](todo-list/SKILL.md) |

1. 次で入れる。`<元>` は、このフォルダの 1 つ上（`install.py` があるフォルダ）の実際の場所。`--app` は、今動いているアプリに合わせて `claude` か `codex` にする。手でコピーしない（場所の名前を、アプリに合わせて置き換えるため）。

    ```bash
    uv run --no-project python "<元>/install.py" \
      --app claude --extra voice-input
    ```

2. `同じ名前のスキルがあります` と出たら、置き換えてよいかを聞き、よければ `--replace` を付ける。元のものは `~/.ai-worklog/backup/` に残る。
3. `入れた場所` に出たフォルダの `SKILL.md` を読み、「最初の準備」を行う。
4. 頼み方の例を 1 つ伝える。新しい会話から自動で使えるようになることも添える。

外したいと言われたら、`SKILL.md` に「やめるとき」があれば先に行い、[削除するとき](../skills/backup-and-undo/SKILL.md#削除するとき) に従ってフォルダをごみ箱へ移す。利用者が作ったファイルは残す。
