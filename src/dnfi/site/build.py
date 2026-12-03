"""정적 페이지 만들기: public/data 의 집계 JSON 만 읽어 site/_build 에 HTML 을 쓴다."""
from __future__ import annotations

import html
import json
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

import yaml
from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup

from dnfi.readme import render_text
from dnfi.report.payload import ROLE_KO, display_names
from dnfi.site.charts import DARK_MAP, balance_charts, journey_charts
from dnfi.site.findings import pick_findings

FOOTER = "이 사이트는 네오플 오픈 API 서비스를 이용해 만든 개인 프로젝트이며, 네오플·던전앤파이터와 관계가 없습니다."
PAGES = ("index.html", "journey.html", "balance.html", "reports.html", "method.html")
TABS = [("index.html", "개요"), ("journey.html", "성장 구간·복귀"), ("balance.html", "직업 밸런스·세그먼트"),
        ("reports.html", "AI 리포트"), ("method.html", "방법·한계")]
STATIC = Path(__file__).with_name("static")


def md_to_html(md: str) -> Markup:
    """리포트용 아주 작은 마크다운 변환(제목·목록·문단·굵게). 글은 모두 이스케이프한다."""
    out, para, items = [], [], []

    def inline(s: str) -> str:
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(s.strip()))

    def flush():
        if para:
            out.append(f"<p>{' '.join(inline(p) for p in para)}</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for line in md.splitlines():
        s = line.strip()
        if not s:
            flush()
        elif s.startswith("#"):
            flush()
            out.append(f"<h3>{inline(s.lstrip('#'))}</h3>")
        elif s[:2] in ("- ", "* "):
            if para:
                flush()
            items.append(s[2:])
        else:
            if items:
                flush()
            para.append(s)
    flush()
    return Markup("\n".join(out))


def _first_section(md: str) -> str:
    """'오늘 핵심' 절(없으면 첫 절)의 본문."""
    parts = re.split(r"^#+\s*(.+)$", md, flags=re.M)
    if len(parts) < 3:
        return md
    sections = list(zip(parts[1::2], parts[2::2]))
    for title, body in sections:
        if "핵심" in title:
            return body
    return sections[0][1]


def _load(public_dir: Path, day: str, name: str):
    f = public_dir / day / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def _spec_json(spec: dict) -> Markup:
    return Markup(json.dumps(spec, ensure_ascii=False).replace("</", "<\\/"))


def _hypotheses(content_dir: Path, public_dir: Path) -> dict[str, list[dict]]:
    """가설 글은 고정 글이고, 글 속 {이름} 은 기준 날짜 집계에서 값을 끼워 넣는다(경로를 못 찾으면 KeyError)."""
    f = content_dir / "hypotheses.yaml"
    if not f.exists():
        return {}
    data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    base = str(data.get("base_date", ""))
    day = {name: _load(public_dir, base, f"{name}.json") for name in ("balance", "journey")}
    out: dict[str, list[dict]] = {}
    for it in data.get("items", []):
        text = render_text(it["text"], it.get("metrics") or {}, day)
        out.setdefault(it["tab"], []).append({"title": it["title"], "text": text, "base_date": base})
    return out


def _history(public_dir: Path, entries: list[dict]) -> list[dict]:
    rows = []
    for e in entries:
        if "balance.json" not in e["files"]:
            continue
        b = _load(public_dir, e["date"], "balance.json")
        names = display_names(b.get("jobs", []))
        rows += [{"date": e["date"], "name": names[(j["unit_key"], j["role"])], "role": j["role"],
                  "share_pct": round(j["share"] * 100, 2)}
                 for j in b.get("jobs", [])]
    return rows


def build_site(public_dir: Path, out_dir: Path, *, content_dir: Path = Path("content")) -> None:
    public_dir, out_dir = Path(public_dir), Path(out_dir)
    entries = json.loads((public_dir / "index.json").read_text(encoding="utf-8"))
    days = [e for e in entries if {"balance.json", "meta.json"} <= set(e["files"])]
    if not days:
        raise FileNotFoundError("공개 집계가 없어 페이지를 만들 수 없습니다")
    latest = days[0]["date"]
    today = {"balance": _load(public_dir, latest, "balance.json"),
             "journey": _load(public_dir, latest, "journey.json") or {"date": latest}}
    prev_day = (date.fromisoformat(latest) - timedelta(days=7)).isoformat()
    prev = None
    if _load(public_dir, prev_day, "balance.json") and _load(public_dir, prev_day, "journey.json"):
        prev = {"balance": _load(public_dir, prev_day, "balance.json"),
                "journey": _load(public_dir, prev_day, "journey.json")}
    meta = _load(public_dir, latest, "meta.json")
    reports = [r for e in entries if "report.json" in e["files"]
               for r in [_load(public_dir, e["date"], "report.json")]]
    for r in reports:
        r["html"] = md_to_html(r["markdown"])
    latest_report = reports[0] if reports and reports[0]["date"] == latest else None

    charts = {**balance_charts(today["balance"], _history(public_dir, entries)), **journey_charts(today["journey"])}
    ctx = {
        "tabs": TABS, "footer": FOOTER, "updated": meta["finished_at"], "latest": latest, "meta": meta,
        "population": today["balance"]["population"], "findings": pick_findings(today, prev),
        "report": latest_report,
        "report_head": md_to_html(_first_section(latest_report["markdown"])) if latest_report and not latest_report["skipped"] else None,
        "reports": reports, "charts": {k: {"spec": _spec_json(v), "meta": v["usermeta"]} for k, v in charts.items()},
        "dark_map": Markup(json.dumps(DARK_MAP)), "rest": today["journey"].get("rest_return"),
        "hypotheses": _hypotheses(Path(content_dir), public_dir), "role_ko": ROLE_KO,
        "calls_total": sum((meta.get("calls_by_stage") or {}).values()),
        "census": meta.get("census") or {}, "has_prev": prev is not None, "prev_day": prev_day,
    }
    env = Environment(loader=PackageLoader("dnfi.site", "templates"), autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for name in PAGES:
        (out_dir / name).write_text(env.get_template(name).render(page=name, **ctx), encoding="utf-8")
    shutil.copy(STATIC / "style.css", out_dir / "style.css")
    shutil.copytree(public_dir, out_dir / "data")
