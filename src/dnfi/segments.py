"""세그먼트: 직업·역할 안 명성 백분위로 상위권(>0.9)·중위권(0.4~0.6]. 쏠림 지수용 전체 상위권은 역할 안 백분위."""
from __future__ import annotations

import numpy as np
import pandas as pd


def add_segments(census: pd.DataFrame) -> pd.DataFrame:
    df = census.copy()
    df["pct"] = df.groupby(["unit_key", "role"])["fame"].rank(pct=True, method="max")
    df["band10"] = np.minimum(9, (df["pct"] * 10 - 1e-9).astype(int)).clip(lower=0)
    df["segment"] = np.select([df["pct"] > 0.90, (df["pct"] > 0.40) & (df["pct"] <= 0.60)], ["top", "mid"], "other")
    df["global_pct"] = df.groupby("role")["fame"].rank(pct=True, method="max")
    df["global_top"] = df["global_pct"] > 0.90
    return df


def stratified_sample(df: pd.DataFrame, by: list[str], n: int, seed: int) -> pd.DataFrame:
    parts = []
    for _, g in df.groupby(by, sort=True):
        parts.append(g if len(g) <= n else g.sample(n=n, random_state=seed))
    if not parts:
        return df.iloc[0:0].copy()
    return pd.concat(parts).reset_index(drop=True)


def add_weights(sample: pd.DataFrame, population: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """층마다 (전체 인원 ÷ 뽑은 인원)을 weight 로 붙인다. 층별로 같은 수를 뽑았을 때 실제 인원 비율로 되돌리기 위함."""
    pop = population.groupby(by).size().rename("_pop")
    got = sample.groupby(by).size().rename("_got")
    out = sample.join(pop, on=by).join(got, on=by)
    out["weight"] = out["_pop"] / out["_got"]
    return out.drop(columns=["_pop", "_got"])
