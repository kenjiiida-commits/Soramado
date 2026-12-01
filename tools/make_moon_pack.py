"""衛星の写真パックを作る（開発用）。

NASA・USGS の衛星の全球モザイク（単純円筒図法・東経が正・左端が経度-180度）を、
そらみ窓で使う 2048×1024 の JPEG（sat_<key>.jpg）に縮めて、zip にまとめる。

    python3 tools/make_moon_pack.py 元の地図のフォルダ 出力の zip

白黒の地図には、衛星のおおよその色を薄くつける（カラーの地図はそのまま）。
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# ファイル名の頭 → 衛星
SOURCES = {
    "Io_": "io", "Europa_": "europa", "gany": "ganymede", "Ganymede_": "ganymede", "Callisto_": "callisto",
    "Mimas_": "mimas", "Enceladus_": "enceladus", "Tethys_": "tethys", "Dione_": "dione", "Rhea_": "rhea",
    "Iapetus_": "iapetus",
}
W, H = 2048, 1024
# 写真の平均の明るさ（地図はどれも同じくらいの明るさにそろえてあるので、本物の白さ・黒さに直す）
BRIGHT = {"enceladus": 0.93, "tethys": 0.82, "europa": 0.80, "dione": 0.72, "rhea": 0.70, "mimas": 0.68,
          "ganymede": 0.50, "callisto": 0.30, "iapetus": 0.42}


def key_of(name: str):
    for head, key in SOURCES.items():
        if name.startswith(head):
            return key
    return None


def convert(path: Path) -> Image.Image:
    from soramado.satellites import BY_KEY
    key = key_of(path.name)
    im = Image.open(path)
    k = max(1, min(im.size[0] // (W * 2), im.size[1] // (H * 2)))
    if k > 1 and im.mode in ("L", "RGB"):
        im = im.reduce(k)                       # まず粗く縮めて、メモリを使いすぎないように
    if im.mode not in ("L", "RGB"):
        a = np.asarray(im, np.float64)
        lo, hi = np.percentile(a[a > 0], (0.5, 99.5)) if (a > 0).any() else (0, 1)
        im = Image.fromarray(np.clip((a - lo) / max(hi - lo, 1e-9) * 255, 0, 255).astype(np.uint8))
    im = im.resize((W, H), Image.LANCZOS)
    if im.mode == "L":
        g = np.asarray(im, np.float64) / 255.0
        if key == "iapetus":
            g = g ** 2.2                        # 進む側の真っ黒な面と、後ろ側の白い面のちがいを強く
        if key in BRIGHT:
            g = np.clip(g * BRIGHT[key] / max(g.mean(), 1e-6), 0, 1)
        c = np.array(BY_KEY[key].color, float)
        c = c / c.max()
        tint = 0.75 + 0.25 * c                  # 色は薄く（白黒の写真の明るさを生かす）
        rgb = g[..., None] * tint[None, None, :]
        im = Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGB")
    return im


def main(src, out):
    src, out = Path(src), Path(out)
    tmp = out.parent / "moon_pack_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    made = []
    for p in sorted(src.iterdir()):
        key = key_of(p.name)
        if key is None or p.suffix.lower() not in (".tif", ".tiff", ".jpg", ".png"):
            continue
        try:
            im = convert(p)
        except Exception as exc:          # 壊れたファイル・画像でないファイルは飛ばす
            print("skip", p.name, exc)
            continue
        dst = tmp / f"sat_{key}.jpg"
        im.save(dst, quality=88, optimize=True)
        made.append(dst)
        print(key, p.name, "->", dst.name, dst.stat().st_size // 1024, "KB")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for f in made:
            z.write(f, f.name)
    print("pack", out, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(*sys.argv[1:3])
