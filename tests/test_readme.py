import json

import pytest

from dnfi.readme import END, START, render_text, replace_block, resolve, update_readme
from tests.test_report import prev_data, today_data


def test_render_text_fills_from_data():
    data = today_data()
    text = render_text("웨펀마스터 쏠림 지수 {wm:.2f}, 활성 {total:,}명",
                       {"wm": "balance.jobs[grow_name=웨펀마스터,role=dealer].top_share_index",
                        "total": "balance.population.total"}, data)
    assert text == "웨펀마스터 쏠림 지수 1.43, 활성 2,479,280명"


def test_resolve_list_index_and_numeric_key():
    data = today_data()
    assert resolve(data, "journey.participation.bands[9].d90.raid") == 0.85
    assert resolve(data, "journey.rest_return.returns.30") == 12


def test_render_text_missing_path_raises():
    with pytest.raises(KeyError):
        render_text("{x}", {"x": "balance.jobs[grow_name=없는전직].share"}, today_data())
    with pytest.raises(KeyError):
        render_text("{x}", {"x": "balance.nothing"}, today_data())


def test_render_text_unknown_placeholder_raises():
    with pytest.raises(KeyError):
        render_text("{y}", {}, today_data())


def test_readme_block_replaced_only_between_markers():
    text = f"머리말\n{START}\n옛 내용\n{END}\n꼬리말\n"
    out = replace_block(text, "- 새 발견")
    assert out == f"머리말\n{START}\n- 새 발견\n{END}\n꼬리말\n"


def test_readme_block_missing_markers_raises():
    with pytest.raises(ValueError):
        replace_block("마커 없음", "x")


def _write_day(public, day, data):
    d = public / day
    d.mkdir(parents=True)
    for name in ("balance", "journey"):
        (d / f"{name}.json").write_text(json.dumps(data[name], ensure_ascii=False), encoding="utf-8")


def test_update_readme_uses_base_date_and_week_before(tmp_path):
    public = tmp_path / "public" / "data"
    _write_day(public, "2026-12-03", today_data())
    _write_day(public, "2026-11-26", prev_data())
    readme = tmp_path / "README.md"
    readme.write_text(f"# 제목\n{START}\n{END}\n", encoding="utf-8")
    update_readme(readme, public, "2026-12-03")
    body = readme.read_text(encoding="utf-8")
    assert "2026-12-03 집계 기준" in body and "웨펀마스터" in body and "0.29%p" in body
    assert body.startswith("# 제목\n")


def test_readme_command_rewrites_block(tmp_path, monkeypatch):
    from dnfi.__main__ import main
    public = tmp_path / "public" / "data"
    _write_day(public, "2026-12-03", today_data())
    (tmp_path / "README.md").write_text(f"{START}\n{END}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["readme", "--base-date", "2026-12-03"]) == 0
    assert "2026-12-03 집계 기준" in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_env_example_is_tracked_and_has_no_values():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    lines = (root / ".env.example").read_text(encoding="utf-8").splitlines()
    keys = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    assert set(keys) >= {"NEOPLE_API_KEY", "ANTHROPIC_API_KEY"} and all(v == "" for v in keys.values())
    import subprocess
    out = subprocess.run(["git", "check-ignore", "-q", ".env.example"], cwd=root)
    assert out.returncode == 1  # 무시되지 않아야 저장소에 올라간다
