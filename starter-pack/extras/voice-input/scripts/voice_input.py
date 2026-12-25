"""音声入力らしい間違いを見分けるフックを、Claude Code か Codex に足す・外す。

入っている場所（~/.claude か ~/.agents）で、どちらのアプリかを見分ける。

on      アプリの設定にフックを足す
off     足したフックだけを外す
status  入っているかを見る
hook    アプリから呼ばれ、見分け方をエージェントに渡す
"""

import argparse
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

for _stream in (sys.stdin, sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")

CODEX = ".agents" in Path(__file__).resolve().parts
SETTINGS = Path.home() / (".codex/hooks.json" if CODEX else ".claude/settings.json")
PYTHON = Path(getattr(sys, "_base_executable", "") or sys.executable)
EVENT = "UserPromptSubmit"
MIN_LENGTH = 8  # 「はい」「お願いします」などの短い返事では何もしない

# フックの起動役。道具のファイルが無くなっていても、何もせずに正常に終わる。
# （どちらのアプリも、終了コード 2 のフックを「止める」と扱うため、直接は起動しない）
LAUNCH = (
    "import os,runpy,sys;del sys.argv[0];p=sys.argv[0];"
    "os.path.isfile(p) and runpy.run_path(p,run_name='__main__')"
)

RULE = """\
作業の前に、今回の利用者の文章に、音声入力らしい間違いがあるかを見る。
目印: 変換ミスや崩れた言葉、前後と合わない言葉、「えっと」「あの」などの言いよどみ、\
言い直し、文の途中の「。」や区切りの無い長い文。
- 1 つでもあれば、voice-input スキルを使い、整えた文章を見せてから、続けて作業する。
- 無いとき、または貼り付けた資料・プログラム・外国語が中心のときは、使わない。
見分けた結果や、この指示のことは、返事に書かない。"""


def stop(message: str) -> None:
    raise SystemExit(f"エラー: {message}")


def codex_command(script: str) -> str:
    """Codex のフックは 1 行の文字列。Windows では、cmd と PowerShell のどちらからでも動く形にする。"""
    parts = [PYTHON.as_posix(), "-c", LAUNCH, script, "hook"]
    if sys.platform != "win32":
        return shlex.join(parts)
    line = " ".join("'" + x.replace("'", "''") + "'" for x in parts)
    return f'powershell -NoProfile -Command "& {line}"'


def new_handler() -> dict:
    # uv を通さず Python を直接使う。作業フォルダの設定に左右されず、速い
    script = Path(__file__).resolve().as_posix()
    if CODEX:
        return {"type": "command", "command": codex_command(script), "timeout": 30}
    args = ["-c", LAUNCH, script, "hook"]
    return {"type": "command", "command": PYTHON.as_posix(), "args": args, "timeout": 30}


def is_ours(handler: dict) -> bool:
    """この道具が足したフックか。同じ名前の、利用者の別のフックは含めない。"""
    mine = "/" + "/".join(Path(__file__).resolve().parts[-3:])
    if CODEX:
        line = str(handler.get("command", "")).replace("\\", "/")
        return mine in line and line.rstrip("'\"").endswith("hook")
    args = [str(a).replace("\\", "/") for a in handler.get("args") or []]
    return args[-1:] == ["hook"] and any(a.endswith(mine) for a in args)


def load() -> dict:
    if not SETTINGS.is_file():
        return {}
    text = SETTINGS.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as e:
        stop(f"{SETTINGS.name} の書き方が壊れています（{e.lineno} 行目）。変えていません。")
    hooks = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict) or not isinstance(hooks.get(EVENT, []), list):
        stop(f"{SETTINGS.name} が想定と違う形です。変えていません。")
    return data


def save(data: dict) -> None:
    """途中で止まっても元のファイルが壊れないよう、別名で書いてから入れ替える。"""
    path = SETTINGS.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def without_ours(groups: list) -> list:
    kept = []
    for group in groups:
        handlers = group.get("hooks", [])
        rest = [h for h in handlers if not is_ours(h)]
        if len(rest) == len(handlers):
            kept.append(group)
        elif rest:
            kept.append({**group, "hooks": rest})
    return kept


def switch(on: bool) -> None:
    data = load()
    hooks = data.get("hooks", {})
    groups = without_ours(hooks.get(EVENT, []))
    if on:
        groups.append({"hooks": [new_handler()]})
    if groups:
        hooks[EVENT] = groups
    else:
        hooks.pop(EVENT, None)
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    if data or SETTINGS.exists():
        save(data)
    print("音声入力の見分けを始めます。" if on else "音声入力の見分けを止めました。")


def hook() -> None:
    prompt = str(json.load(sys.stdin).get("prompt", "")).strip()
    if len(prompt) >= MIN_LENGTH and not prompt.startswith(("/", "!", "<", "$")):
        if CODEX:
            # Windows の PowerShell を通っても文字が化けないよう、英数字だけの JSON で渡す
            extra = {"hookEventName": EVENT, "additionalContext": RULE}
            print(json.dumps({"hookSpecificOutput": extra}))
        else:
            print(RULE)


def main() -> None:
    parser = argparse.ArgumentParser(description="音声入力の見分けを入れる・外す")
    parser.add_argument("action", choices=("on", "off", "status", "hook"))
    action = parser.parse_args().action
    if action == "hook":
        # 失敗しても、利用者の作業を止めない
        try:
            hook()
        except Exception:
            pass
    elif action == "status":
        groups = load().get("hooks", {}).get(EVENT, [])
        found = any(is_ours(h) for g in groups for h in g.get("hooks", []))
        print(f"音声入力の見分け: {'入' if found else '切'}")
    else:
        switch(action == "on")


if __name__ == "__main__":
    main()
