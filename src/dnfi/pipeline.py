"""파이프라인: 단계(collect → analyze → report → site)를 차례로 돌리고, 모두 성공했을 때만 공개 폴더에 반영한다."""
from __future__ import annotations

import json
import shutil
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Sequence

import pandas as pd

from dnfi.analysis.balance import NO_SET, build_balance
from dnfi.analysis.journey import load_updates, participation, rest_return
from dnfi.collect.equipment import HIGH_RARITY
from dnfi.client import NeopleClient, NeopleError, pmap
from dnfi.collect.equipment import fetch_equipment
from dnfi.collect.fame import census_all
from dnfi.collect.jobs import JobUnit, fetch_job_units
from dnfi.collect.timeline import fetch_events, fetch_history
from dnfi.config import Settings
from dnfi.public import write_public_json
from dnfi.report.claude import make_claude_llm
from dnfi.report.generate import generate_report
from dnfi.report.payload import build_payload
from dnfi.segments import add_segments, add_weights, stratified_sample
from dnfi.site.build import build_site
from dnfi.timeutil import now_kst


@dataclass
class Context:
    as_of: date
    settings: Settings
    root: Path
    client: object | None
    llm: Callable[[str, str], str] | None
    raw_dir: Path
    stage_dir: Path
    meta: dict
    known_ids: set[str] = field(default_factory=set)
    known_names: set[str] = field(default_factory=set)
    allowed: set[str] = field(default_factory=set)  # 게임 내용 어휘(직업·세트·등급 이름): 캐릭터명과 같아도 공개 가능

    @property
    def public_dir(self) -> Path:
        return self.root / "public" / "data"

    def api(self):
        if self.client is None:
            if not self.settings.neople_api_key:
                raise ValueError("NEOPLE_API_KEY 가 없습니다")
            self.client = NeopleClient(self.settings.neople_api_key, rate_per_sec=self.settings.rate_per_sec)
        return self.client

    def load_identities(self) -> None:
        """공개 검사에 쓸 캐릭터 고유 코드·이름(원본 전수 목록에서)."""
        if not self.known_ids and (self.raw_dir / "census.parquet").exists():
            c = pd.read_parquet(self.raw_dir / "census.parquet", columns=["character_id", "character_name"])
            self.known_ids = set(c["character_id"])
            self.known_names = set(c["character_name"])

    def load_allowed(self) -> None:
        if self.allowed:
            return
        words = {NO_SET, "dealer", "buffer", "top", "mid", "other", "복귀", "계속 활동", *HIGH_RARITY}
        words |= {u["name"] for u in load_updates(self.root / "content" / "updates.yaml")}
        if (self.raw_dir / "units.json").exists():
            for u in _units_from_raw(self.raw_dir):
                words |= {u.job_name, u.grow_name}
        if (self.raw_dir / "equipment.parquet").exists():
            e = pd.read_parquet(self.raw_dir / "equipment.parquet", columns=["set_name", "rarity_counts"])
            words |= {x for x in e["set_name"].dropna()}
            for rc in e["rarity_counts"]:
                words |= set(json.loads(rc))
        self.allowed = words

    def publish(self, name: str, obj) -> None:
        self.load_identities()
        self.load_allowed()
        write_public_json(self.stage_dir / name, obj, known_names=self.known_names, known_ids=self.known_ids,
                          allowed=self.allowed)


STAGES: dict[str, Callable[[Context], None]] = {}


def stage(name: str):
    def deco(fn: Callable[[Context], None]):
        STAGES[name] = fn
        return fn
    return deco


def _units_from_raw(raw_dir: Path) -> list[JobUnit]:
    data = json.loads((raw_dir / "units.json").read_text(encoding="utf-8"))
    return [JobUnit(d["job_id"], d["job_name"], d["grow_id"], d["grow_name"], frozenset(d["chain_ids"])) for d in data]


@stage("collect")
def collect(ctx: Context) -> None:
    s, api = ctx.settings, ctx.api()
    ctx.raw_dir.mkdir(parents=True, exist_ok=True)
    units = fetch_job_units(api)
    (ctx.raw_dir / "units.json").write_text(json.dumps(
        [{**asdict(u), "chain_ids": sorted(u.chain_ids)} for u in units], ensure_ascii=False), encoding="utf-8")
    census, stats = census_all(api, units, s.workers)
    census.to_parquet(ctx.raw_dir / "census.parquet", index=False)
    seg = add_segments(census)
    sample = stratified_sample(seg[seg["segment"].isin(["top", "mid"])], ["unit_key", "role", "segment"],
                               s.equip_per_segment, s.seed)
    equip = fetch_equipment(api, sample, s.workers)
    stats["equipment_sampled"] = int(len(sample))
    stats["equipment_skipped"] = int(equip.attrs.get("skipped", 0))
    equip = equip.assign(rarity_counts=equip["rarity_counts"].map(lambda d: json.dumps(d, ensure_ascii=False)))
    equip.to_parquet(ctx.raw_dir / "equipment.parquet", index=False)
    stats.update(_collect_participation(ctx, api, seg))
    stats.update(_collect_rest(ctx, api, seg))
    (ctx.raw_dir / "collect_stats.json").write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")


def _collect_participation(ctx: Context, api, seg: pd.DataFrame) -> dict:
    """4.1(가): 직업·역할·명성 10구간마다 뽑아 최근 90일 타임라인 한 구간."""
    s = ctx.settings
    by = ["unit_key", "role", "band10"]
    sample = add_weights(stratified_sample(seg, by, s.participation_per_band, s.seed), seg, by)
    sample = sample.reset_index(drop=True)
    sample["pid"] = range(len(sample))
    end = now_kst()
    recs = sample[["pid", "server_id", "character_id"]].to_dict("records")

    def one(r: dict):
        try:
            evs = fetch_events(api, r["server_id"], r["character_id"], end - timedelta(days=90), end,
                               stage="timeline_participation")
        except NeopleError as e:
            if e.status == 404:
                return None
            raise
        return [{"pid": r["pid"], **x} for x in evs]

    got = pmap(one, recs, s.workers)
    missing = {r["pid"] for r, g in zip(recs, got) if g is None}
    events = pd.DataFrame([x for g in got if g for x in g], columns=["pid", "code", "at", "rarity"])
    sample = sample[~sample["pid"].isin(missing)]
    sample[["pid", "unit_key", "role", "band10", "weight"]].to_parquet(
        ctx.raw_dir / "participation_sample.parquet", index=False)
    events.to_parquet(ctx.raw_dir / "participation_events.parquet", index=False)
    return {"participation_sampled": int(len(recs)), "participation_skipped": len(missing),
            "timeline_end": end.isoformat()}


def _collect_rest(ctx: Context, api, seg: pd.DataFrame) -> dict:
    """4.1(나): 직업·역할마다 상위권을 뽑아 최근 1년 타임라인."""
    s = ctx.settings
    by = ["unit_key", "role"]
    top = seg[seg["segment"] == "top"]
    sample = add_weights(stratified_sample(top, by, s.rest_per_unit, s.seed + 1), top, by).reset_index(drop=True)
    sample["pid"] = range(len(sample))
    end = now_kst()
    recs = sample[["pid", "server_id", "character_id"]].to_dict("records")

    def one(r: dict):
        try:
            evs = fetch_history(api, r["server_id"], r["character_id"], end, 365, stage="timeline_rest")
        except NeopleError as e:
            if e.status == 404:
                return None
            raise
        return [{"pid": r["pid"], **x} for x in evs]

    got = pmap(one, recs, s.workers)
    missing = {r["pid"] for r, g in zip(recs, got) if g is None}
    events = pd.DataFrame([x for g in got if g for x in g], columns=["pid", "code", "at", "rarity"])
    sample = sample[~sample["pid"].isin(missing)]
    sample[["pid", "unit_key", "role", "weight"]].to_parquet(ctx.raw_dir / "rest_sample.parquet", index=False)
    events.to_parquet(ctx.raw_dir / "rest_events.parquet", index=False)
    return {"rest_sampled": int(len(recs)), "rest_skipped": len(missing)}


@stage("analyze")
def analyze(ctx: Context) -> None:
    census = pd.read_parquet(ctx.raw_dir / "census.parquet")
    equip = pd.read_parquet(ctx.raw_dir / "equipment.parquet")
    equip["rarity_counts"] = equip["rarity_counts"].map(json.loads)
    stats = json.loads((ctx.raw_dir / "collect_stats.json").read_text(encoding="utf-8"))
    ctx.meta["census"] = {k: v for k, v in stats.items() if k != "new_buffer_units"}
    ctx.meta["census"]["new_buffer_units"] = len(stats.get("new_buffer_units", []))
    ctx.known_ids, ctx.known_names = set(census["character_id"]), set(census["character_name"])
    balance = build_balance(census, equip, _units_from_raw(ctx.raw_dir), ctx.as_of, ctx.settings.min_n)
    ctx.publish("balance.json", balance)
    journey: dict = {"date": ctx.as_of.isoformat()}
    if (ctx.raw_dir / "participation_events.parquet").exists():
        ps = pd.read_parquet(ctx.raw_dir / "participation_sample.parquet")
        pe = pd.read_parquet(ctx.raw_dir / "participation_events.parquet")
        journey["participation"] = participation(ps, pe, datetime.fromisoformat(stats["timeline_end"]),
                                                 ctx.settings.min_n)
    if (ctx.raw_dir / "rest_events.parquet").exists():
        rs = pd.read_parquet(ctx.raw_dir / "rest_sample.parquet")
        re_ = pd.read_parquet(ctx.raw_dir / "rest_events.parquet")
        st = ctx.settings
        journey["rest_return"] = rest_return(
            re_, datetime.fromisoformat(stats["timeline_end"]).date(), gap_days=st.gap_days,
            sensitivity=st.gap_sensitivity, min_active_days=st.rest_min_active_days, seed=st.seed,
            updates=load_updates(ctx.root / "content" / "updates.yaml"), min_n=st.min_n,
            pids=rs["pid"], weights=rs[["pid", "weight"]])
    ctx.publish("journey.json", journey)


def _read_day(ctx: Context, day: date, staged: bool) -> dict | None:
    """그날의 balance·journey. 오늘 것은 이번 실행에서 막 만든 것(.stage)을 먼저 본다. 둘 중 하나라도 없으면 None."""
    out = {}
    for name in ("balance", "journey"):
        f = ctx.public_dir / day.isoformat() / f"{name}.json"
        if staged and (ctx.stage_dir / f"{name}.json").exists():
            f = ctx.stage_dir / f"{name}.json"
        if not f.exists():
            return None
        out[name] = json.loads(f.read_text(encoding="utf-8"))
    return out


@stage("report")
def report(ctx: Context) -> None:
    today = _read_day(ctx, ctx.as_of, staged=True)
    if today is None:
        raise FileNotFoundError("오늘 집계(balance·journey)가 없어 리포트를 만들 수 없습니다")
    prev = _read_day(ctx, ctx.as_of - timedelta(days=7), staged=False)
    s = ctx.settings
    llm = ctx.llm
    if llm is None and s.anthropic_api_key:
        llm = make_claude_llm(s.anthropic_api_key, s.llm_model)
    rep = generate_report(build_payload(today, prev), llm, model=s.llm_model, date=ctx.as_of.isoformat())
    ctx.meta["report"] = {"skipped": rep.skipped, "verified": rep.verified, "problems": len(rep.problems)}
    ctx.publish("report.json", asdict(rep))


def _site(root: Path) -> None:
    build_site(root / "public" / "data", root / "site" / "_build", content_dir=root / "content")


POST_STAGES: dict[str, Callable[[Path], None]] = {"site": _site}  # 공개 반영이 끝난 뒤에 돈다


def _fmt(dt) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


def _rebuild_index(public_dir: Path, known: dict) -> None:
    entries = []
    for d in sorted((p for p in public_dir.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True):
        entries.append({"date": d.name, "files": sorted(f.name for f in d.iterdir() if f.is_file())})
    write_public_json(public_dir / "index.json", entries, **known)


def run(as_of: date, stages: Sequence[str] | None, settings: Settings, *, root: Path = Path("."),
        client=None, llm=None, purge_raw: bool = False) -> dict:
    stages = [*STAGES, *POST_STAGES] if stages is None else list(stages)
    unknown = [s for s in stages if s not in STAGES and s not in POST_STAGES]
    if unknown:
        raise ValueError(f"모르는 단계: {unknown}")
    root = Path(root)
    post = [s for s in stages if s in POST_STAGES]
    stages = [s for s in stages if s in STAGES]
    day = as_of.isoformat()
    dest = root / "public" / "data" / day
    old_meta = json.loads((dest / "meta.json").read_text(encoding="utf-8")) if (dest / "meta.json").exists() else {}
    if not stages:
        for name in post:
            POST_STAGES[name](root)
        return old_meta
    ctx = Context(as_of=as_of, settings=settings, root=root, client=client, llm=llm,
                  raw_dir=root / "data" / "raw" / day, stage_dir=root / ".stage" / day, meta={})
    if ctx.stage_dir.exists():
        shutil.rmtree(ctx.stage_dir)
    ctx.stage_dir.mkdir(parents=True)
    started = now_kst()
    seconds: dict[str, float] = {}
    try:
        for name in stages:
            t = time.monotonic()
            STAGES[name](ctx)
            seconds[name] = round(time.monotonic() - t, 1)
        calls = dict(getattr(ctx.client, "calls", {}) or {})
        meta = {**old_meta, **ctx.meta, "date": day,
                "started_at": old_meta.get("started_at", _fmt(started)) if stages[0] != "collect" else _fmt(started),
                "finished_at": _fmt(now_kst()),
                "calls_by_stage": {**old_meta.get("calls_by_stage", {}), **calls},
                "seconds_by_stage": {**old_meta.get("seconds_by_stage", {}), **seconds},
                "settings": settings.public_dict()}
        ctx.publish("meta.json", meta)
        dest.mkdir(parents=True, exist_ok=True)
        for f in ctx.stage_dir.iterdir():
            f.replace(dest / f.name)
        _rebuild_index(dest.parent, {"known_names": ctx.known_names, "known_ids": ctx.known_ids,
                                     "allowed": ctx.allowed})
        for name in post:
            POST_STAGES[name](root)
        return meta
    finally:
        shutil.rmtree(ctx.stage_dir, ignore_errors=True)
        if purge_raw:
            shutil.rmtree(ctx.raw_dir, ignore_errors=True)
