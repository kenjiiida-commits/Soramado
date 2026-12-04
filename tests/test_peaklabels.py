"""地平線の山の名前（TOPOMIRU から受け取る山頂）と、起動のときの指定。"""
import json

import numpy as np

from soramado import peaklabels as pl


class _Ridge:
    """北緯35.05度に高さ1000mの壁がある、試験用の地形。"""
    def uv(self, lat, lon):
        return np.full(np.shape(lat), 0.5), np.full(np.shape(lon), 0.5)

    def sample_m(self, lat, lon):
        return np.where(np.abs(np.asarray(lat, float) - 35.05) < 0.01, 1000.0, 0.0)


PEAKS = [{"name": "北の山", "lat": 35.2, "lon": 135.0, "ele": 1200},
         {"name": "東の山", "lat": 35.0, "lon": 135.3, "ele": 800},
         {"name": "遠すぎる山", "lat": 38.0, "lon": 135.0, "ele": 3000}]


def test_visible_without_terrain():
    vis = pl.visible(PEAKS, 35.0, 135.0, 0.0015)
    names = [v[2] for v in vis]
    assert names == ["北の山", "東の山"]              # 高い順・150km より遠い山は出さない
    az, alt = vis[1][0], vis[1][1]
    assert abs(az - 90) < 0.5 and 1.0 < alt < 2.0       # 東に、少し見上げる


def test_hidden_behind_ridge():
    vis = pl.visible(PEAKS, 35.0, 135.0, 0.0015, (_Ridge(),))
    assert [v[2] for v in vis] == ["東の山"]


def test_load(tmp_path):
    f = tmp_path / "peaks.json"
    f.write_text(json.dumps({"peaks": PEAKS + [{"name": "", "lat": 1, "lon": 1}, {"lat": "x"}]},
                            ensure_ascii=False), encoding="utf-8")
    assert [p["name"] for p in pl.load(f)] == ["北の山", "東の山", "遠すぎる山"]


def test_parse_launch():
    from soramado.app import parse_launch
    o = parse_launch(["--place", "金剛山", "--lat", "34.419", "--lon=135.674", "--peaks", "a.json", "-x"])
    assert o == {"place": "金剛山", "lat": 34.419, "lon": 135.674, "peaks": "a.json"}
    assert "lat" not in parse_launch(["--lat", "999", "--lon", "1"])
