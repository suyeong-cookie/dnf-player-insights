import pytest

from dnfi.config import load_settings


def test_env_overrides_and_dotenv_fill(tmp_path):
    dot = tmp_path / ".env"
    dot.write_text("NEOPLE_API_KEY=fromfile\nANTHROPIC_API_KEY=a1\n# 주석\n", encoding="utf-8")
    s = load_settings({"NEOPLE_API_KEY": "fromenv", "DNFI_RATE": "30", "DNFI_WORKERS": "4"}, dotenv=dot)
    assert s.neople_api_key == "fromenv"
    assert s.anthropic_api_key == "a1"
    assert s.rate_per_sec == 30.0
    assert s.workers == 4


def test_defaults_without_dotenv(tmp_path):
    s = load_settings({}, dotenv=tmp_path / "없음.env")
    assert s.neople_api_key is None
    assert s.rate_per_sec == 20.0
    assert s.min_n == 20
    assert s.gap_days == 30 and s.gap_sensitivity == (14, 60)


def test_rate_cap_50():
    with pytest.raises(ValueError):
        load_settings({"DNFI_RATE": "51"}, dotenv=None)
