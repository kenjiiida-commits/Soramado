"""3D都市モデル（PLATEAU）の読み込み。"""
import io

import numpy as np

from soramado import plateau as P

GML = b"""<?xml version="1.0" encoding="UTF-8"?>
<core:CityModel xmlns:core="http://www.opengis.net/citygml/2.0" xmlns:bldg="http://www.opengis.net/citygml/building/2.0" xmlns:gml="http://www.opengis.net/gml">
<core:cityObjectMember><bldg:Building gml:id="b1"><bldg:usage codeSpace="x">402</bldg:usage><bldg:measuredHeight uom="m">30.0</bldg:measuredHeight>
<bldg:lod1Solid><gml:Solid srsDimension="3"><gml:exterior><gml:CompositeSurface>
<gml:surfaceMember><gml:Polygon><gml:exterior><gml:LinearRing><gml:posList>34.6 135.5 10 34.6001 135.5 10 34.6001 135.5001 10 34.6 135.5001 10 34.6 135.5 10</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></gml:surfaceMember>
<gml:surfaceMember><gml:Polygon><gml:exterior><gml:LinearRing><gml:posList>34.6 135.5 40 34.6 135.5001 40 34.6001 135.5001 40 34.6001 135.5 40 34.6 135.5 40</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></gml:surfaceMember>
</gml:CompositeSurface></gml:exterior></gml:Solid></bldg:lod1Solid></bldg:Building></core:cityObjectMember>
</core:CityModel>"""


def test_mesh_codes():
    assert P.mesh3(35.6812, 139.7671) == "53394611"          # 東京駅
    lat, lon = P.mesh3_center("53394611")
    assert P.mesh3(lat, lon) == "53394611"
    near = P.meshes_around(35.6812, 139.7671, 1.5)
    assert near[0] == "53394611" and 9 <= len(near) <= 30


def test_parse_and_build():
    b = P.parse_citygml(io.BytesIO(GML))
    assert len(b) == 1
    ring, z0, z1, use = b[0]
    assert len(ring) == 4 and z0 == 10 and z1 == 40 and use == 2          # 402 商業施設
    v = P.build_vertices(b, 34.6, 135.5)
    assert v.shape == (4 * 6 + 2 * 3, P.STRIDE)
    roof = v[v[:, 3] < -50]
    assert len(roof) == 6 and np.allclose(roof[:, 6], 30.0)
    assert np.all(np.floor(v[:, 5]) == 2)                                   # 用途のなかまは整数部分に


def test_catalog_latest_year():
    data = {"cities": [
        {"cityCode": "27100", "year": 2022, "files": {"bldg": [{"code": "51357471", "url": "http://a/old.gml"}]}},
        {"cityCode": "27100", "year": 2024, "files": {"bldg": [{"code": "51357471", "url": "http://a/new.gml"}]}},
        {"cityCode": "27140", "year": 2023, "files": {"bldg": [{"code": "51357471", "url": "http://b/x.gml"}]}},
    ]}
    cat = P.parse_catalog(data)
    urls = sorted(u for _f, u in cat["51357471"])
    assert urls == ["http://a/new.gml", "http://b/x.gml"]


def test_simplify_keeps_corners():
    sq = np.array([[0, 0], [10, 0], [10, 0.1], [10, 10], [5, 10.2], [0, 10]], float)
    assert list(P.simplify(sq, 0.6)) == [0, 1, 3, 5]
