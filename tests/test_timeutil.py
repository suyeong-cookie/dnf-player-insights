from datetime import datetime, timedelta, timezone

from dnfi.timeutil import KST, fmt_api, windows_back


def test_windows_back_kst_and_span():
    end = datetime(2026, 12, 3, 5, 20, tzinfo=timezone.utc)  # Actions 의 UTC 시각
    ws = windows_back(end, days=365)
    assert ws[0][1] == datetime(2026, 12, 3, 14, 20, tzinfo=KST)
    assert all((e - s) <= timedelta(days=90) for s, e in ws)
    assert ws[-1][0] <= ws[0][1] - timedelta(days=365)
    assert all(ws[i][0] == ws[i + 1][1] for i in range(len(ws) - 1))
    assert all(s.tzinfo is not None and s.utcoffset() == timedelta(hours=9) for s, _ in ws)


def test_windows_back_short_period_single_window():
    end = datetime(2026, 12, 3, 14, 20, tzinfo=KST)
    ws = windows_back(end, days=90)
    assert ws == [(end - timedelta(days=90), end)]


def test_fmt_api_converts_to_kst():
    assert fmt_api(datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)) == "20261203T0300"
