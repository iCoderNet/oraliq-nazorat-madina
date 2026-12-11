def test_username(directory):
    assert [e.key for e in directory.resolve_one("@dilnoza_k")] == ["karimova_d"]


def test_name_with_suffix_and_honorific(directory):
    assert [e.key for e in directory.resolve_one("Dilnoza opaga")] == ["karimova_d"]
    assert [e.key for e in directory.resolve_one("Boburga")] == ["rahimov_b"]


def test_cyrillic(directory):
    assert [e.key for e in directory.resolve_one("Алишер")] == ["aliyev_a"]


def test_group(directory):
    res = directory.resolve(["dasturlash bo'limi"])
    assert res.ok
    assert {e.key for e in res.employees} == {"aliyev_a", "rahimov_b"}


def test_ambiguous_surname(directory):
    res = directory.resolve(["Aliyev"])
    assert not res.ok
    assert "Aliyev" in res.ambiguous
    assert len(res.ambiguous["Aliyev"]) == 2


def test_unknown(directory):
    res = directory.resolve(["Jasur"])
    assert res.unknown == ["Jasur"]
