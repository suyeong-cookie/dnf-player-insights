import pandas as pd

from dnfi.segments import add_segments, stratified_sample


def frame(unit, fames, role="dealer", start=0):
    return pd.DataFrame({"character_id": [f"{unit}{start + i}" for i in range(len(fames))],
                         "unit_key": unit, "role": role, "fame": list(fames)})


def test_segments_on_1_to_100():
    df = add_segments(frame("A", range(1, 101)))
    top = df[df.segment == "top"].fame
    mid = df[df.segment == "mid"].fame
    assert sorted(top) == list(range(91, 101))
    assert sorted(mid) == list(range(41, 61))
    assert (df.segment == "other").sum() == 70
    assert df.band10.value_counts().sort_index().tolist() == [10] * 10
    assert df.loc[df.fame == 1, "band10"].item() == 0 and df.loc[df.fame == 100, "band10"].item() == 9


def test_global_top_by_role():
    df = pd.concat([frame("A", range(1, 101)), frame("B", range(1001, 1101)),
                    frame("C", range(1, 51), role="buffer")], ignore_index=True)
    out = add_segments(df)
    dealers_top = out[(out.role == "dealer") & out.global_top]
    assert len(dealers_top) == 20 and set(dealers_top.unit_key) == {"B"}
    buf_top = out[(out.role == "buffer") & out.global_top]
    assert len(buf_top) == 5
    # 직업 안 세그먼트는 단위마다 따로
    assert (out[(out.unit_key == "A")].segment == "top").sum() == 10


def test_stratified_sample_seeded():
    df = add_segments(pd.concat([frame("A", range(1, 101)), frame("B", range(1, 6))], ignore_index=True))
    s1 = stratified_sample(df, ["unit_key", "segment"], n=3, seed=7)
    s2 = stratified_sample(df, ["unit_key", "segment"], n=3, seed=7)
    assert s1.character_id.tolist() == s2.character_id.tolist()
    counts = s1.groupby(["unit_key", "segment"]).size().to_dict()
    assert counts[("A", "top")] == 3 and counts[("A", "mid")] == 3
    assert sum(v for (u, _), v in counts.items() if u == "B") == 5  # 작은 칸은 전부(B 는 5명)


def test_add_weights_population_over_sample():
    from dnfi.segments import add_weights
    df = add_segments(pd.concat([frame("A", range(1, 101)), frame("B", range(1, 11))], ignore_index=True))
    s = stratified_sample(df, ["unit_key"], n=5, seed=1)
    w = add_weights(s, df, ["unit_key"])
    assert set(w.loc[w.unit_key == "A", "weight"]) == {20.0}   # 100명 중 5명
    assert set(w.loc[w.unit_key == "B", "weight"]) == {2.0}    # 10명 중 5명
