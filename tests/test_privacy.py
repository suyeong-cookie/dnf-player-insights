import json
from pathlib import Path

import pytest

from dnfi.privacy import FORBIDDEN_KEYS, PrivacyError, assert_public_safe, pseudonymize
from dnfi.public import write_public_json

FIXTURES = Path(__file__).parent / "fixtures"
CID = "fedcba9876543210fedcba9876543210"


def test_forbidden_key_rejected():
    with pytest.raises(PrivacyError):
        assert_public_safe({"rows": [{"characterName": "x"}]})


def test_known_name_in_text_rejected():
    with pytest.raises(PrivacyError):
        assert_public_safe({"t": "유저 홍길동 복귀"}, known_names={"홍길동"})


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
