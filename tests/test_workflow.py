from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "daily.yml"


def load():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def steps(wf):
    return [s for job in wf["jobs"].values() for s in job.get("steps", [])]


def test_schedule_and_manual_trigger():
    on = load()[True]  # YAML 1.1 에서 on 은 True 로 읽힌다
    assert on["schedule"][0]["cron"] == "0 18 * * *"
    assert "workflow_dispatch" in on


def test_no_raw_artifacts():
    for s in steps(load()):
        uses = s.get("uses", "")
        assert "upload-artifact" not in uses.replace("upload-pages-artifact", "")
        assert "data/raw" not in str(s.get("with", {}))
        assert "cache" not in uses


def test_raw_removed_always():
    rm = [s for s in steps(load()) if "rm -rf data/raw" in s.get("run", "")]
    assert rm and all(s.get("if") == "always()" for s in rm)


def test_only_public_data_committed():
    adds = [line.strip() for s in steps(load()) for line in s.get("run", "").splitlines()
            if line.strip().startswith("git add")]
    assert adds == ["git add public/data"]


def test_secret_only_via_env():
    text = WF.read_text(encoding="utf-8")
    for line in text.splitlines():
        if "secrets." in line:
            assert line.strip().split(":")[0] in {"NEOPLE_API_KEY", "ANTHROPIC_API_KEY"}, line


def test_daily_runs_report_with_claude_key():
    run_steps = [s for s in steps(load()) if "python -m dnfi run" in s.get("run", "")]
    assert run_steps and "--stages collect,analyze,report" in run_steps[0]["run"]
    assert run_steps[0]["env"]["ANTHROPIC_API_KEY"] == "${{ secrets.ANTHROPIC_API_KEY }}"
