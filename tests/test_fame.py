import random

from dnfi.collect.fame import census_all, census_unit
from dnfi.collect.jobs import fetch_job_units
from tests.fakes import FakeFameAPI, person

TRUE_AWAKEN = "37495b941da3b1661bc900e68ef3b2c6"


def pick(us, job, grow):
    return next(u for u in us if u.job_name == job and u.grow_name == grow)


def setup(pop):
    api = FakeFameAPI(pop)
    us = fetch_job_units(api)
    return api, us


def test_census_collects_everyone():
    rng = random.Random(1)
    api0, us = setup([])
    wm = pick(us, "귀검사(남)", "웨펀마스터")
    pop = [person(i, rng.randint(40000, 41000), wm.job_id, TRUE_AWAKEN) for i in range(3000)]
    pop += [person(3000 + i, rng.randint(0, 136000), wm.job_id, TRUE_AWAKEN) for i in range(2000)]
    api = FakeFameAPI(pop)
    res = census_unit(api, wm, None)
    ids = [r["character_id"] for r in res.rows]
    assert len(ids) == len(set(ids)) == 5000
    assert res.stuck_values == []
    assert res.calls == api.calls["census"]
    r0 = res.rows[0]
    assert r0["unit_key"] == wm.unit_key and r0["role"] == "dealer"
    assert set(r0) == {"server_id", "character_id", "character_name", "level", "unit_key",
                       "job_name", "grow_name", "fame", "role"}


def test_census_stuck_value_terminates():
    _, us = setup([])
    wm = pick(us, "귀검사(남)", "웨펀마스터")
    pop = [person(i, 50000, wm.job_id, TRUE_AWAKEN) for i in range(250)]
    pop += [person(250 + i, 30000 + i * 7, wm.job_id, TRUE_AWAKEN) for i in range(50)]
    api = FakeFameAPI(pop)
    res = census_unit(api, wm, None)
    assert res.stuck_values == [50000]
    assert sum(r["fame"] == 50000 for r in res.rows) >= 200
    assert sum(r["fame"] != 50000 for r in res.rows) == 50


def test_census_all_dedups_and_roles():
    _, us = setup([])
    wm = pick(us, "귀검사(남)", "웨펀마스터")
    cru = pick(us, "프리스트(여)", "크루세이더")
    pop = [person(i, 60000 + i, wm.job_id, TRUE_AWAKEN) for i in range(300)]
    pop += [person(1000 + i, 70000 + i, cru.job_id, TRUE_AWAKEN, is_buff=(i % 3 != 0)) for i in range(300)]
    api = FakeFameAPI(pop)
    df, stats = census_all(api, [wm, cru], workers=2)
    assert df["character_id"].is_unique
    assert len(df) == 600
    assert set(df.loc[df.unit_key == cru.unit_key, "role"]) == {"buffer", "dealer"}
    assert (df.loc[df.unit_key == cru.unit_key, "role"] == "buffer").sum() == 200
    assert set(df.loc[df.unit_key == wm.unit_key, "role"]) == {"dealer"}
    assert stats["rows"] == 600 and stats["units"] == 2
    assert stats["calls"] == api.calls["census"]
    assert stats["new_buffer_units"] == []


def test_new_buffer_unit_discovered():
    _, us = setup([])
    wm = pick(us, "귀검사(남)", "웨펀마스터")
    pop = [person(i, 50000 + i, wm.job_id, TRUE_AWAKEN, is_buff=(i < 10)) for i in range(100)]
    api = FakeFameAPI(pop)
    df, stats = census_all(api, [wm], workers=1)
    assert stats["new_buffer_units"] == [wm.unit_key]
    assert (df.role == "buffer").sum() == 10
