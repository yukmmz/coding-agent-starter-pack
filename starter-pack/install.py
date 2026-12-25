"""スターターパックを Claude Code か Codex に導入する。

使い方: python install.py --app claude <親フォルダ> [--replace] [--git <git の場所>]
        python install.py --app codex --extra voice-input [--replace]
スキルとルールの文章は Claude Code 用に書いてあり、Codex に入れるときは場所の名前を置き換える。
何度行っても、二重には入らない。今ある設定は消さず、変える前のファイルを控える。
"""

import argparse
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")

PACK = Path(__file__).resolve().parent
HOME = Path.home()
CLAUDE = HOME / ".claude"
CODEX = HOME / ".codex"
AGENTS = HOME / ".agents"
WORKLOG = HOME / ".ai-worklog"
BACKUP = WORKLOG / "backup" / time.strftime("%Y%m%d-%H%M%S")
START, END = "<!-- starter-pack:start -->", "<!-- starter-pack:end -->"
RULE_START, RULE_END = "# starter-pack:start", "# starter-pack:end"
IGNORE = shutil.ignore_patterns("__pycache__", ".DS_Store")
NAMES = {"claude": "CLAUDE.md", "codex": "AGENTS.md"}


def stop(message: str) -> None:
    raise SystemExit(f"エラー: {message}")


def read(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        stop(f"文字の形式が UTF-8 ではないので読めません。何も変えていません: {path}")


def keep(path: Path, move: bool = False) -> None:
    """変える前のファイルを控える。move なら、元の場所から控えへ移す。"""
    if not os.path.lexists(path):
        return
    BACKUP.mkdir(parents=True, exist_ok=True)
    target, n = BACKUP / path.name, 2
    while target.exists():  # 別の場所にある、同じ名前のもの
        target, n = BACKUP / str(n) / path.name, n + 1
    target.parent.mkdir(exist_ok=True)
    if move:
        shutil.move(str(path), str(target))
    else:
        shutil.copy2(path, target)
    with open(BACKUP / "場所.txt", "a", encoding="utf-8") as f:
        f.write(f"{target.relative_to(BACKUP)}\n元の場所: {path}\n作業: スターターパックの導入前\n\n")


def write(path: Path, text: str, backup: bool = True) -> bool:
    """中身が変わるときだけ、控えてから書く。途中で止まっても元は壊れない。"""
    path = path.resolve()
    if path.exists() and path.read_text(encoding="utf-8-sig") == text:
        return False
    if backup:
        keep(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise
    return True


def same(a: Path, b: Path) -> bool:
    diff = filecmp.dircmp(a, b, ignore=["__pycache__", ".DS_Store"])
    if diff.left_only or diff.right_only or diff.funny_files or diff.common_funny:
        return False
    if filecmp.cmpfiles(a, b, diff.common_files, shallow=False)[1:] != ([], []):
        return False
    return all(same(a / d, b / d) for d in diff.common_dirs)


def codex_rules_file() -> Path:
    """Codex は、中身のある AGENTS.override.md があると、AGENTS.md を読まない。"""
    special = CODEX / "AGENTS.override.md"
    return special if read(special).strip() else CODEX / "AGENTS.md"


def convert(text: str) -> str:
    """Claude Code 用の文章を、Codex 用の場所と名前に置き換える。"""
    for old, new in (
        (
            "「設定のフォルダ」は、スキルとルールが入っている `~/.claude`。",
            "「設定のフォルダ」は、スキルが入っている `~/.agents` と、"
            "ルールが入っている `~/.codex` の 2 つ。",
        ),
        ("~/.claude/skills", "~/.agents/skills"),
        ("~/.claude/CLAUDE.md", f"~/.codex/{codex_rules_file().name}"),
        ("~/.claude/.env", "~/.codex/discord-notify.env"),
        ("~/.claude/settings.json", "~/.codex/hooks.json"),
        ("settings.json", "hooks.json"),
        ("CLAUDE.md", "AGENTS.md"),
        ("ClaudeCodeのワークスペース", "Codexのワークスペース"),
    ):
        text = text.replace(old, new)
    return text


def prepare(source: Path, work: Path, app: str) -> Path:
    """入れるスキルを、アプリに合わせた形で一時フォルダに用意する。"""
    made = work / source.name
    shutil.copytree(source, made, ignore=IGNORE)
    if app == "codex":
        for f in made.rglob("*.md"):
            text = f.read_text(encoding="utf-8")
            f.write_bytes(convert(text).encode("utf-8"))
    return made


def put_skills(sources: list, folder: Path, replace: bool) -> int:
    pairs = [(x, folder / x.name) for x in sources]
    pairs = [(s, t) for s, t in pairs if not t.is_dir() or not same(s, t)]
    clash = [t.name for _, t in pairs if os.path.lexists(t)]
    if clash and not replace:
        stop(f"同じ名前のスキルがあります。何も変えていません: {'、'.join(clash)}")
    for source, target in pairs:
        # 新しい方を隣に用意してから入れ替える。途中で止まっても、元のものが残る
        target.parent.mkdir(parents=True, exist_ok=True)
        fresh = target.with_name(f".new-{target.name}")
        shutil.rmtree(fresh, ignore_errors=True)
        shutil.copytree(source, fresh, ignore=IGNORE)
        keep(target, move=True)
        os.replace(fresh, target)
    return len(pairs)


def codex_config() -> tuple:
    """作業記録の場所を書き込めるようにした config.toml の文章と、できないときの理由。"""
    text = read(CODEX / "config.toml")
    try:
        import tomllib  # Python 3.11 から
    except ImportError:
        tomllib = None

    def broken(x: str) -> bool:
        try:
            if tomllib:
                tomllib.loads(x)
        except ValueError:
            return True
        return False

    if broken(text):
        stop("config.toml の書き方が壊れています。何も変えていません。")
    place = json.dumps(str(WORKLOG), ensure_ascii=False)
    if place in text:
        return text, ""
    reason = (
        "config.toml に別の書き方の設定があるので、作業記録の許可は足していません。"
        "記録のたびに許可の画面が出ます（使うのに問題はありません）。"
    )
    # 新しい書き方（permissions）と、ここで足す書き方は、一緒に使えない
    if re.search(r"^\s*(default_permissions\s*=|\[permissions[.\]])", text, re.M):
        return text, reason
    head = re.search(r"^\[sandbox_workspace_write\][^\n]*(\n|\Z)", text, re.M)
    if head:
        rest = text[head.end() :]
        end = re.search(r"^\s*\[", rest, re.M)
        body = rest[: end.start()] if end else rest
        roots = re.search(r"^\s*writable_roots\s*=\s*\[", body, re.M)
        if roots:
            at = head.end() + roots.end()
            new = f"{text[:at]}{place}, {text[at:]}"
        else:
            front = text[: head.end()].rstrip("\n")
            new = f"{front}\nwritable_roots = [{place}]\n{rest}"
    elif "sandbox_workspace_write" in text:
        return text, reason
    else:
        front = text.rstrip() + "\n\n" if text.strip() else ""
        new = f"{front}[sandbox_workspace_write]\nwritable_roots = [{place}]\n"
    return (text, reason) if broken(new) else (new, "")


def codex_allow() -> str:
    """控えだけを、毎回の確認なしで行えるようにする。"""

    def names(*paths: Path) -> str:
        both = [x for p in paths for x in (str(p), p.as_posix())]
        return json.dumps(list(dict.fromkeys(both)), ensure_ascii=False)

    tool = AGENTS / "skills" / "backup-and-undo" / "scripts" / "backup.py"
    act = '["add", "commit"]'
    patterns = (
        f'["git", {act}]',
        f'["git", "-C", {names(CODEX, AGENTS)}, {act}]',
        f'["uv", "run", "--no-project", "python", {names(tool)}]',
    )
    lines = [f'prefix_rule(pattern = {x}, decision = "allow")' for x in patterns]
    block = "\n".join([RULE_START, *lines, RULE_END])
    old = read(CODEX / "rules" / "default.rules")
    if RULE_START in old and RULE_END in old:
        pattern = re.escape(RULE_START) + ".*?" + re.escape(RULE_END)
        return re.sub(pattern, lambda _: block, old, count=1, flags=re.S)
    return (old.rstrip() + "\n\n" if old.strip() else "") + block + "\n"


def load_settings() -> dict:
    path = CLAUDE / "settings.json"
    text = read(path)
    try:
        data = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as e:
        stop(f"settings.json の書き方が壊れています（{e.lineno} 行目）。何も変えていません。")
    part = data.get("permissions", {}) if isinstance(data, dict) else None
    lists = ("allow", "additionalDirectories")
    if not isinstance(part, dict) or any(
        not isinstance(part.get(x, []), list) for x in lists
    ):
        stop("settings.json が想定と違う形です。何も変えていません。")
    return data


def rules() -> list:
    """控えと記録だけを、毎回の確認なしで行えるようにする。"""
    tools = ["Bash"] + (["PowerShell"] if sys.platform == "win32" else [])
    places = list(dict.fromkeys([str(CLAUDE), CLAUDE.as_posix()]))
    places += [f'"{x}"' for x in places if " " in x]
    made = []
    for tool in tools:
        for action in ("add", "commit"):
            made.append(f"{tool}(git {action} *)")
            made += [f"{tool}(git -C {place} {action} *)" for place in places]
    tool_file = CLAUDE / "skills" / "backup-and-undo" / "scripts" / "backup.py"
    for place in dict.fromkeys([str(tool_file), tool_file.as_posix()]):
        for tool in tools:
            for form in (f'"{place}"', place)[: 1 if " " in place else 2]:
                made.append(f"{tool}(uv run --no-project python {form} *)")
    return made + ["Read(~/.ai-worklog/**)", "Edit(~/.ai-worklog/**)"]


def global_rules(parent: Path, app: str, target: Path) -> str:
    text = (PACK / "rules" / "global.md").read_text(encoding="utf-8")
    if app == "codex":
        text = convert(text)
    # 場所は、名前の置き換えに巻き込まれないよう、最後に入れる
    text = text.replace("{{親フォルダの場所}}", str(parent)).strip()
    old = read(target)
    if START in old and END in old:
        pattern = re.escape(START) + ".*?" + re.escape(END)
        return re.sub(pattern, lambda _: text, old, count=1, flags=re.S)
    return (old.rstrip() + "\n\n" if old.strip() else "") + text + "\n"


def start_history(folder: Path, sample: str, git: str) -> str:
    """フォルダの控えを始める。すでに Git があるときは手を加えない。"""

    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([git, "-C", str(folder), *args], capture_output=True)

    lines = (PACK / "skills" / "backup-and-undo" / "assets" / sample).read_text(encoding="utf-8")
    mark = lines.splitlines()[0]
    ignore = folder / ".gitignore"
    old = read(ignore)
    if run("rev-parse", "--is-inside-work-tree").returncode == 0:
        if old.startswith(mark):
            if run("rev-parse", "--verify", "HEAD").returncode == 0:
                return "控えは始まっています"
        else:
            return "すでに Git で管理されているので、変更前のコピーで控えます"
    rest = [x for x in old.splitlines() if x not in lines.splitlines()]
    write(ignore, lines.rstrip() + "\n" + "".join(f"{x}\n" for x in rest))
    steps = [
        ("init",),
        ("config", "user.name", "starter-pack"),
        ("config", "user.email", "starter-pack@localhost"),
        ("config", "core.quotepath", "false"),
        ("config", "core.autocrlf", "false"),
        ("config", "core.longpaths", "true"),
        ("add", "-A"),
        ("commit", "-m", "最初の控え"),
    ]
    for step in steps:
        done = run(*step)
        if done.returncode:
            detail = done.stderr.decode("utf-8", "replace").strip()[-300:]
            return (
                f"要対応: 控えを始められませんでした（git {step[0]}）。"
                f"原因を直して、もう一度行ってください。{detail}"
            )
    return "控えを始めました"


def parent_rules(parent: Path, app: str) -> str:
    """親フォルダの指示ファイルを置く。足りないことがあれば、その内容を返す。"""
    mine = parent / NAMES[app]
    other = parent / NAMES["codex" if app == "claude" else "claude"]
    if mine.exists():
        if "## 仕事の一覧" in read(mine) or other.name in read(mine):
            return ""
        return f"{mine} に、rules/parent.md の節を書き足してください。"
    if "## 仕事の一覧" in read(other):
        # もう 1 つのアプリで使っているフォルダ。一覧が 2 つに分かれないようにする
        text = f"# いつもの作業場所\n\n先に `{other.name}` を読む。「仕事の一覧」などはそこにあり、書き足すのもそこにする。\n"
        write(mine, text + (f"\n@{other.name}\n" if app == "claude" else ""))
    else:
        text = (PACK / "rules" / "parent.md").read_text(encoding="utf-8")
        write(mine, convert(text) if app == "codex" else text)
    return ""


def main() -> None:
    p = argparse.ArgumentParser(description="スターターパックを導入する")
    p.add_argument("parent", type=Path, nargs="?", help="いつもの作業場所（親フォルダ）")
    p.add_argument("--app", choices=tuple(NAMES), required=True, help="使うアプリ")
    p.add_argument("--extra", help="追加機能のフォルダの名前。これだけを入れる")
    p.add_argument("--replace", action="store_true", help="同じ名前のスキルを置き換える")
    p.add_argument("--git", help="git の場所")
    a = p.parse_args()
    skills = (CLAUDE if a.app == "claude" else AGENTS) / "skills"

    if a.extra:
        source = PACK / "extras" / a.extra
        if Path(a.extra).name != a.extra or not (source / "SKILL.md").is_file():
            stop(f"その名前の追加機能はありません: {a.extra}")
        with tempfile.TemporaryDirectory() as work:
            put_skills([prepare(source, Path(work), a.app)], skills, a.replace)
        print(f"入れた場所: {skills / a.extra}\nできました")
        return
    if not a.parent:
        stop("親フォルダを指定してください。")

    # 先に調べ、問題があれば何も変えずに止まる
    parent = a.parent.expanduser().resolve()
    homes = [CLAUDE] if a.app == "claude" else [CODEX, AGENTS]
    if not parent.is_dir():
        stop(f"親フォルダがありません: {parent}")
    if parent == HOME.resolve() or any(
        x.resolve() in (parent, *parent.parents) for x in (CLAUDE, CODEX, AGENTS)
    ):
        stop("親フォルダには、ホームフォルダや設定のフォルダを使えません。")
    note = ""
    if a.app == "claude":
        settings = load_settings()
        rule_file = CLAUDE / "CLAUDE.md"
    else:
        config, note = codex_config()
        allow = codex_allow()
        rule_file = codex_rules_file()
    rule_text = global_rules(parent, a.app, rule_file)
    for name in NAMES.values():
        read(parent / name)
    for folder in (*homes, parent):
        read(folder / ".gitignore")

    others = {x.name for x in parent.iterdir()}
    others -= {"starter-pack", "はじめに.html", ".DS_Store", ".git", ".gitignore"}
    others -= set(NAMES.values())

    with tempfile.TemporaryDirectory() as work:
        found = sorted(x for x in (PACK / "skills").iterdir() if x.is_dir())
        ready = [prepare(x, Path(work), a.app) for x in found]
        count = put_skills(ready, skills, a.replace)
    print(f"スキル: {len(found)} 個（新しく入れた・置き換えた: {count} 個）")

    write(rule_file, rule_text)
    if a.app == "claude":
        part = settings.setdefault("permissions", {})
        before = json.dumps(part)
        # 作業フォルダの外なので、場所も登録しないと、許可があっても毎回確認が出る
        for key, wanted in (("allow", rules()), ("additionalDirectories", [str(WORKLOG)])):
            have = part.setdefault(key, [])
            have += [x for x in wanted if x not in have]
        if json.dumps(part) != before:
            text = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
            # env には秘密の値が入ることがあるので、そのときは控えを増やさない（足すだけなので元は残る）
            write(CLAUDE / "settings.json", text, backup="env" not in settings)
    else:
        secret = re.search(r"env|token|key|secret|password|header", config, re.I)
        write(CODEX / "config.toml", config, backup=not secret)
        write(CODEX / "rules" / "default.rules", allow)
    print("ルールと許可: 設定しました")

    (WORKLOG / "backup").mkdir(parents=True, exist_ok=True)
    index = WORKLOG / "INDEX.md"
    if not index.exists():
        shutil.copyfile(PACK / "skills" / "work-log" / "assets" / "INDEX.md", index)

    todo = [x for x in (note, parent_rules(parent, a.app)) if x]

    git = a.git or shutil.which("git")
    if sys.platform == "darwin" and git == "/usr/bin/git":
        # 開発用の部品が無い Mac では、git を動かすと説明の無い画面が出る
        if subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:
            git = None
    if not git:
        todo.append(
            "Git が無いので、変更前のコピーで控えます。後で Git を入れたら、もう一度行ってください"
            "（今はこのまま進めて構いません）。"
        )
    else:
        for home in homes:
            result = start_history(home, "gitignore-home.txt", git)
            print(f"設定のフォルダ（{home.name}）: {result}")
        if others and not (parent / ".git").exists():
            todo.append(
                f"{parent} には前からファイルがあります。backup-and-undo スキルの「最初の準備」に従い、"
                "秘密のファイルが無いかを見てから控えを始めてください。"
            )
        else:
            result = start_history(parent, "gitignore-parent.txt", git)
            print(f"親フォルダ: {result}")

    if BACKUP.exists():
        print(f"変える前のファイル: {BACKUP}")
    for x in todo:
        print(f"要対応: {x}")
    print("できました")


if __name__ == "__main__":
    main()
