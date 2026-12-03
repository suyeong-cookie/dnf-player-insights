from dnfi.collect.jobs import BUFFER_CAPABLE, fetch_job_units
from tests.fakes import FakeFameAPI

TRUE_AWAKEN = "37495b941da3b1661bc900e68ef3b2c6"  # 眞 웨펀마스터·眞 크루세이더 공통 코드(12-03 실측)


def units():
    return fetch_job_units(FakeFameAPI([]))


def test_fetch_job_units_from_fixture():
    us = units()
    assert len(us) == 71
    wm = next(u for u in us if u.job_name == "귀검사(남)" and u.grow_name == "웨펀마스터")
    assert TRUE_AWAKEN in wm.chain_ids
    assert wm.grow_id in wm.chain_ids
    assert not wm.buffer_capable


def test_unit_key_disambiguates_same_grow_id():
    us = units()
    wm = next(u for u in us if u.grow_name == "웨펀마스터")
    cru = next(u for u in us if u.job_name == "프리스트(여)" and u.grow_name == "크루세이더")
    assert TRUE_AWAKEN in wm.chain_ids and TRUE_AWAKEN in cru.chain_ids
    assert wm.unit_key != cru.unit_key
    assert cru.buffer_capable
    assert BUFFER_CAPABLE == {"크루세이더", "패러메딕", "뮤즈", "인챈트리스"}
