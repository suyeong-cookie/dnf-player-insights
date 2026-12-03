import json
from pathlib import Path

import pytest

from dnfi.privacy import FORBIDDEN_KEYS, PrivacyError, assert_public_safe, pseudonymize
from dnfi.public import write_public_json

FIXTURES = Path(__file__).parent / "fixtures"
CID = "fedcba9876543210fedcba9876543210"  # 가짜 코드(실제 캐릭터 코드를 시험에 넣지 않는다)


def test_forbidden_key_rejected():
    with pytest.raises(PrivacyError):
        assert_public_safe({"rows": [{"characterName": "x"}]})


def test_known_name_as_value_rejected():
    with pytest.raises(PrivacyError):
        assert_public_safe({"t": "홍길동"}, known_names={"홍길동"})


def test_job_name_equal_to_some_character_name_allowed():
    # 12-03 첫 실행: 전직 이름과 같은 캐릭터명이 있어 집계가 막혔다
    assert_public_safe({"gaps": [{"grow_name": "뮤즈"}]}, known_names={"뮤즈", "홍길동"}, allowed={"뮤즈"})


def test_common_words_in_sentences_not_flagged():
    # 247만 명 중에는 '레이드' 같은 흔한 말을 이름으로 쓴 캐릭터가 있다. 문장 속 단어는 검사하지 않는다.
    assert_public_safe({"t": "레이드 참여율이 낮다"}, known_names={"레이드"})


def test_known_id_in_text_rejected():
    with pytest.raises(PrivacyError):
        assert_public_safe({"t": [f"id={CID}"]}, known_ids={CID})


def test_aggregates_pass():
    assert_public_safe({"jobs": [{"unit_key": "a:b", "share": 0.1, "job_name": "귀검사(남)"}]},
                       known_ids={"c" * 32}, known_names={"홍길동"})


def test_write_public_json_checks_first(tmp_path):
    p = tmp_path / "x.json"
    with pytest.raises(PrivacyError):
        write_public_json(p, {"characterId": CID})
    assert not p.exists()
    write_public_json(p, {"g": "뮤즈"}, known_names={"뮤즈"}, allowed={"뮤즈"})
    write_public_json(p, {"ok": "한글"})
    assert json.loads(p.read_text(encoding="utf-8")) == {"ok": "한글"}
    assert "한글" in p.read_text(encoding="utf-8")


def test_pseudonymize_stable():
    obj = {"rows": [{"characterName": "홍길동", "characterId": CID},
                    {"characterName": "홍길동", "adventureName": "모험", "guildName": None}]}
    out = pseudonymize(obj)
    assert out["rows"][0]["characterName"] == out["rows"][1]["characterName"]
    assert out["rows"][0]["characterName"].startswith("가명")
    assert out["rows"][0]["characterId"].startswith("cid_")
    assert out["rows"][1]["adventureName"].startswith("모험단")
    assert out["rows"][1]["guildName"] is None
    assert obj["rows"][0]["characterName"] == "홍길동"  # 원본은 그대로


PREFIX = {"characterId": "cid_", "characterName": "가명", "adventureName": "모험단",
          "guildId": "gid_", "guildName": "길드"}


def _walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def test_fixtures_contain_no_real_identifiers():
    files = sorted(FIXTURES.glob("*.json"))
    assert files, "녹화 파일이 없다"
    for f in files:
        for k, v in _walk(json.loads(f.read_text(encoding="utf-8"))):
            if k in PREFIX and v is not None:
                assert str(v).startswith(PREFIX[k]), (f.name, k)


def test_schema_keys_not_checked_against_names():
    # 12-03 두 번째 실행: 'name'·'share' 를 캐릭터명으로 쓰는 사람이 있어 키 이름이 걸렸다
    assert_public_safe({"top_set": {"name": "황금향", "share": 0.5}}, known_names={"name", "share"})


def test_id_used_as_key_rejected():
    with pytest.raises(PrivacyError):
        assert_public_safe({"by_char": {CID: 1}}, known_ids={CID})


def test_date_value_equal_to_some_character_name_allowed():
    # 12-03 두 번째 전체 실행: 날짜 모양 이름을 쓴 캐릭터가 151명이라 주 시작 날짜가 걸렸다
    names = {"2026-06-08", "2026-12-03 15:08", "레이드왕"}
    assert_public_safe({"weekly": [{"week_start": "2026-06-08"}], "finished_at": "2026-12-03 15:08"},
                       known_names=names)
    with pytest.raises(PrivacyError):
        assert_public_safe({"x": "레이드왕"}, known_names=names)
