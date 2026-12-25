"""変える前のファイルやフォルダを ~/.ai-worklog/backup/ へコピーする。

使い方: python backup.py <ファイル> [<ファイル> ...] --note "金額の表を直す前"
コピー先は決まっていて、ほかの場所には書かない。取りすぎも、ここで防ぐ。
"""

import argparse
import filecmp
import fnmatch
import re
import shutil
import sys
import time
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")

STORE = Path.home() / ".ai-worklog" / "backup"
LIST = "場所.txt"
MB = 1024 * 1024
ONE_LIMIT = 50 * MB
ALL_LIMIT = 1024 * MB
KEEP = 3  # 同じファイルのコピーを残す数
SECRET = (".env", ".env.*", "*パスワード*", "*暗証番号*", "*password*")
SECRET += ("*credentials*", "*.key", "*.pem", "*.p12", "*.pfx", "*.kdbx")


def size(path: Path) -> int:
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return path.stat().st_size if path.is_file() else 0


def copies(source: Path) -> list:
    """source のコピーを古い順に返す。1 つだけ入っているフォルダに限る。"""
    found = []
    for folder in STORE.iterdir() if STORE.is_dir() else []:
        note = folder / LIST
        if not note.is_file():
            continue
        places = re.findall(r"^元の場所: (.+)$", note.read_text("utf-8"), re.M)
        if places == [str(source)] and (folder / source.name).exists():
            found.append(folder)
    return sorted(found, key=lambda x: (x / LIST).stat().st_mtime_ns)


def backup(source: Path, note: str, large: bool, protect: list) -> bool:
    def no(reason: str) -> bool:
        print(f"控えていません（{reason}）: {source}")
        return False

    if not source.exists():
        return no("見つかりません")
    if STORE.resolve() in (source, *source.parents) or source in STORE.resolve().parents:
        return no("控えの置き場所そのものです")
    names = [source.name] + [f.name for f in source.rglob("*")] * source.is_dir()
    if any(fnmatch.fnmatch(n.lower(), s) for n in names for s in SECRET):
        return no("パスワードなどの秘密らしい名前のファイルがあります")

    old = copies(source)
    if old and source.is_file():
        last = old[-1] / source.name
        if filecmp.cmp(last, source, shallow=False):
            print(f"前の控えと同じ中身です: {last}")
            return True
    need = size(source)
    if need > ONE_LIMIT and not large:
        return no(f"{need / MB:.0f}MB あり、50MB を超えています")
    total = size(STORE)
    if total + need > ALL_LIMIT:
        count = sum(1 for x in STORE.iterdir() if x.is_dir())
        return no(f"控えが {count} 件・{total / MB:.0f}MB あり、合計 1GB を超えます")

    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 2
    folder = STORE / stamp
    while folder.exists():
        folder, n = STORE / f"{stamp}-{n}", n + 1
    folder.mkdir(parents=True)
    try:
        if source.is_dir():
            shutil.copytree(source, folder / source.name, symlinks=True)
        else:
            shutil.copy2(source, folder / source.name)
        text = f"{source.name}\n元の場所: {source}\n作業: {note}\n"
        (folder / LIST).write_text(text, encoding="utf-8")
    except (OSError, shutil.Error) as e:
        shutil.rmtree(folder, ignore_errors=True)
        return no(f"コピーできませんでした: {e}")
    print(f"控えました: {folder / source.name}")

    # 自分が作った古いコピーだけを消す。元のファイルには触れない
    for extra in old[: max(0, len(old) + 1 - KEEP)]:
        if extra.resolve() not in protect:
            shutil.rmtree(extra, ignore_errors=True)
            print(f"古い控えを消しました: {extra.name}")
    return True


def main() -> int:
    p = argparse.ArgumentParser(description="変える前のファイルを控える")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--note", required=True, help="何の作業の前か")
    p.add_argument("--large", action="store_true", help="50MB を超えても控える")
    p.add_argument("--protect", action="append", default=[], help="消さない控え")
    a = p.parse_args()
    protect = [(STORE / x).resolve() for x in a.protect]
    note = " ".join(a.note.split())
    done = [
        backup(f.expanduser().resolve(), note, a.large, protect) for f in a.files
    ]
    return 0 if all(done) else 1


if __name__ == "__main__":
    raise SystemExit(main())
