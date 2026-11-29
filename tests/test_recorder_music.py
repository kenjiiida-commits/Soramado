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
