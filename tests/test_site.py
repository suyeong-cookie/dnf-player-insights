import json
from dataclasses import replace

import pandas as pd
import pytest

from dnfi.pipeline import run
from dnfi.report.verify import _banned_hits
from dnfi.site.build import FOOTER, PAGES, build_site, md_to_html
from dnfi.site.charts import balance_charts, journey_charts
from dnfi.site.findings import pick_findings
from tests.test_pipeline import D, fake_api, settings
from tests.test_report import prev_data, today_data

DAY = "2026-12-03"


def make_public(tmp_path, *, llm=lambda s, u: "## 오늘 핵심\n\n활성 캐릭터 수를 본다.", key=True):
    s = settings() if key else replace(settings(), anthropic_api_key=None)
    run(D, ["collect", "analyze", "report"], s, root=tmp_path, client=fake_api(), llm=llm)
    return tmp_path / "public" / "data"


def built(tmp_path, **kw):
    public = make_public(tmp_path, **kw)
    out = tmp_path / "site" / "_build"
    build_site(public, out, content_dir=tmp_path / "content")
    return out


def page(out, name):
    return (out / name).read_text(encoding="utf-8")


def test_all_pages_built(tmp_path):
    out = built(tmp_path)
    for name in PAGES:
        assert (out / name).exists(), name
    assert (out / "style.css").exists()
    assert (out / "data" / "index.json").exists()
    assert (out / "data" / DAY / "balance.json").exists()


def test_footer_and_updated_time_on_every_page(tmp_path):
    out = built(tmp_path)
    meta = json.loads((out / "data" / DAY / "meta.json").read_text(encoding="utf-8"))
    for name in PAGES:
        html = page(out, name)
        assert FOOTER in html
        assert f"마지막 갱신: {meta['finished_at']} (한국 시간)" in html
        assert "<br" not in html


def test_unverified_report_badge(tmp_path):
    out = built(tmp_path, llm=lambda s, u: "레이드 참여율 37.9%")
    assert "검증 실패" in page(out, "reports.html")


def test_skipped_report_message(tmp_path):
    out = built(tmp_path, llm=None, key=False)
    assert "오늘은 리포트가 없습니다" in page(out, "reports.html")
    assert "오늘은 리포트가 없습니다" in page(out, "index.html")


def test_report_markdown_is_escaped(tmp_path):
    out = built(tmp_path, llm=lambda s, u: "## 오늘 핵심\n\n<script>alert(1)</script>")
    html = page(out, "reports.html")
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_md_to_html_headings_lists_paragraphs():
    html = md_to_html("## 제목\n\n첫 줄\n둘째 줄\n\n- 가\n- 나")
    assert "<h3>제목</h3>" in html and "<li>가</li>" in html and "<p>첫 줄 둘째 줄</p>" in html


def test_site_has_no_identifiers(tmp_path):
    out = built(tmp_path)
    census = pd.read_parquet(tmp_path / "data" / "raw" / DAY / "census.parquet")
    ids, names = set(census["character_id"]), set(census["character_name"])
    for f in out.rglob("*"):
        if f.is_file():
            text = f.read_text(encoding="utf-8")
            assert not any(i in text for i in ids), f
            assert not any(n in text for n in names), f


def test_findings_without_prev():
    got = pick_findings(today_data(), None)
    assert 0 < len(got) <= 5 and all(isinstance(x, str) for x in got)
    assert not any(_banned_hits(x) for x in got)


def test_findings_with_prev_mentions_share_change_and_returns():
    got = pick_findings(today_data(), prev_data())
    assert any("웨펀마스터" in x and "0.29%p" in x for x in got)
    assert any("복귀" in x and "9" in x and "12" in x for x in got)


def test_findings_skip_insufficient_bands():
    t = today_data()
    for b in t["journey"]["participation"]["bands"]:
        b.update(insufficient=True, d90=None, d30=None)
    got = pick_findings(t, None, k=5)
    assert not any("레이드" in x for x in got)


def test_findings_respect_k():
    assert len(pick_findings(today_data(), prev_data(), k=2)) == 2


def test_charts_are_vega_lite_with_korean_titles():
    t = today_data()
    specs = balance_charts(t["balance"], history=[]) | journey_charts(t["journey"])
    assert specs
    for name, spec in specs.items():
        assert "vega-lite" in spec["$schema"], name
        assert any("가" <= ch <= "힣" for ch in json.dumps(spec, ensure_ascii=False)), name


def test_balance_charts_split_by_role_and_metric():
    t = today_data()
    specs = balance_charts(t["balance"], history=[])
    assert {"share_dealer", "share_buffer", "gap_reinforce_mean"} <= set(specs)
    rows = specs["share_buffer"]["usermeta"]["table"]["rows"]
    assert [r[0] for r in rows] == ["크루세이더(버퍼)"]


def test_findings_share_change_says_within_role():
    got = pick_findings(today_data(), prev_data())
    assert any("딜러 안 비중" in x for x in got)


def test_site_stage_builds_after_publish(tmp_path):
    run(D, ["collect", "analyze", "report", "site"], settings(), root=tmp_path, client=fake_api(),
        llm=lambda s, u: "리포트")
    assert (tmp_path / "site" / "_build" / "index.html").exists()
    assert (tmp_path / "public" / "data" / DAY / "report.json").exists()


def test_site_without_hypotheses_hides_section(tmp_path):
    out = built(tmp_path)
    assert "데이터로 세운 개선 가설" not in page(out, "balance.html")


def test_site_with_hypotheses_shows_them(tmp_path):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "hypotheses.yaml").write_text(
        "base_date: '2026-12-03'\nitems:\n  - tab: balance\n    title: 가설 하나\n    text: 내용\n    metrics: {}\n",
        encoding="utf-8")
    out = built(tmp_path)
    html = page(out, "balance.html")
    assert "데이터로 세운 개선 가설" in html and "가설 하나" in html


def test_hypotheses_numbers_filled_from_base_date(tmp_path):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "hypotheses.yaml").write_text(
        "base_date: '2026-12-03'\nitems:\n  - tab: journey\n    title: 가설 둘\n"
        "    text: '활성 캐릭터 {total:,}명 기준'\n    metrics: {total: balance.population.total}\n",
        encoding="utf-8")
    out = built(tmp_path)
    html = page(out, "journey.html")
    assert "가설 둘" in html and "기준" in html and "{total" not in html
    meta_total = json.loads((out / "data" / DAY / "balance.json").read_text(encoding="utf-8"))["population"]["total"]
    assert f"{meta_total:,}명" in html


def test_concentration_finding_skips_buffer_dealer_modes():
    got = [x for x in pick_findings(today_data(), None) if x.startswith("딜러")]
    assert got and "크리에이터" in got[0] and "크루세이더" not in got[0]
    assert ")(" not in got[0]


def test_concentration_chart_skips_buffer_dealer_modes():
    rows = balance_charts(today_data()["balance"], history=[])["concentration"]["usermeta"]["table"]["rows"]
    assert not any(r[0] == "크루세이더(딜러)" for r in rows)


def test_zero_calls_tile_hidden(tmp_path):
    public = make_public(tmp_path)
    f = public / DAY / "meta.json"
    meta = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**meta, "calls_by_stage": {}}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    build_site(public, out, content_dir=tmp_path / "content")
    assert "오늘 API 호출" not in page(out, "index.html")


def test_rate_shown_without_decimal(tmp_path):
    html = page(built(tmp_path), "method.html")
    assert "초당 20건" in html and "20.0건" not in html


def test_missing_chart_shows_notice(tmp_path):
    public = make_public(tmp_path)
    (public / DAY / "journey.json").unlink()
    out = tmp_path / "out"
    build_site(public, out, content_dir=tmp_path / "content")
    html = page(out, "journey.html")
    part = html.split("명성 구간별 콘텐츠 참여율", 1)[1].split("상위권 휴식과 복귀", 1)[0]
    assert "오늘은 이 차트의 집계가 없습니다" in part


def _marks(spec):
    return [l["mark"]["type"] if isinstance(l["mark"], dict) else l["mark"] for l in spec.get("layer", [])]


def test_participation_has_no_end_labels():
    spec = journey_charts(today_data()["journey"])["participation"]
    assert "text" not in _marks(spec)


def test_weekly_updates_clipped_and_short_labels():
    weeks = [{"week_start": f"2026-0{m}-0{d}", "returns_per_1000": 1.0} for m, d in ((3, 2), (4, 6), (6, 1))]
    ups = [{"date": "2025-12-03", "name": "시즌 10 Act 5. 범위 밖 업데이트", "source": "u"},
           {"date": "2026-03-25", "name": "시즌 11. 천해천 : 새로운 도약", "source": "u"},
           {"date": "2026-04-22", "name": "시즌 11 Act 1. 아포칼립스", "source": "u"}]
    spec = journey_charts({"rest_return": {"weekly_returns": weeks, "updates": ups}})["weekly"]
    text = json.dumps(spec, ensure_ascii=False)
    assert "범위 밖 업데이트" not in text
    rows = [r for d in spec["datasets"].values() for r in d if "표시" in r]
    assert [r["표시"] for r in rows] == ["시즌 11", "시즌 11 Act 1"]
    assert len({r["줄"] for r in rows}) == 2


def test_role_finding_drops_redundant_role_suffix():
    got = [x for x in pick_findings(today_data(), None) if x.startswith("버퍼")]
    assert got and "(버퍼)" not in got[0]
