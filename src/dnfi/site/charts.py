"""차트: Altair 로 Vega-Lite 명세(dict)를 만든다. 페이지는 vega-embed 로 그린다.

색은 dataviz 기본 팔레트(밝은 화면 값)를 쓰고, 어두운 화면 값으로는 페이지 스크립트가 한 번에 바꾼다(DARK_MAP).
명세마다 usermeta 에 제목·설명·표 보기 자료를 담는다(색만으로 읽지 않게).
"""
from __future__ import annotations

from datetime import date, timedelta

import altair as alt
import pandas as pd

from dnfi.report.payload import ROLE_KO, _band_label, buffer_dealer_modes, display_names

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]  # 범주 1~5번 자리(순서 고정)
BLUE, RED = "#257de0", "#ec4647"                                    # 한 색·양쪽 갈림
TOP_SHADE, MID_SHADE = "#1b64be", "#84b9f3"                        # 같은 파랑 두 단계(상위권·중위권)
INK, INK2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
DARK_MAP = {
    SURFACE: "#191919", INK: "#efefef", INK2: "#9c9c9c", GRID: "#303030", AXIS: "#474747",
    "#257de0": "#338ced", "#f47230": "#e76624", "#00b894": "#00a888", "#f2a600": "#d28e05",
    "#ee7fac": "#e24d8b", RED: "#eb6263", TOP_SHADE: "#9dc8f7", MID_SHADE: "#1757ac",
}
STEP_KO = {"any": "기록 1건 이상", "legion": "레기온 클리어", "raid": "레이드 클리어", "high_item": "에픽 이상 획득"}
FONT = 'system-ui, -apple-system, "Segoe UI", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif'


def _config(chart: alt.TopLevelMixin) -> alt.TopLevelMixin:
    return (chart.configure(background=SURFACE, font=FONT)
            .configure_view(stroke=None)
            .configure_axis(gridColor=GRID, domainColor=AXIS, tickColor=AXIS, labelColor=INK2, titleColor=INK2,
                            labelFontSize=12, titleFontSize=12, titleFontWeight="normal")
            .configure_legend(labelColor=INK2, titleColor=INK2, orient="top", labelFontSize=12)
            .configure_text(color=INK))


def _spec(chart, *, title: str, note: str, columns: list[str], rows: list[list]) -> dict:
    spec = _config(chart).to_dict()
    spec["usermeta"] = {"title": title, "note": note, "table": {"columns": columns, "rows": rows}}
    return spec


def _jobs_frame(balance: dict) -> pd.DataFrame:
    jobs = balance.get("jobs", [])
    names = display_names(jobs)
    skip = buffer_dealer_modes(jobs)
    return pd.DataFrame([{"전직": names[(j["unit_key"], j["role"])], "역할": ROLE_KO.get(j["role"], j["role"]),
                          "캐릭터 수": j["active_count"], "비중(%)": round(j["share"] * 100, 2),
                          "쏠림 지수": j["top_share_index"],
                          "버퍼의 딜러 모드": (j["unit_key"], j["role"]) in skip} for j in jobs])


def _share_chart(df: pd.DataFrame, role_ko: str, n: int) -> dict | None:
    top = df[df["역할"] == role_ko].sort_values("비중(%)", ascending=False).head(n)
    if top.empty:
        return None
    ch = alt.Chart(top).mark_bar(cornerRadiusEnd=4, size=14, color=BLUE).encode(
        x=alt.X("비중(%):Q", title=f"{role_ko} 안 비중(%)", axis=alt.Axis(tickCount=6)),
        y=alt.Y("전직:N", sort="-x", title=None),
        tooltip=["전직", alt.Tooltip("비중(%):Q", format=".2f"), alt.Tooltip("캐릭터 수:Q", format=",")],
    ).properties(width="container", height=alt.Step(22))
    title = f"{role_ko} 전직별 비중" + (f" 상위 {n}" if len(df[df["역할"] == role_ko]) > n else "")
    return _spec(ch, title=title,
                 note=f"최근 90일 안에 접속한 110레벨 이상 {role_ko} 캐릭터 전수 중 비중.",
                 columns=["전직", "비중(%)", "캐릭터 수"], rows=top[["전직", "비중(%)", "캐릭터 수"]].values.tolist())


def _concentration_chart(df: pd.DataFrame) -> dict:
    d = df[~df["버퍼의 딜러 모드"]].dropna(subset=["쏠림 지수"]).sort_values("쏠림 지수", ascending=False)
    d = pd.concat([d.head(10), d.tail(10)]).drop_duplicates(subset=["전직", "역할"])
    d = d.assign(기준=1.0, 방향=d["쏠림 지수"].map(lambda v: "1보다 큼(상위권에 많이)" if v >= 1 else "1보다 작음"))
    base = alt.Chart(d)
    bars = base.mark_bar(cornerRadiusEnd=4, size=12).encode(
        x=alt.X("쏠림 지수:Q", title="상위권 쏠림 지수(1 = 자기 비중만큼)", axis=alt.Axis(tickCount=8)), x2="기준:Q",
        y=alt.Y("전직:N", sort=alt.EncodingSortField("쏠림 지수", order="descending"), title=None),
        color=alt.Color("방향:N", title=None,
                        scale=alt.Scale(domain=["1보다 큼(상위권에 많이)", "1보다 작음"], range=[BLUE, RED])),
        tooltip=["전직", "역할", alt.Tooltip("쏠림 지수:Q", format=".2f")],
    )
    rule = alt.Chart(pd.DataFrame({"x": [1.0]})).mark_rule(color=AXIS, strokeWidth=1).encode(x="x:Q")
    ch = alt.layer(bars, rule).properties(width="container", height=alt.Step(20))
    return _spec(ch, title="상위권 쏠림 지수가 가장 높은·낮은 전직",
                 note="딜러·버퍼 각각 전체 명성 상위 10% 안에서의 비중 ÷ 전체 비중. 버퍼 전직을 딜러로 쓰는 경우는 인원이 적어 뺐다. 명성은 장비 점수라 직업 성능을 뜻하지 않는다.",
                 columns=["전직", "역할", "쏠림 지수"], rows=d[["전직", "역할", "쏠림 지수"]].values.tolist())


GAP_KO = {"reinforce_mean": ("강화·증폭 평균 수치", 1), "amp_share": ("증폭 부위 비율(%)", 100),
          "high_rarity_share": ("에픽 이상 부위 비율(%)", 100)}


def _gap_chart(balance: dict, metric: str) -> dict | None:
    items = balance.get("gaps", {}).get(metric) or []
    if not items:
        return None
    names = display_names(balance.get("jobs", []))
    label, mul = GAP_KO[metric]
    df = pd.DataFrame([{"전직": names.get((g["unit_key"], g["role"]), g.get("grow_name") or g["job_name"]),
                        "구분": seg, "값": round(v * mul, 2)}
                       for g in items for seg, v in (("상위권", g["top"]), ("중위권", g["mid"]))])
    order = list(dict.fromkeys(df["전직"]))
    base = alt.Chart(df).encode(y=alt.Y("전직:N", title=None, sort=order))
    line = base.mark_rule(color=AXIS, strokeWidth=2).encode(x="min(값):Q", x2="max(값):Q")
    dots = base.mark_circle(size=90, opacity=1, stroke=SURFACE, strokeWidth=2).encode(
        x=alt.X("값:Q", title=label),
        color=alt.Color("구분:N", title=None, scale=alt.Scale(domain=["상위권", "중위권"], range=[TOP_SHADE, MID_SHADE])),
        tooltip=["전직", "구분", alt.Tooltip("값:Q", format=".2f")])
    ch = alt.layer(line, dots).properties(width="container", height=alt.Step(26))
    return _spec(ch, title=f"{label}: 상위권과 중위권 차이가 가장 큰 전직",
                 note="직업 안 명성 상위 10%(상위권)와 40~60%(중위권)에서 뽑은 캐릭터의 장착 장비 평균. 차이 상위 5개.",
                 columns=["전직", "구분", "값"], rows=df[["전직", "구분", "값"]].values.tolist())


def _trend_chart(history: list[dict]) -> dict | None:
    if not history:
        return None
    df = pd.DataFrame(history)
    df = df[df["role"] == "dealer"]
    if df.empty:
        return None
    order = list(dict.fromkeys(df.sort_values(["date", "share_pct"], ascending=[False, False])["name"]))[:5]
    df = df[df["name"].isin(order)].rename(columns={"date": "날짜", "name": "전직", "share_pct": "비중(%)"})
    enc = dict(x=alt.X("날짜:T", title=None, axis=alt.Axis(format="%m-%d")),
               y=alt.Y("비중(%):Q", title="딜러 안 비중(%)", scale=alt.Scale(zero=False)),
               color=alt.Color("전직:N", title=None, scale=alt.Scale(domain=order, range=SERIES[:len(order)])),
               tooltip=["전직", alt.Tooltip("날짜:T", format="%Y-%m-%d"), alt.Tooltip("비중(%):Q", format=".2f")])
    base = alt.Chart(df).encode(**enc)
    ch = alt.layer(base.mark_line(strokeWidth=2), base.mark_circle(size=64, opacity=1, stroke=SURFACE, strokeWidth=2)
                   ).properties(width="container", height=240)
    return _spec(ch, title="오늘 딜러 비중 상위 5개 전직의 날짜별 비중",
                 note="날마다 쌓인 집계로 그린다(하루치면 점만 보인다). 큰 패치 전후로 몰림이 어떻게 옮겨 가는지 본다.",
                 columns=["날짜", "전직", "비중(%)"], rows=df[["날짜", "전직", "비중(%)"]].values.tolist())


def balance_charts(balance: dict, history: list[dict]) -> dict[str, dict]:
    """history = [{"date": "YYYY-MM-DD", "name": 화면 이름, "role": "dealer"|"buffer", "share_pct": float}, ...]"""
    if not balance.get("jobs"):
        return {}
    df = _jobs_frame(balance)
    out = {"share_dealer": _share_chart(df, "딜러", 15), "share_buffer": _share_chart(df, "버퍼", 15),
           "concentration": _concentration_chart(df), "trend": _trend_chart(history),
           **{f"gap_{m}": _gap_chart(balance, m) for m in GAP_KO}}
    return {k: v for k, v in out.items() if v is not None}


def _participation_chart(journey: dict) -> dict | None:
    bands = [b for b in (journey.get("participation") or {}).get("bands", [])
             if not b.get("insufficient") and b.get("d90")]
    if not bands:
        return None
    order = list(STEP_KO.values())
    rows = [{"구간": _band_label(b["band10"]).replace("백분위 ", ""), "순서": b["band10"], "단계": STEP_KO[k],
             "참여율(%)": round(v * 100, 1), "표본": b["n"]}
            for b in bands for k, v in b["d90"].items() if k in STEP_KO]
    df = pd.DataFrame(rows)
    labels = [_band_label(b).replace("백분위 ", "") for b in range(10)]
    enc = dict(x=alt.X("구간:O", sort=labels, title="직업 안 명성 백분위 구간(오른쪽이 상위)",
                       axis=alt.Axis(labelAngle=0)),
               y=alt.Y("참여율(%):Q", title="최근 90일 참여율(%)", scale=alt.Scale(domain=[0, 100])),
               color=alt.Color("단계:N", title=None, scale=alt.Scale(domain=order, range=SERIES[:4])),
               tooltip=["구간", "단계", alt.Tooltip("참여율(%):Q", format=".1f"), "표본"])
    base = alt.Chart(df).encode(**enc)
    # 네 선이 상위 구간에서 100% 근처로 모여 끝 이름표가 겹친다. 범례와 표로만 구분한다.
    ch = alt.layer(base.mark_line(strokeWidth=2),
                   base.mark_circle(size=64, opacity=1, stroke=SURFACE, strokeWidth=2)
                   ).properties(width="container", height=300)
    return _spec(ch, title="명성 구간별 최근 90일 콘텐츠 참여율",
                 note="직업 × 명성 10구간마다 뽑은 캐릭터의 타임라인. 단계는 차례로 포개지지 않는다(레기온 없이 레이드만 할 수 있음).",
                 columns=["구간", "단계", "참여율(%)", "표본"],
                 rows=df[["구간", "단계", "참여율(%)", "표본"]].values.tolist())


def _weekly_chart(journey: dict) -> dict | None:
    rr = journey.get("rest_return")
    if not rr or not rr.get("weekly_returns"):
        return None
    df = pd.DataFrame(rr["weekly_returns"]).rename(columns={"week_start": "주 시작", "returns_per_1000": "복귀(1천 명당)"})
    line = alt.Chart(df).mark_line(strokeWidth=2, color=BLUE).encode(
        x=alt.X("주 시작:T", title=None, axis=alt.Axis(format="%y-%m")),
        y=alt.Y("복귀(1천 명당):Q", title="주별 복귀(표본 1천 명당)"),
        tooltip=[alt.Tooltip("주 시작:T", format="%Y-%m-%d"), alt.Tooltip("복귀(1천 명당):Q", format=".2f")])
    layers = [line]
    first = date.fromisoformat(df["주 시작"].min())
    last = date.fromisoformat(df["주 시작"].max()) + timedelta(days=6)
    ups = [u for u in rr.get("updates") or [] if first <= date.fromisoformat(u["date"]) <= last]
    if ups:
        # 짧은 이름(첫 마침표 앞)을 두 줄로 번갈아 놓아 겹치지 않게 하고, 전체 이름은 툴팁으로 본다.
        ups = pd.DataFrame([{"업데이트 날짜": u["date"], "업데이트": u["name"], "표시": u["name"].split(".")[0].strip(),
                             "줄": 2 + (i % 2) * 14} for i, u in enumerate(sorted(ups, key=lambda u: u["date"]))])
        layers.append(alt.Chart(ups).mark_rule(color=INK2, strokeWidth=1).encode(
            x="업데이트 날짜:T", tooltip=["업데이트", "업데이트 날짜"]))
        layers.append(alt.Chart(ups).mark_text(align="left", dx=4, fontSize=11, color=INK2, baseline="top").encode(
            x="업데이트 날짜:T", y=alt.Y("줄:Q", scale=None, axis=None), text="표시:N",
            tooltip=["업데이트", "업데이트 날짜"]))
    ch = alt.layer(*layers).properties(width="container", height=260)
    return _spec(ch, title="주별 복귀 수와 큰 업데이트",
                 note="상위권 표본에서 30일 넘게 기록이 없다가 다시 기록이 생긴 횟수(인원 가중). 세로선은 공식 공지의 대규모 업데이트 날짜.",
                 columns=["주 시작", "복귀(1천 명당)"], rows=df[["주 시작", "복귀(1천 명당)"]].values.tolist())


def journey_charts(journey: dict) -> dict[str, dict]:
    out = {"participation": _participation_chart(journey), "weekly": _weekly_chart(journey)}
    return {k: v for k, v in out.items() if v is not None}
