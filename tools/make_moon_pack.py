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
    "Phobos_": "phobos", "Deimos_": "deimos", "Titan_": "titan", "Triton_": "triton", "Miranda_": "miranda",
    "Ariel_": "ariel", "Umbriel_": "umbriel", "Titania_": "titania", "Oberon_": "oberon", "Ceres_": "ceres",
}
# 左端が経度0度（真ん中が180度）の地図。左端が -180度 になるように半分ずらす
SHIFT_180 = {"titan", "ceres"}
# 探査機が写せなかった所（地図では真っ黒）がある衛星。まわりの明るさで、なだらかに埋める
FILL_GAPS = {"triton", "miranda", "ariel", "umbriel", "titania", "oberon", "ceres", "phobos"}
W, H = 2048, 1024
# 写真の平均の明るさ（地図はどれも同じくらいの明るさにそろえてあるので、本物の白さ・黒さに直す）
BRIGHT = {"enceladus": 0.93, "tethys": 0.82, "europa": 0.80, "dione": 0.72, "rhea": 0.70, "mimas": 0.68,
          "ganymede": 0.50, "callisto": 0.30, "iapetus": 0.42,
          # 本当はもっと暗いもの（フォボス・ダイモス・ケレス）も、画面で見えるくらいに
          "phobos": 0.30, "deimos": 0.36, "ceres": 0.34, "miranda": 0.55, "ariel": 0.60, "umbriel": 0.32,
          "titania": 0.50, "oberon": 0.44, "triton": 0.60}


def key_of(name: str):
    for head, key in SOURCES.items():
        if name.startswith(head):
            return key
    return None


def _blur(a: np.ndarray, r: int) -> np.ndarray:
    """横（ぐるっとつながる）と縦の箱型ぼかしを2回（ガウスぼかしに近い）。"""
    for _ in range(2):
        k = 2 * r + 1
        c = np.cumsum(np.concatenate([a[:, -r - 1:], a, a[:, :r]], axis=1), axis=1)
        a = (c[:, k:] - c[:, :-k]) / k
        a = np.pad(a, ((r, r), (0, 0)), mode="edge")
        c = np.cumsum(np.pad(a, ((1, 0), (0, 0))), axis=0)
        a = (c[k:] - c[:-k]) / k
    return a


def gap_mask(im: Image.Image) -> np.ndarray:
    """探査機が写せなかった所（真っ黒）。ふちの黒い線も含める。"""
    a = np.asarray(im, np.float64)
    gray = a if a.ndim == 2 else a.mean(axis=2)
    return _blur((gray >= 6).astype(np.float64), 2) < 0.999


def fill_gaps(rgb: np.ndarray, hole: np.ndarray) -> np.ndarray:
    """写っていない所を、写っている所の平均の色に、うすい模様をつけたなだらかな地面で埋める。境目はぼかす。"""
    keep = ~hole
    mean = rgb[keep].mean(axis=0)
    rng = np.random.default_rng(7)
    nz = _blur(rng.standard_normal(hole.shape), 10)
    nz = nz / max(nz.std(), 1e-9)
    fill = mean[None, None, :] * (1.0 + 0.05 * nz[..., None])
    alpha = np.clip(_blur(keep.astype(np.float64), 10) * 2.0 - 1.0, 0.0, 1.0) * keep
    return rgb * alpha[..., None] + fill * (1.0 - alpha[..., None])


def titan_haze(im: Image.Image) -> Image.Image:
    """タイタン：宇宙からは、オレンジ色のもやの下に地面がうっすら見えるくらい。"""
    g = np.asarray(im.convert("L"), np.float64) / 255.0
    g = (g - g.mean()) / max(g.std(), 1e-6)
    haze = np.array([0.86, 0.58, 0.22])
    rgb = haze[None, None, :] * (1.0 + 0.10 * g[..., None])
    return Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGB")


def convert(path: Path) -> Image.Image:
    from soramado.bodies import BY_KEY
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
    if key in SHIFT_180:
        a = np.asarray(im)
        im = Image.fromarray(np.roll(a, W // 2, axis=1))
    hole = gap_mask(im) if key in FILL_GAPS else None
    if key == "titan":
        return titan_haze(im)
    valid = (~hole) if hole is not None else np.ones((H, W), bool)
    if im.mode == "L":
        g = np.asarray(im, np.float64) / 255.0
        if key == "iapetus":
            g = g ** 2.2                        # 進む側の真っ黒な面と、後ろ側の白い面のちがいを強く
        if key in BRIGHT:
            g = np.clip(g * BRIGHT[key] / max(g[valid].mean(), 1e-6), 0, 1)
        c = np.array(BY_KEY[key].color, float)
        c = c / c.max()
        tint = 0.75 + 0.25 * c                  # 色は薄く（白黒の写真の明るさを生かす）
        rgb = g[..., None] * tint[None, None, :]
    else:
        rgb = np.asarray(im.convert("RGB"), np.float64) / 255.0
        if key in BRIGHT:
            rgb = np.clip(rgb * BRIGHT[key] / max(rgb[valid].mean(), 1e-6), 0, 1)
    if hole is not None:
        rgb = fill_gaps(rgb, hole)
    return Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8), "RGB")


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
