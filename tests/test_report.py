import copy
import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from dnfi.report.claude import make_claude_llm
from dnfi.report.generate import Report, generate_report
from dnfi.report.payload import build_payload, display_names
from dnfi.report.verify import BANNED, allowed_numbers, extract_numbers, verify_report


def job(job_name, grow_name, role, share, tsi, count=1000):
    return {"unit_key": f"{job_name}:{grow_name}", "job_name": job_name, "grow_name": grow_name, "role": role,
            "active_count": count, "share": share, "fame_p10": 20000, "fame_p50": 80000, "fame_p90": 120000,
            "top_share_index": tsi}


def band(b, raid):
    rates = {"any": 0.9, "legion": 0.5, "raid": raid, "high_item": 0.4}
    return {"band10": b, "n": 30, "insufficient": False, "d90": rates, "d30": dict(rates)}


def today_data(*, wm_share=0.0229, raid_top=0.85, returns30=12):
    balance = {
        "date": "2026-12-03",
        "population": {"total": 2479280, "dealer": 2014531, "buffer": 464749},
        "jobs": [job("귀검사(남)", "웨펀마스터", "dealer", wm_share, 1.43),
                 job("프리스트(여)", "크루세이더", "buffer", 0.031, 0.95),
                 job("프리스트(여)", "크루세이더", "dealer", 0.004, 0.61),
                 job("크리에이터", "자각1", "dealer", 0.0051, 0.72)],
        "segments": [],
        "gaps": {"reinforce_mean": [{"unit_key": "거너(여):레인저", "job_name": "거너(여)", "grow_name": "레인저",
                                     "role": "dealer", "top": 10.6617, "mid": 2.1933, "diff": 8.4684}]},
    }
    bands = [band(b, 0.1 * b) for b in range(9)] + [band(9, raid_top)]
    journey = {
        "date": "2026-12-03",
        "participation": {"bands": bands, "by_role": {}},
        "rest_return": {"eligible": 4000, "excluded_low_activity": 560,
                        "returns": {"14": 30, "30": returns30, "60": 5}, "returning_share": 0.125,
                        "after_return": [], "status": {"active_30d_share": 0.8, "no_record_30d_share": 0.2},
                        "weekly_returns": [{"week_start": "2026-11-23", "returns_per_1000": 1.5}],
                        "updates": [{"date": "2026-11-04", "name": "각인된 악몽", "source": "https://example.com"}]},
    }
    return {"balance": balance, "journey": journey}


def prev_data():
    p = today_data(wm_share=0.0200, raid_top=0.80, returns30=9)
    p["balance"]["date"] = p["journey"]["date"] = "2026-11-26"
    return p


def leaves(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from leaves(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from leaves(v)
    else:
        yield obj


# --- 숫자 뽑기·허용 목록 ---

def test_extract_numbers_formats():
    got = extract_numbers("1,234명, 12.5%, +3.2%p, -4")
    assert got == [Decimal("1234"), Decimal("12.5"), Decimal("3.2"), Decimal("4")]


def test_invented_number_flagged():
    payload = build_payload(today_data(), None)
    problems = verify_report("상위권 레이드 참여율은 37.9%였다.", payload)
    assert len(problems) == 1 and "37.9" in problems[0]


def test_ratio_as_percent_allowed():
    assert Decimal("12.5") in allowed_numbers({"x": 0.125})
    assert verify_report("복귀 비율은 12.5%다.", {"x": 0.125}) == []


def test_date_parts_and_fixed_constants_allowed():
    ok = allowed_numbers({"date": "2026-12-03"})
    assert {Decimal(2026), Decimal(12), Decimal(3), Decimal(90), Decimal(365), Decimal(7)} <= ok


def test_banned_phrase_flagged():
    assert verify_report("버서커가 강하다.", {}) != []
    assert "강하다" in BANNED


def test_banned_ascii_word_only_whole_word():
    assert verify_report("이 직업은 OP 다.", {}) != []
    assert verify_report("TOP 구간을 본다.", {}) == []


# --- 입력 묶음 ---

def test_no_prev_day():
    payload = build_payload(today_data(), None)
    assert payload["prev_date"] is None and payload["changes"] == {}
    rep = generate_report(payload, lambda s, u: "오늘 활성 캐릭터는 2,479,280명이다.", model="m", date="2026-12-03")
    assert rep.verified and not rep.skipped


def test_changes_precomputed():
    payload = build_payload(today_data(), prev_data())
    assert payload["prev_date"] == "2026-11-26"
    top = payload["changes"]["share_top3"][0]
    assert top["name"] == "웨펀마스터" and top["change_pctp"] == pytest.approx(0.29)
    assert len(payload["changes"]["share_top3"]) <= 3
    raid = {r["band"]: r for r in payload["changes"]["raid_d90_by_band"]}
    assert raid["백분위 90~100%"]["change_pctp"] == pytest.approx(5.0)
    assert payload["changes"]["returns_30"] == {"prev": 9, "now": 12, "change": 3}


def test_payload_has_no_unit_keys_and_names_display():
    payload = build_payload(today_data(), prev_data())
    assert "unit_key" not in set(leaves(payload))
    by_role = payload["today"]["jobs_by_share"]
    names = {j["name"] for rows in by_role.values() for j in rows}
    assert "크리에이터" in names and "자각1" not in names
    assert {"크루세이더(버퍼)", "크루세이더(딜러)"} <= names
    assert {j["name"] for j in by_role["버퍼"]} == {"크루세이더(버퍼)"}


def test_same_grow_name_in_two_jobs_gets_job_prefix():
    jobs = [job("격투가(여)", "넨마스터", "dealer", 0.02, 1.0), job("격투가(남)", "넨마스터", "dealer", 0.01, 1.0),
            job("귀검사(남)", "웨펀마스터", "dealer", 0.03, 1.0)]
    names = set(display_names(jobs).values())
    assert names == {"격투가(여) 넨마스터", "격투가(남) 넨마스터", "웨펀마스터"}


def test_share_change_names_role():
    top = build_payload(today_data(), prev_data())["changes"]["share_top3"][0]
    assert top["role"] == "딜러"


def test_payload_tolerates_missing_journey_parts():
    t = today_data()
    t["journey"] = {"date": "2026-12-03"}
    p = copy.deepcopy(t)
    payload = build_payload(t, p)
    assert payload["today"]["participation_d90"] == [] and payload["today"]["rest_return"] is None


# --- 생성 ---

def test_retry_then_verified():
    calls = []

    def llm(system, user):
        calls.append(user)
        return "레이드 참여율 37.9%" if len(calls) == 1 else "활성 캐릭터 2,479,280명"

    rep = generate_report(build_payload(today_data(), None), llm, model="m", date="2026-12-03")
    assert rep.verified and rep.problems == [] and len(calls) == 2
    assert "37.9" in calls[1]  # 두 번째 요청에 문제 목록이 붙는다


def test_twice_bad_marks_unverified():
    rep = generate_report(build_payload(today_data(), None), lambda s, u: "레이드 참여율 37.9%",
                          model="m", date="2026-12-03")
    assert not rep.verified and not rep.skipped and rep.problems
    assert rep.markdown == "레이드 참여율 37.9%"


def test_no_llm_skips():
    rep = generate_report(build_payload(today_data(), None), None, model="m", date="2026-12-03")
    assert isinstance(rep, Report) and rep.skipped and rep.markdown == "" and rep.model is None


def test_llm_error_skips_without_message():
    def llm(system, user):
        raise RuntimeError("secret-ish detail sk-ant-XYZ")

    rep = generate_report(build_payload(today_data(), None), llm, model="m", date="2026-12-03")
    assert rep.skipped and all("sk-ant" not in p for p in rep.problems)


def test_retry_error_keeps_first_draft_unverified():
    calls = []

    def llm(system, user):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("down")
        return "레이드 참여율 37.9%"

    rep = generate_report(build_payload(today_data(), None), llm, model="m", date="2026-12-03")
    assert not rep.skipped and not rep.verified and rep.markdown == "레이드 참여율 37.9%"


def test_prompt_has_payload_and_rules():
    seen = {}

    def llm(system, user):
        seen["system"], seen["user"] = system, user
        return "활성 캐릭터 2,479,280명"

    generate_report(build_payload(today_data(), None), llm, model="m", date="2026-12-03")
    assert "2479280" in seen["user"]
    assert "강하다" in seen["system"]  # 금지 표현을 미리 알린다


# --- Claude 호출 ---

class FakeMessages:
    def __init__(self, resp):
        self.resp, self.kw = resp, None

    def create(self, **kw):
        self.kw = kw
        return self.resp


def fake_client(content, stop_reason="end_turn"):
    return SimpleNamespace(messages=FakeMessages(SimpleNamespace(content=content, stop_reason=stop_reason)))


def test_claude_llm_reads_text_blocks_only():
    c = fake_client([SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="본문")])
    call = make_claude_llm("k", "claude-haiku-5-5", _client=c)
    assert call("시스템", "질문") == "본문"
    kw = c.messages.kw
    assert kw["model"] == "claude-haiku-5-5" and kw["system"] == "시스템"
    assert kw["messages"] == [{"role": "user", "content": "질문"}]
    assert "temperature" not in kw and "budget_tokens" not in json.dumps(kw.get("thinking", {}))


@pytest.mark.parametrize("reason", ["refusal", "max_tokens"])
def test_claude_llm_raises_on_incomplete(reason):
    c = fake_client([SimpleNamespace(type="text", text="잘린")], stop_reason=reason)
    with pytest.raises(RuntimeError):
        make_claude_llm("k", "m", _client=c)("s", "u")
