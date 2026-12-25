"""starter-pack/ と guide.html から starter-pack.zip を作り、index.html の容量の表示を合わせる。

使い方: uv run python build.py（公開する前に毎回実行する）
"""

import base64
import re
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACK = ROOT / "starter-pack"
OUT = ROOT / "starter-pack.zip"

version = datetime.now().strftime("%Y-%m-%d %H:%M") + "\n"
page = (ROOT / "guide.html").read_text(encoding="utf-8")


def inline(m: re.Match) -> str:
    """1 つのファイルだけで開けるよう、画像をページの中に入れる。"""
    data = base64.b64encode((ROOT / m[1]).read_bytes()).decode()
    return f'src="data:image/png;base64,{data}"'


page = re.sub(r'src="(guide-images/[\w-]+\.png)"', inline, page)
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(PACK.rglob("*")):
        name = f.relative_to(ROOT).as_posix()
        # 作業中にできる一時ファイル（.DS_Store、tmp/ など）を配らない
        skip = any(p.startswith(".") or p in ("tmp", "__pycache__") for p in Path(name).parts)
        if f.is_file() and not skip:
            assert name.isascii(), f"名前が英数字ではありません: {name}"
            z.write(f, name)
    # version.txt は、いくつもダウンロードされたときに一番新しいものを選ぶため
    for name, text in (("guide.html", page), ("version.txt", version)):
        z.writestr(f"starter-pack/{name}", text)
kb = round(OUT.stat().st_size / 1024)
page_file = ROOT / "index.html"
site, n = re.subn(r"・約 \d+ KB", f"・約 {kb} KB", page_file.read_text(encoding="utf-8"))
assert n == 1
page_file.write_text(site, encoding="utf-8")
print(f"{OUT}（{kb} KB）")
