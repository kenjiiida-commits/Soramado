"""衛星の写真パック：探査機（ボイジャー・ガリレオ・カッシーニ・マーズ・エクスプレス・ドーンなど）の写真をつないだ全球地図。

v2 で、フォボス・ダイモス・タイタン・トリトン・天王星の5つの衛星・ケレスを足した。

元は NASA / JPL / USGS などが公開している全球モザイク（パブリックドメイン）。
そらみ窓用に 2048×1024 に縮めたもの（sat_<key>.jpg）を zip にまとめて、
そらみ窓の GitHub リリースに置いてある。ダウンロードすると、惑星の画像と同じフォルダに入る。
"""

from __future__ import annotations

import io
import threading
import urllib.request
import zipfile

from .textures import texture_dir

URL = "https://github.com/kenjiiida-commits/Soramado/releases/download/moons-v2/soramado_moons.zip"
CREDIT = ("衛星の写真：NASA / JPL-Caltech / Space Science Institute / USGS Astrogeology / ESA / DLR / FU Berlin / "
          "UCLA / MPS / IDA（ボイジャー・ガリレオ・カッシーニ・マーズ・エクスプレス・ヴァイキング・ドーンの写真をつないだ全球モザイク）")
CREDIT_EN = ("Moon maps: NASA / JPL-Caltech / Space Science Institute / USGS Astrogeology / ESA / DLR / FU Berlin / "
             "UCLA / MPS / IDA (Voyager, Galileo, Cassini, Mars Express, Viking and Dawn global mosaics)")
SIZE_MB = 9


def filename(key: str) -> str:
    return f"sat_{key}.jpg"


def installed() -> list[str]:
    d = texture_dir()
    return sorted(p.stem[4:] for p in d.glob("sat_*.jpg")) if d.is_dir() else []


class MoonDownloader:
    """別スレッドで zip を落として、中の sat_*.jpg を取り出す。画面には触らない。"""

    def __init__(self, url: str = URL):
        self.url = url
        self.bytes = 0
        self.total_bytes = 0
        self.done = False
        self.ok = False
        self.got: list[str] = []
        self.message = ""
        self._cancel = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def cancel(self):
        self._cancel.set()

    def _run(self):
        try:
            req = urllib.request.Request(self.url, headers={"User-Agent": "Soramado (space simulator)"})
            buf = io.BytesIO()
            with urllib.request.urlopen(req, timeout=60) as res:
                self.total_bytes = int(res.headers.get("Content-Length") or 0)
                while True:
                    if self._cancel.is_set():
                        self.message = "キャンセルしました"
                        return
                    chunk = res.read(65536)
                    if not chunk:
                        break
                    buf.write(chunk)
                    self.bytes += len(chunk)
            self.got = extract(buf.getvalue())
            self.ok = bool(self.got)
            if not self.ok:
                self.message = "パックの中に衛星の写真がありませんでした"
        except Exception as exc:          # ネットにつながらない・壊れた zip など
            self.message = str(exc)
        finally:
            self.done = True


def extract(data: bytes) -> list[str]:
    """zip の中の sat_<key>.jpg を、画像のフォルダに書き出す。書いた衛星の並び。"""
    d = texture_dir()
    d.mkdir(parents=True, exist_ok=True)
    got = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            base = name.rsplit("/", 1)[-1]
            if not (base.startswith("sat_") and base.endswith(".jpg")) or "/" in base or ".." in base:
                continue
            tmp = d / (base + ".part")
            tmp.write_bytes(z.read(name))
            tmp.replace(d / base)
            got.append(base[4:-4])
    return sorted(got)
