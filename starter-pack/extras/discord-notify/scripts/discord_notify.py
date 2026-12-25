"""Discord へ知らせやファイルを送る。Python の標準の部品だけで動く。

  uv run --no-project python discord_notify.py register   コピーした URL を登録する
  uv run --no-project python discord_notify.py status     設定を見る（URL は出さない）
  uv run --no-project python discord_notify.py send "本文" --file 資料.pdf
  uv run --no-project python discord_notify.py auto on    自動の知らせを始める

送り先の URL は秘密。画面・記録・エラーのどこにも出さない。
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

for _stream in (sys.stdin, sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")

# 入っている場所（~/.claude か ~/.agents）で、どちらのアプリかを見分ける
CODEX = ".agents" in Path(__file__).resolve().parts
CONFIG = Path.home() / (".codex" if CODEX else ".claude")
# Codex は ~/.codex/.env を自動で読み、動かすコマンドにも渡すので、別の名前にする
ENV_FILE = CONFIG / ("discord-notify.env" if CODEX else ".env")
SETTINGS = CONFIG / ("hooks.json" if CODEX else "settings.json")
PYTHON = Path(getattr(sys, "_base_executable", "") or sys.executable)
KEY = "DISCORD_WEBHOOK_URL"
MINUTES_KEY = "DISCORD_NOTIFY_MINUTES"
STAMPS = Path(tempfile.gettempdir()) / "discord-notify"
URL = re.compile(
    r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com"
    r"/api/(?:v\d+/)?webhooks/\d+/[\w-]+"
)
TEXT_LIMIT = 1900  # Discord の上限は 2000 字。「(1/3)」の分を空けておく
FILE_LIMIT = 10 * 1024 * 1024
FILE_COUNT = 10

# フックの起動役。道具のファイルが無くなっていても、何もせずに正常に終わる。
# （どちらのアプリも、終了コード 2 のフックを「止める」と扱うため、直接は起動しない）
LAUNCH = (
    "import os,runpy,sys;del sys.argv[0];p=sys.argv[0];"
    "os.path.isfile(p) and runpy.run_path(p,run_name='__main__')"
)


def stop(message: str) -> None:
    raise SystemExit(f"エラー: {message}")


# --- 設定の読み書き ---


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            key, mark, value = line.strip().partition("=")
            if mark and not key.startswith("#"):
                key = key.removeprefix("export ").strip()
                values[key] = value.strip().strip("'\"")
    return values


def write_env(key: str, value: str) -> None:
    """key の行だけを書き換える。ほかの行は変えない。"""
    lines = []
    if ENV_FILE.is_file():
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    pattern = re.compile(rf"^\s*(export\s+)?{re.escape(key)}\s*=")
    lines = [x for x in lines if not pattern.match(x)] + [f"{key}={value}"]
    write_safely(ENV_FILE, "\n".join(lines) + "\n", private=True)


def write_safely(path: Path, text: str, private: bool = False) -> None:
    """途中で止まっても元のファイルが壊れないよう、別名で書いてから入れ替える。"""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = 0o600 if private or not path.exists() else path.stat().st_mode & 0o777
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def webhook() -> str:
    value = read_env().get(KEY, "")
    return value if URL.fullmatch(value) else ""


# --- 送る ---


def post(url: str, data: bytes, kind: str, timeout: int) -> None:
    headers = {"Content-Type": kind, "User-Agent": "discord-notify/1.0"}
    for attempt in range(3):
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout):
                return
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                try:
                    wait = float(e.headers.get("Retry-After", 2))
                except ValueError:
                    wait = 2.0
                if wait <= 10:
                    time.sleep(wait)
                    continue
            reasons = {
                401: "送り先が無効です。登録し直してください。",
                404: "送り先が見つかりません。Discord 側で消された可能性があります。",
                413: "ファイルが大きすぎます。",
                429: "短い間に送りすぎました。少し待ってください。",
            }
            stop(reasons.get(e.code, f"Discord に断られました（番号 {e.code}）。"))
        except OSError as e:
            stop(f"Discord につながりません（{type(e).__name__}）。")


def split_text(text: str) -> list[str]:
    """上限を超える本文を、できるだけ行の区切りで分ける。"""
    parts = []
    while len(text) > TEXT_LIMIT:
        cut = text.rfind("\n", 1, TEXT_LIMIT)
        cut = cut if cut > 0 else TEXT_LIMIT
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return parts + [text]


def payload(text: str) -> bytes:
    # allowed_mentions: 本文に @everyone などがあっても、呼び出しにしない
    body = {"content": text, "allowed_mentions": {"parse": []}}
    return json.dumps(body).encode()


def send(url: str, text: str, files: list[Path], timeout: int = 20) -> None:
    parts = split_text(text) if text else [""]
    marks = len(parts) > 1
    parts = [f"({i}/{len(parts)}) {p}" if marks else p for i, p in enumerate(parts, 1)]
    plain = parts[:-1] if files else parts
    for part in plain:
        post(url, payload(part), "application/json", timeout)
        if marks:
            time.sleep(0.5)
    if not files:
        return
    edge = uuid.uuid4().hex
    body = [
        f'--{edge}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
        "Content-Type: application/json\r\n\r\n".encode(),
        payload(parts[-1]),
    ]
    for i, path in enumerate(files):
        name = re.sub(r'["\r\n\\]', "_", path.name)
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body += [
            f'\r\n--{edge}\r\nContent-Disposition: form-data; name="files[{i}]"; '
            f'filename="{name}"\r\nContent-Type: {kind}\r\n\r\n'.encode(),
            path.read_bytes(),
        ]
    body.append(f"\r\n--{edge}--\r\n".encode())
    post(url, b"".join(body), f"multipart/form-data; boundary={edge}", 120)


def cmd_send(a) -> None:
    files = [Path(f).expanduser().resolve() for f in a.file]
    if not a.text and not files:
        stop("本文かファイルのどちらかが要ります。")
    for path in files:
        if not path.is_file():
            stop(f"ファイルがありません: {path}")
    if len(files) > FILE_COUNT:
        stop(f"一度に送れるファイルは {FILE_COUNT} 個までです。")
    size = sum(p.stat().st_size for p in files)
    if size > FILE_LIMIT:
        stop(f"ファイルの合計が {size / 1024 / 1024:.1f}MB です。10MB までです。")
    url = webhook()
    if not url:
        stop("送り先がまだ登録されていません。")
    if a.dry_run:
        print("確認だけで、送っていません。")
        print(f"本文: {a.text or '（なし）'}")
        print(f"ファイル: {', '.join(p.name for p in files) or '（なし）'}")
        return
    send(url, a.text, files)
    print("送りました。")


# --- 登録 ---


def clipboard(clear: bool = False) -> str:
    if sys.platform == "darwin":
        command = ["pbcopy"] if clear else ["pbpaste"]
    elif sys.platform == "win32":
        script = "Set-Clipboard -Value ' '" if clear else "Get-Clipboard -Raw"
        command = ["powershell", "-NoProfile", "-Command", script]
    elif shutil.which("wl-paste"):
        command = ["wl-copy", "--clear"] if clear else ["wl-paste"]
    else:
        command = ["xclip", "-selection", "clipboard", "-i" if clear else "-o"]
    try:
        done = subprocess.run(command, input=b"", capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        stop("コピーした内容を読めませんでした。")
    return done.stdout.decode("utf-8", "replace").strip()


def cmd_register(a) -> None:
    url = clipboard()
    if not URL.fullmatch(url):
        stop("コピーされているものが、ウェブフック URL ではありません。")
    # 形が違う値でも、利用者が別の目的で入れたものかもしれないので、黙って消さない
    if read_env().get(KEY, url) not in ("", url) and not a.replace:
        stop("別の送り先が登録済みです。置き換えるなら --replace を付けます。")
    write_env(KEY, url)
    print("送り先を登録しました。")
    clipboard(clear=True)
    if URL.fullmatch(clipboard()):
        print("コピーした URL がまだ残っています。別の文字をコピーしてください。")
    else:
        print("コピーした URL は、クリップボードから消しました。")


# --- 自動の知らせ ---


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


def load_settings() -> dict:
    if not SETTINGS.is_file():
        return {}
    text = SETTINGS.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as e:
        stop(f"{SETTINGS.name} の書き方が壊れています（{e.lineno} 行目）。変えていません。")
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        stop(f"{SETTINGS.name} が想定と違う形です。変えていません。")
    return data


def without_ours(hooks: dict) -> dict:
    result = {}
    for event, groups in hooks.items():
        kept = []
        for group in groups:
            handlers = group.get("hooks", [])
            rest = [h for h in handlers if not is_ours(h)]
            if rest or not handlers:
                kept.append({**group, "hooks": rest} if handlers else group)
        if kept:
            result[event] = kept
    return result


def cmd_auto(a) -> None:
    data = load_settings()
    hooks = without_ours(data.get("hooks", {}))
    if a.state == "on":
        if not webhook():
            stop("先に送り先を登録してください。")
        events = [("UserPromptSubmit", None), ("Stop", None)]
        if CODEX:
            events += [("PermissionRequest", None)]
        else:
            events += [("PreToolUse", "AskUserQuestion")]
            events += [("Notification", "permission_prompt")]
        for event, matcher in events:
            group: dict = {"matcher": matcher} if matcher else {}
            hooks.setdefault(event, []).append({**group, "hooks": [new_handler()]})
        write_env(MINUTES_KEY, f"{a.minutes:g}")
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    if data or SETTINGS.exists():
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        write_safely(SETTINGS, text)
    if a.state == "on":
        print(f"頼んでから {a.minutes:g} 分以上たったときに、自動で知らせます。")
    else:
        print("自動の知らせを止めました。")


def hook() -> None:
    """アプリから呼ばれる。頼んだ時刻を控え、時間がたっていれば知らせる。"""
    data = json.load(sys.stdin)
    event = data.get("hook_event_name", "")
    session = re.sub(r"[^\w-]", "", str(data.get("session_id", ""))) or "none"
    stamp = STAMPS / session
    if event == "UserPromptSubmit":
        STAMPS.mkdir(parents=True, exist_ok=True)
        for old in STAMPS.iterdir():
            if time.time() - old.stat().st_mtime > 7 * 86400:
                old.unlink(missing_ok=True)
        stamp.write_text(str(time.time()), encoding="utf-8")
        return
    if not stamp.is_file():
        return
    try:
        minutes = float(read_env().get(MINUTES_KEY, "3"))
    except ValueError:
        minutes = 3.0
    if time.time() - float(stamp.read_text(encoding="utf-8")) < minutes * 60:
        return
    text = {
        "Stop": "✅ 作業が終わりました",
        "PreToolUse": "❓ 質問があります。返事を待っています",
        "Notification": "🔑 許可を待っています",
        "PermissionRequest": "🔑 許可を待っています",
    }.get(event)
    url = webhook()
    if text and url:
        # 会話やファイルの中身は送らない。フォルダの名前だけを添える
        folder = Path(str(data.get("cwd", "")).replace("\\", "/")).name
        send(url, f"{text}\nフォルダ: {folder}", [], timeout=10)


def cmd_hook(_a) -> None:
    # 知らせの失敗で、利用者の作業を止めない
    try:
        hook()
    except (Exception, SystemExit):
        pass


def cmd_status(_a) -> None:
    values = read_env()
    print(f"送り先: {'登録済み' if webhook() else '未登録'}")
    groups = [g for gs in load_settings().get("hooks", {}).values() for g in gs]
    on = any(is_ours(h) for g in groups for h in g.get("hooks", []))
    minutes = values.get(MINUTES_KEY, "3")
    print(f"自動の知らせ: {f'入（{minutes} 分以上）' if on else '切'}")


def main() -> int:
    p = argparse.ArgumentParser(description="Discord へ知らせやファイルを送る")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("register", help="コピーした URL を登録する")
    s.add_argument("--replace", action="store_true", help="今の送り先を置き換える")
    s.set_defaults(func=cmd_register)
    s = sub.add_parser("status", help="設定を見る")
    s.set_defaults(func=cmd_status)
    s = sub.add_parser("send", help="送る")
    s.add_argument("text", nargs="?", default="")
    s.add_argument("--file", action="append", default=[], help="繰り返し指定できる")
    s.add_argument("--dry-run", action="store_true", help="送らずに確かめる")
    s.set_defaults(func=cmd_send)
    s = sub.add_parser("auto", help="自動の知らせを始める・止める")
    s.add_argument("state", choices=("on", "off"))
    s.add_argument("--minutes", type=float, default=3, help="何分以上なら知らせるか")
    s.set_defaults(func=cmd_auto)
    s = sub.add_parser("hook")
    s.set_defaults(func=cmd_hook)
    a = p.parse_args()
    a.func(a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
