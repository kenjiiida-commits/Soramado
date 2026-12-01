"""星座絵のデータを作る（開発用）。

Stellarium の skycultures/modern（星座絵：Johan Meuris ほか Stellarium's team、Free Art License 1.3／
位置合わせのデータ：CC BY-SA 4.0）から、絵（PNG）と、絵のどの点がどの星か（3つの目じるしの星）を取り出す。

    python3 tools/make_conart.py stellarium/skycultures/modern
"""
import json
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1])
dst = Path(__file__).resolve().parents[1] / "soramado" / "data" / "conart"
dst.mkdir(parents=True, exist_ok=True)
idx = json.load(open(src / "index.json", encoding="utf-8"))
out = {}
for c in idx["constellations"]:
    img = c.get("image")
    if not img:
        continue
    cid = c["id"].split()[-1]
    name = Path(img["file"]).name
    shutil.copy(src / img["file"], dst / name)
    out.setdefault(cid, []).append({"file": name, "size": img["size"],
                                    "anchors": [[a["pos"][0], a["pos"][1], a["hip"]] for a in img["anchors"]]})
json.dump({"note": "Constellation art: Stellarium's team (Johan Meuris et al.), Free Art License 1.3. "
                   "Anchor data: Stellarium, CC BY-SA 4.0.", "art": out},
          open(dst / "conart.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(out), "constellations")
