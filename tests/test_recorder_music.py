from soramado import recorder as r


def test_music_filter_segments():
    files, vfiles, g = r.music_filter([(0.0, "a.mp3"), (5.0, "b.ogg"), (8.0, None)], 10.0)
    assert files == ["a.mp3", "b.ogg"] and vfiles == []
    assert "amix=inputs=2" in g and "adelay=5000" in g and "atrim=0:5.000" in g and "atrim=0:3.000" in g


def test_music_filter_none():
    assert r.music_filter([(0.0, None)], 5.0) == ([], [], "")
    files, _v, g = r.music_filter([(0.0, "a.mp3")], 6.0)
    assert files == ["a.mp3"] and "afade=t=out:st=3.000:d=3.000" in g and "amix" not in g


def test_voices_duck_music():
    files, vfiles, g = r.music_filter([(0.0, "a.mp3")], 10.0, voices=[(1.0, "v1.wav"), (4.0, "v2.wav")])
    assert vfiles == ["v1.wav", "v2.wav"] and "sidechaincompress" in g and "[2:a]" in g and "adelay=4000" in g
    _f, vfiles, g = r.music_filter([], 10.0, voices=[(1.0, "v1.wav")])
    assert vfiles == ["v1.wav"] and "[1:a]" in g and "sidechain" not in g


def test_end_plan_snaps_to_song_end():
    # 118秒の曲を5回 = 590秒。動画 590.8秒 → 590秒でピタッと止め、あとは無音
    assert r.end_plan(590.8, 118.0) == (590.0, 0.0)
    # 動画 589.5秒（少し短い）→ 最後まで鳴らし、0.2秒だけでつなぐ
    assert r.end_plan(589.5, 118.0) == (589.5, 0.2)
    # 半端（5回目の途中）→ 3秒のフェードアウト
    assert r.end_plan(560.0, 118.0) == (560.0, 3.0)
    # 長さがわからないときは、これまでどおりフェード
    assert r.end_plan(590.0, None) == (590.0, 3.0)
    # 曲より短い動画（1回目の途中）はフェード
    assert r.end_plan(60.0, 118.0) == (60.0, 3.0)


def test_music_filter_uses_song_length():
    _f, _v, g = r.music_filter([(0.0, "a.mp3")], 590.8, lengths={"a.mp3": 118.0})
    assert "atrim=0:590.000" in g and "afade=t=out" not in g
    _f, _v, g = r.music_filter([(0.0, "a.mp3")], 560.0, lengths={"a.mp3": 118.0})
    assert "afade=t=out:st=557.000:d=3.000" in g


def test_chapters_from_telops():
    from soramado import recorder as r
    rows = [[0.4, "題／第1幕", None], [5, "早すぎる", None], [60, "第2幕", None], [60.5, "第2幕", None],
            [125, "第3幕", None], [355, "最後", None]]
    assert r.chapters_text(rows, 360) == "0:00 題 第1幕\n1:00 第2幕\n2:05 第3幕"
    assert r.chapters_text(rows[:2], 360) == ""
