from petorch import pets


def _pet(root, name, complete=True):
    d = root / name
    d.mkdir()
    (d / "pet_request.json").write_text("{}")
    if complete:
        (d / "spritesheet-extended.png").write_bytes(b"x")
    return d


def test_bundled_lists_only_complete_pet_folders(tmp_path, monkeypatch):
    _pet(tmp_path, "b")
    _pet(tmp_path, "a")
    _pet(tmp_path, "half", complete=False)
    monkeypatch.setattr(pets, "PETS_DIR", tmp_path)
    assert pets.bundled() == ["a", "b"]


def test_bundled_empty_when_dir_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(pets, "PETS_DIR", tmp_path / "nope")
    assert pets.bundled() == []


def test_paths_extras_none_when_missing(tmp_path, monkeypatch):
    d = _pet(tmp_path, "p")
    monkeypatch.setattr(pets, "PETS_DIR", tmp_path)
    meta, sheet, em, es = pets.paths("p")
    assert (meta, sheet) == (d / "pet_request.json", d / "spritesheet-extended.png")
    assert em is None and es is None
    (d / "extra_request.json").write_text("{}")
    (d / "spritesheet-extra.png").write_bytes(b"x")
    assert pets.paths("p")[2:] == (d / "extra_request.json", d / "spritesheet-extra.png")
