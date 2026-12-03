import json
from datetime import date

import pytest

from dnfi import pipeline
from dnfi.collect.jobs import fetch_job_units
from dnfi.config import Settings
from dnfi.pipeline import run
from tests.fakes import FakeFameAPI, person

D = date(2026, 12, 3)
TRUE_AWAKEN = "37495b941da3b1661bc900e68ef3b2c6"


def fake_api():
    us = fetch_job_units(FakeFameAPI([]))
    wm = next(u for u in us if u.grow_name == "웨펀마스터")
    cru = next(u for u in us if u.job_name == "프리스트(여)" and u.grow_name == "크루세이더")
    pop = [person(i, 20000 + i * 300, wm.job_id, TRUE_AWAKEN) for i in range(60)]
    pop += [person(100 + i, 21000 + i * 300, cru.job_id, TRUE_AWAKEN, is_buff=True) for i in range(40)]
    return FakeFameAPI(pop)


def settings(**kw):
    return Settings(neople_api_key="NEOKEY123", anthropic_api_key="ANTKEY456", workers=2,
                    equip_per_segment=5, min_n=2, **kw)


def test_run_writes_public_and_index(tmp_path):
    meta = run(D, ["collect", "analyze"], settings(), root=tmp_path, client=fake_api())
    day = tmp_path / "public" / "data" / "2026-12-03"
    bal = json.loads((day / "balance.json").read_text(encoding="utf-8"))
    assert bal["population"]["total"] == 100 and bal["population"]["buffer"] == 40
    m = json.loads((day / "meta.json").read_text(encoding="utf-8"))
    assert m["calls_by_stage"]["census"] > 0 and m["calls_by_stage"]["equipment"] > 0
    assert set(m["seconds_by_stage"]) == {"collect", "analyze"}
    idx = json.loads((tmp_path / "public" / "data" / "index.json").read_text(encoding="utf-8"))
    assert idx[0]["date"] == "2026-12-03" and {"balance.json", "meta.json"} <= set(idx[0]["files"])
    assert meta["date"] == "2026-12-03"
    assert not (tmp_path / ".stage").exists() or not any((tmp_path / ".stage").iterdir())


def test_failure_leaves_public_untouched(tmp_path, monkeypatch):
    def boom(ctx):
        raise RuntimeError("분석 실패")
    monkeypatch.setitem(pipeline.STAGES, "analyze", boom)
    with pytest.raises(RuntimeError):
        run(D, ["collect", "analyze"], settings(), root=tmp_path, client=fake_api())
    assert not (tmp_path / "public" / "data" / "2026-12-03").exists()
    assert not (tmp_path / "public" / "data" / "index.json").exists()


def test_purge_raw_always(tmp_path, monkeypatch):
    def boom(ctx):
        raise RuntimeError("분석 실패")
    monkeypatch.setitem(pipeline.STAGES, "analyze", boom)
    with pytest.raises(RuntimeError):
        run(D, ["collect", "analyze"], settings(), root=tmp_path, client=fake_api(), purge_raw=True)
    assert not (tmp_path / "data" / "raw" / "2026-12-03").exists()


def test_meta_has_no_secrets(tmp_path):
    run(D, ["collect", "analyze"], settings(), root=tmp_path, client=fake_api())
    text = (tmp_path / "public" / "data" / "2026-12-03" / "meta.json").read_text(encoding="utf-8")
    assert "NEOKEY123" not in text and "ANTKEY456" not in text


def test_unknown_stage_rejected(tmp_path):
    with pytest.raises(ValueError):
        run(D, ["collect", "없는단계"], settings(), root=tmp_path, client=fake_api())
    assert not (tmp_path / "data").exists()


def test_rerun_analyze_keeps_collect_meta(tmp_path):
    api = fake_api()
    run(D, ["collect", "analyze"], settings(), root=tmp_path, client=api)
    run(D, ["analyze"], settings(), root=tmp_path, client=api)
    m = json.loads((tmp_path / "public" / "data" / "2026-12-03" / "meta.json").read_text(encoding="utf-8"))
    assert "collect" in m["seconds_by_stage"] and m["calls_by_stage"]["census"] > 0
    idx = json.loads((tmp_path / "public" / "data" / "index.json").read_text(encoding="utf-8"))
    assert [e["date"] for e in idx] == ["2026-12-03"]


def test_character_named_like_a_job_does_not_block(tmp_path):
    # 12-03 첫 실행: 전직 이름과 같은 캐릭터명 때문에 공개가 막혔다
    api = fake_api()
    api.population[0]["name"] = "웨펀마스터"
    api.population[1]["name"] = "영원히 이어지는 황금향 세트"
    api.population[2]["name"] = "복귀"
    api.population[3]["name"] = "계속 활동"
    run(D, ["collect", "analyze"], settings(), root=tmp_path, client=api)
    assert (tmp_path / "public" / "data" / "2026-12-03" / "balance.json").exists()


def test_run_writes_journey_participation(tmp_path):
    run(D, ["collect", "analyze"], settings(), root=tmp_path, client=fake_api())
    j = json.loads((tmp_path / "public" / "data" / "2026-12-03" / "journey.json").read_text(encoding="utf-8"))
    assert j["date"] == "2026-12-03"
    assert [b["band10"] for b in j["participation"]["bands"]] == list(range(10))
    assert set(j["participation"]["by_role"]) == {"dealer", "buffer"}


def test_run_writes_rest_return(tmp_path):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "updates.yaml").write_text(
        "- date: 2026-11-04\n  name: 업데이트\n  source: https://example.com/u\n", encoding="utf-8")
    run(D, ["collect", "analyze"], settings(), root=tmp_path, client=fake_api())
    j = json.loads((tmp_path / "public" / "data" / "2026-12-03" / "journey.json").read_text(encoding="utf-8"))
    rr = j["rest_return"]
    assert {"eligible", "excluded_low_activity", "returns", "after_return", "status", "weekly_returns"} <= set(rr)
    assert rr["updates"] == [{"date": "2026-11-04", "name": "업데이트", "source": "https://example.com/u"}]


def _report(tmp_path):
    return json.loads((tmp_path / "public" / "data" / "2026-12-03" / "report.json").read_text(encoding="utf-8"))


def test_report_stage_writes_report(tmp_path):
    meta = run(D, ["collect", "analyze", "report"], settings(), root=tmp_path, client=fake_api(),
               llm=lambda s, u: "오늘 리포트")
    rep = _report(tmp_path)
    assert rep["markdown"] == "오늘 리포트" and rep["verified"] and not rep["skipped"]
    assert rep["model"] == settings().llm_model
    assert meta["report"] == {"skipped": False, "verified": True, "problems": 0}


def test_report_without_key_skips_and_rest_published(tmp_path):
    from dataclasses import replace
    run(D, ["collect", "analyze", "report"], replace(settings(), anthropic_api_key=None), root=tmp_path,
        client=fake_api())
    day = tmp_path / "public" / "data" / "2026-12-03"
    assert _report(tmp_path)["skipped"] is True
    assert {"balance.json", "journey.json", "meta.json", "report.json"} <= {f.name for f in day.iterdir()}


def test_report_uses_week_ago_when_present(tmp_path):
    api = fake_api()
    run(date(2026, 11, 26), ["collect", "analyze"], settings(), root=tmp_path, client=api)
    seen = {}

    def llm(system, user):
        seen["user"] = user
        return "리포트"

    run(D, ["collect", "analyze", "report"], settings(), root=tmp_path, client=api, llm=llm)
    assert '"prev_date": "2026-11-26"' in seen["user"]


def test_report_only_rerun_reads_published(tmp_path):
    api = fake_api()
    run(D, ["collect", "analyze"], settings(), root=tmp_path, client=api)
    run(D, ["report"], settings(), root=tmp_path, client=api, llm=lambda s, u: "다시")
    assert _report(tmp_path)["markdown"] == "다시"
    assert (tmp_path / "public" / "data" / "2026-12-03" / "balance.json").exists()
