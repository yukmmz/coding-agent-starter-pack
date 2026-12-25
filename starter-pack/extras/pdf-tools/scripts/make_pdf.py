"""文書（.md / .txt）や表（.csv / .tsv）を PDF にする。

パソコンに入っている Chrome・Edge などを画面を出さずに動かし、印刷機能で PDF を作る。

  uv run --no-project --with markdown python make_pdf.py 案内.md
  uv run --no-project --with markdown python make_pdf.py 4月.csv 5月.csv -o 売上.pdf
"""

from __future__ import annotations

import argparse
import csv
import html
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8")

# Mac のヒラギノで作った PDF は、見た目は正しくても検索とコピーで文字が化ける（日→⽇）。
# 化けない Arial Unicode MS を先頭に置く。Windows には無いので、次の BIZ UD ゴシックになる。
FONTS = (
    "'Arial Unicode MS', 'BIZ UDPGothic', 'Meiryo', 'Yu Gothic', "
    "'Hiragino Sans', 'Noto Sans CJK JP', 'Noto Sans JP', sans-serif"
)
MONO = f"Menlo, Consolas, {FONTS}"
TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
TABLE_SUFFIXES = {".csv", ".tsv"}
NUMBER = re.compile(r"^[+\-−△▲¥￥]*[\d,]+(\.\d+)?[%％円]?$")
PAPER = {"A4": (210, 297), "A3": (297, 420), "B5": (182, 257), "Letter": (216, 279)}


def stop(message: str) -> None:
    raise SystemExit(f"エラー: {message}")


def find_browser(given: str | None) -> str:
    if given:
        if Path(given).is_file():
            return given
        stop(f"指定されたブラウザがありません: {given}")
    home = Path.home()
    found: list[Path] = []
    if sys.platform == "darwin":
        apps = (
            "Google Chrome",
            "Microsoft Edge",
            "Brave Browser",
            "Chromium",
            "Vivaldi",
        )
        for base in (Path("/Applications"), home / "Applications"):
            found += [base / f"{a}.app/Contents/MacOS/{a}" for a in apps]
        cache = home / "Library/Caches/ms-playwright"
    elif sys.platform == "win32":
        tails = (
            "Google/Chrome/Application/chrome.exe",
            "Microsoft/Edge/Application/msedge.exe",
            "BraveSoftware/Brave-Browser/Application/brave.exe",
        )
        for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if os.environ.get(key):
                found += [Path(os.environ[key]) / t for t in tails]
        cache = Path(os.environ.get("LOCALAPPDATA", home)) / "ms-playwright"
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            if shutil.which(name):
                found.append(Path(shutil.which(name)))
        cache = home / ".cache/ms-playwright"
    # 専用の小さなブラウザを後から入れた場合
    if cache.is_dir():
        for name in ("chrome-headless-shell", "chrome-headless-shell.exe"):
            found += sorted(cache.glob(f"chromium_headless_shell-*/*/{name}"))
    for path in found:
        if path.is_file():
            return str(path)
    print("NO_BROWSER: Chrome も Edge も見つかりません。", file=sys.stderr)
    raise SystemExit(3)


def read_text(path: Path, encoding: str | None) -> str:
    for enc in (encoding,) if encoding else ("utf-8-sig", "cp932"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    stop(f"{path.name} の文字の種類が分かりません。--encoding で指定してください。")
    return ""


def slug(value: str, separator: str) -> str:
    value = re.sub(r"[^\w\s-]", "", value.lower())
    return re.sub(r"\s", separator, value.strip())


def document_html(path: Path, encoding: str | None) -> str:
    text = read_text(path, encoding)
    if path.suffix.lower() == ".txt":
        return f'<div class="plain">{html.escape(text)}</div>'
    import markdown

    # 前の行と空行で区切られていない箇条書きも、箇条書きとして扱う
    text = re.sub(
        r"(?m)^(?![ \t]*(?:[-*+]|\d+\.)[ \t])([^\n|#>`]+)\n(?=(?:[-*+]|\d+\.)[ \t])",
        r"\1\n\n",
        text,
    )
    body = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "toc", "sane_lists", "nl2br"],
        extension_configs={"toc": {"slugify": slug}},
    )
    body = body.replace("[ ] ", "☐ ").replace("[x] ", "☑ ")
    # 画像だけの段落は、説明の文を画像の下に出す
    body = re.sub(
        r'<p>\s*(<img[^>]*?alt="([^"]+)"[^>]*>)\s*</p>',
        r"<figure>\1<figcaption>\2</figcaption></figure>",
        body,
    )

    def absolute(m: re.Match) -> str:
        src = html.unescape(m.group(2))
        if re.match(r"(https?|data|file):", src):
            return m.group(0)
        image = (path.parent / unquote(src)).resolve()
        if not image.is_file():
            print(f"注意: 画像が見つかりません: {src}", file=sys.stderr)
        return f"{m.group(1)}{html.escape(image.as_uri())}{m.group(3)}"

    return re.sub(r'(<img[^>]*?src=")([^"]*)(")', absolute, body)


def table_html(path: Path, encoding: str | None, heading: bool) -> str:
    text = read_text(path, encoding)
    mark = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = [
        r
        for r in csv.reader(text.splitlines(keepends=True), delimiter=mark)
        if any(c.strip() for c in r)
    ]
    if not rows:
        stop(f"{path.name} に読み取れる行がありません。")
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    right = set()
    for i in range(width):
        values = [r[i].strip() for r in rows[1:] if r[i].strip()]
        if values and all(NUMBER.match(v) for v in values):
            # 電話番号や会員番号のように 0 から始まるものは、数量ではないので左に寄せる
            if not any(re.match(r"0\d", v) for v in values):
                right.add(i)

    def line(row: list[str], tag: str) -> str:
        cells = ""
        for i, c in enumerate(row):
            cls = ' class="num"' if i in right else ""
            cells += f"<{tag}{cls}>{html.escape(c)}</{tag}>"
        return f"<tr>{cells}</tr>"

    print(f"{path.name}: {len(rows) - 1} 行 × {width} 列")
    title = f"<h1>{html.escape(path.stem)}</h1>" if heading else ""
    body = "".join(line(r, "td") for r in rows[1:])
    return (
        f'{title}<table class="sheet"><thead>{line(rows[0], "th")}</thead>'
        f"<tbody>{body}</tbody></table>"
    )


def page_html(sections: list[str], args, title: str, landscape: bool) -> str:
    w, h = PAPER[args.paper]
    if landscape:
        w, h = h, w
    size = args.font_size
    nonce = secrets.token_urlsafe(12)
    css = f"""
@page {{ size: {w}mm {h}mm; margin: 16mm 15mm; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; width: {w - 30}mm; font: {size}pt/1.75 {FONTS}; color: #1a1a1a;
  -webkit-print-color-adjust: exact; overflow-wrap: anywhere; }}
section + section {{ break-before: page; }}
h1, h2, h3, h4 {{ line-height: 1.4; break-after: avoid; margin: 1.4em 0 .5em; }}
h1 {{ font-size: 1.6em; margin-top: 0; }}
h2 {{ font-size: 1.25em; border-bottom: 1px solid #bbb; padding-bottom: .2em; }}
h3 {{ font-size: 1.08em; }}
p, ul, ol {{ margin: .6em 0; }}
ul, ol {{ padding-left: 1.6em; }}
table {{ border-collapse: collapse; width: 100%; margin: .8em 0; font-size: .92em; }}
thead {{ display: table-header-group; }}
tr, figure, img {{ break-inside: avoid; }}
th, td {{ border: 1px solid #999; padding: .35em .6em; text-align: left;
  vertical-align: top; }}
th {{ background: #eceff3; }}
.num {{ text-align: right; white-space: nowrap; }}
.plain {{ white-space: pre-wrap; }}
pre {{ background: #f4f4f4; padding: .7em 1em; white-space: pre-wrap; }}
code {{ font-family: {MONO}; font-size: .92em; }}
blockquote {{ margin: .8em 0; padding-left: 1em; border-left: 3px solid #bbb; }}
img {{ max-width: 100%; max-height: {h - 60}mm; }}
figure {{ margin: 1em 0; text-align: center; }}
figcaption {{ font-size: .9em; color: #444; }}
a {{ color: #1a4f8b; }}
"""
    # 紙からはみ出す表だけ、文字を 6pt まで小さくする
    shrink = """
document.querySelectorAll('table').forEach(t => {
  let s = parseFloat(getComputedStyle(t).fontSize);
  while (t.scrollWidth > t.parentElement.clientWidth + 1 && s > 8) {
    s -= 0.5; t.style.fontSize = s + 'px';
  }
});"""
    # 文書の中に紛れ込んだプログラムは動かさない
    policy = (
        "default-src 'none'; img-src file: data: https:; "
        f"style-src 'unsafe-inline'; script-src 'nonce-{nonce}'"
    )
    body = "".join(f"<section>{s}</section>" for s in sections)
    return (
        '<!doctype html><html lang="ja"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        f"<title>{html.escape(title)}</title><style>{css}</style></head>"
        f'<body>{body}<script nonce="{nonce}">{shrink}</script></body></html>'
    )


def print_pdf(browser: str, page: str, out: Path) -> None:
    tmp = tempfile.mkdtemp()
    try:
        source, made = Path(tmp) / "page.html", Path(tmp) / "out.pdf"
        source.write_text(page, encoding="utf-8")
        command = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            f"--user-data-dir={Path(tmp) / 'profile'}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={made}",
            source.as_uri(),
        ]
        try:
            result = subprocess.run(command, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            stop("ブラウザが 2 分たっても終わりませんでした。もう一度試してください。")
        # Windows では、書き終わる前にコマンドだけ先に終わることがある
        limit = time.time() + 20
        while time.time() < limit and not complete(made):
            time.sleep(0.3)
        if not complete(made):
            detail = result.stderr.decode("utf-8", "replace")[-600:]
            stop(f"PDF を作れませんでした（{Path(browser).name}）。\n{detail}")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, out)
    finally:
        # Windows では、ブラウザが終わった直後に消せないことがある
        shutil.rmtree(tmp, ignore_errors=True)


def complete(path: Path) -> bool:
    return path.is_file() and b"%%EOF" in path.read_bytes()[-1024:]


def main() -> int:
    p = argparse.ArgumentParser(description="文書や表を PDF にする")
    p.add_argument("inputs", nargs="+", type=Path, help=".md .txt .csv .tsv（複数可）")
    p.add_argument("-o", "--output", type=Path, help="省略すると、元と同じ場所・同じ名前")
    p.add_argument("--overwrite", action="store_true", help="同じ名前の PDF を置き換える")
    p.add_argument("--paper", choices=PAPER, default="A4")
    way = p.add_mutually_exclusive_group()
    way.add_argument("--landscape", action="store_true", help="横向き")
    way.add_argument("--portrait", action="store_true", help="縦向き")
    p.add_argument("--font-size", type=float, default=10.5, help="文字の大きさ（pt）")
    p.add_argument("--no-heading", action="store_true", help="表の上に名前を出さない")
    p.add_argument("--encoding", help="文字の種類（ふつうは自動）")
    p.add_argument("--browser", help="使うブラウザの場所（ふつうは自動）")
    args = p.parse_args()

    paths = [i.expanduser().resolve() for i in args.inputs]
    for path in paths:
        if not path.is_file():
            stop(f"ファイルがありません: {path}")
        if path.suffix.lower() not in TEXT_SUFFIXES | TABLE_SUFFIXES:
            stop(f"この種類は扱えません: {path.name}")
    out = (args.output or paths[0].with_suffix(".pdf")).expanduser().resolve()
    if out.suffix.lower() != ".pdf":
        stop("出力の名前は .pdf で終わるようにしてください。")
    if out.exists() and not args.overwrite:
        stop(f"同じ名前の PDF があります: {out}")

    browser = find_browser(args.browser)
    sections, widest = [], 0
    for path in paths:
        if path.suffix.lower() in TABLE_SUFFIXES:
            section = table_html(path, args.encoding, not args.no_heading)
            widest = max(widest, section.split("</tr>", 1)[0].count("<th"))
        else:
            section = document_html(path, args.encoding)
        sections.append(section)
    landscape = args.landscape or (widest > 6 and not args.portrait)
    print_pdf(browser, page_html(sections, args, out.stem, landscape), out)
    print(f"できました: {out}（{out.stat().st_size:,} バイト）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
