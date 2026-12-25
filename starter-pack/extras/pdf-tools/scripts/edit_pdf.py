"""PDF をつなげる・分ける・ページを取り出す・消す・回す・文字を読む。

元の PDF は変えず、いつも新しいファイルに書き出す。

  uv run --no-project --with "pypdf[crypto]" python edit_pdf.py merge a.pdf b.pdf -o c.pdf
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")


def stop(message: str) -> None:
    raise SystemExit(f"エラー: {message}")


def open_pdf(path: Path) -> PdfReader:
    if not path.is_file():
        stop(f"ファイルがありません: {path}")
    try:
        reader = PdfReader(path)
        locked = reader.is_encrypted and not reader.decrypt("")
        if not locked:
            len(reader.pages)
    except Exception as e:  # 壊れた PDF の理由をそのまま伝える
        stop(f"{path.name} を開けません: {e}")
    if locked:
        stop(f"{path.name} は、開くのにパスワードが要ります。")
    return reader


def parse_pages(spec: str, total: int) -> list[int]:
    """「1-3,5,8-」を、0 から数えた番号の並びにする。書いた順を保つ。"""
    result: list[int] = []
    try:
        for part in spec.split(","):
            first, dash, last = part.strip().partition("-")
            start = int(first) if first or not dash else 1
            end = (int(last) if last else total) if dash else start
            if start > end:
                stop(f"ページの範囲が逆です: {part}")
            result += range(start - 1, end)
    except ValueError:
        stop(f"ページの書き方が正しくありません: {spec}")
    outside = sorted({i + 1 for i in result if not 0 <= i < total})
    if outside:
        stop(f"無いページです: {outside}（全部で {total} ページ）")
    return result


def output_path(given: Path | None, source: Path, tail: str) -> Path:
    out = (given or source.with_name(f"{source.stem}_{tail}.pdf")).expanduser()
    if out.exists():
        stop(f"同じ名前のファイルがあります: {out}")
    return out


def save(writer: PdfWriter, out: Path, expected: int) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as f:
        writer.write(f)
    pages = len(PdfReader(out).pages)
    if pages != expected:
        stop(f"ページ数が合いません（{expected} のはずが {pages}）: {out}")
    print(f"できました: {out}（{pages} ページ）")


def save_pages(reader: PdfReader, pages: list[int], out: Path) -> None:
    writer = PdfWriter()
    writer.append(reader, pages=pages, import_outline=False)
    save(writer, out, len(pages))


def cmd_info(a) -> None:
    for path in a.inputs:
        reader = open_pdf(path)
        box = reader.pages[0].mediabox
        w, h = (round(float(v) / 72 * 25.4) for v in (box.width, box.height))
        size = path.stat().st_size / 1024 / 1024
        print(f"{path.name}: {len(reader.pages)} ページ, {w}×{h}mm, {size:.1f}MB")


def cmd_merge(a) -> None:
    writer, total = PdfWriter(), 0
    out = output_path(a.output, a.inputs[0], "まとめ")
    for path in a.inputs:
        reader = open_pdf(path)
        total += len(reader.pages)
        print(f"  {path.name}（{len(reader.pages)} ページ）")
        writer.append(reader)
    save(writer, out, total)


def cmd_split(a) -> None:
    reader = open_pdf(a.input)
    total = len(reader.pages)
    if a.at:
        starts = sorted({0, *parse_pages(a.at, total)})
    elif a.every > 0:
        starts = list(range(0, total, a.every))
    else:
        stop("--every は 1 以上にしてください。")
    folder = (a.output or a.input.with_name(f"{a.input.stem}_分割")).expanduser()
    if folder.exists():
        stop(f"同じ名前のフォルダがあります: {folder}")
    for n, (lo, hi) in enumerate(zip(starts, starts[1:] + [total]), 1):
        name = f"{a.input.stem}_{n:02d}.pdf"
        save_pages(reader, list(range(lo, hi)), folder / name)


def cmd_extract(a) -> None:
    reader = open_pdf(a.input)
    pages = parse_pages(a.pages, len(reader.pages))
    save_pages(reader, pages, output_path(a.output, a.input, "抜き出し"))


def cmd_delete(a) -> None:
    reader = open_pdf(a.input)
    total = len(reader.pages)
    drop = set(parse_pages(a.pages, total))
    keep = [i for i in range(total) if i not in drop]
    if not keep:
        stop("全部のページを消すことになります。")
    save_pages(reader, keep, output_path(a.output, a.input, "削除後"))


def cmd_rotate(a) -> None:
    if a.degrees % 90:
        stop("角度は 90、180、270 のどれかにしてください。")
    reader = open_pdf(a.input)
    total = len(reader.pages)
    targets = parse_pages(a.pages, total) if a.pages else range(total)
    writer = PdfWriter()
    writer.append(reader)
    for i in set(targets):
        writer.pages[i].rotate(a.degrees)
    save(writer, output_path(a.output, a.input, "回転"), total)


def cmd_text(a) -> None:
    reader = open_pdf(a.input)
    total = len(reader.pages)
    pages = parse_pages(a.pages, total) if a.pages else range(total)
    blocks, empty = [], []
    for i in pages:
        body = reader.pages[i].extract_text() or ""
        if not body.strip():
            empty.append(i + 1)
        blocks.append(f"--- {i + 1} ページ ---\n{body}")
    text = "\n\n".join(blocks)
    if a.output:
        out = output_path(a.output, a.input, "文字")
        out.write_text(text, encoding="utf-8")
        print(f"できました: {out}")
    else:
        print(text)
    if empty:
        print(f"注意: 文字が取れないページ（画像だけの可能性）: {empty}", file=sys.stderr)


def main() -> int:
    p = argparse.ArgumentParser(description="PDF を編集する。ページは 1 から数える")
    sub = p.add_subparsers(dest="cmd", required=True)
    specs = {
        "info": ("ページ数と大きさを見る", cmd_info),
        "merge": ("書いた順につなげる", cmd_merge),
        "split": ("分ける", cmd_split),
        "extract": ("取り出す・並べ替える", cmd_extract),
        "delete": ("ページを除く", cmd_delete),
        "rotate": ("右に回す", cmd_rotate),
        "text": ("文字を読む", cmd_text),
    }
    for name, (text, func) in specs.items():
        s = sub.add_parser(name, help=text)
        s.set_defaults(func=func)
        if name in ("info", "merge"):
            s.add_argument("inputs", nargs="+", type=Path)
        else:
            s.add_argument("input", type=Path)
        if name in ("extract", "delete"):
            s.add_argument("pages", help="例: 1-3,5,8-")
        if name == "rotate":
            s.add_argument("degrees", type=int)
        if name in ("rotate", "text"):
            s.add_argument("--pages", help="省略すると全部")
        if name == "split":
            s.add_argument("--every", type=int, default=1, help="何ページずつか")
            s.add_argument("--at", help="新しいファイルを始めるページ。例: 5,11")
        if name != "info":
            s.add_argument("-o", "--output", type=Path)
    a = p.parse_args()
    a.func(a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
