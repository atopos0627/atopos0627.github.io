import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ontic_analytics_report as oar


def _make_mock_payload(yesterday_pv: int, yesterday_uv: int, baseline_pv: int = 100, baseline_uv: int = 50, report_date: str = "2026-12-06") -> dict:
    # 2026-12-06 is a Sunday
    dates = [
        "2026-11-29",
        "2026-11-30",
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
    ]
    daily = [{"date": d, "pv": baseline_pv, "uv": baseline_uv} for d in dates]
    daily.append({"date": report_date, "pv": yesterday_pv, "uv": yesterday_uv})
    return {
        "daily": daily,
        "top_paths": [
            {"path": "/posts/stop-memorizing-laws-8b-finetune/", "views": 120},
            {"path": "/", "views": 85},
        ],
        "top_referrers": [
            {"referrer": "github.com", "views": 42},
            {"referrer": "(direct)", "views": 38},
        ],
        "top_countries": [
            {"country": "CN", "views": 150},
            {"country": "US", "views": 30},
        ],
    }


def test_weekly_summary_and_markdown_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mock_file = tmp_path / "mock.json"
    md_file = tmp_path / "report.md"
    mock_file.write_text(json.dumps(_make_mock_payload(yesterday_pv=110, yesterday_uv=55)), encoding="utf-8")

    exit_code = oar.main([
        "--mock-data", str(mock_file),
        "--output-md", str(md_file),
        "--date", "2026-12-06",
        "--json",
    ])
    assert exit_code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["report_date"] == "2026-12-06"
    assert payload["is_sunday"] is True
    assert payload["is_surge"] is False
    assert payload["metrics"]["yesterday_pv"] == 110
    assert payload["metrics"]["yesterday_uv"] == 55
    assert payload["metrics"]["avg_7d_pv"] == 100.0
    assert payload["metrics"]["avg_7d_uv"] == 50.0
    assert payload["metrics"]["total_7d_pv"] == 700
    assert payload["metrics"]["total_7d_uv"] == 350

    assert md_file.is_file()
    md_text = md_file.read_text(encoding="utf-8")
    assert "/posts/stop-memorizing-laws-8b-finetune/" in md_text
    assert "github.com" in md_text
    assert "CN" in md_text


def test_surge_triggered_when_above_ratio_and_min_visits(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mock_file = tmp_path / "surge.json"
    # Baseline UV = 50, yesterday UV = 80 (>= 1.5 * 50 = 75 and >= 20)
    mock_file.write_text(json.dumps(_make_mock_payload(yesterday_pv=140, yesterday_uv=80)), encoding="utf-8")

    exit_code = oar.main([
        "--mock-data", str(mock_file),
        "--date", "2026-12-06",
        "--surge-ratio", "1.5",
        "--min-surge-visits", "20",
        "--json",
    ])
    assert exit_code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["is_surge"] is True
    assert payload["metrics"]["is_uv_surge"] is True
    assert "触发激增" in payload["markdown_report"]


def test_low_base_fluctuation_does_not_false_positive(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mock_file = tmp_path / "low_base.json"
    # Baseline UV = 1, yesterday UV = 3 (3x ratio, but < min_surge_visits=20)
    mock_file.write_text(
        json.dumps(_make_mock_payload(yesterday_pv=5, yesterday_uv=3, baseline_pv=2, baseline_uv=1)),
        encoding="utf-8",
    )

    exit_code = oar.main([
        "--mock-data", str(mock_file),
        "--date", "2026-12-06",
        "--surge-ratio", "1.5",
        "--min-surge-visits", "20",
        "--json",
    ])
    assert exit_code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["is_surge"] is False
    assert payload["metrics"]["is_uv_surge"] is False
    assert payload["metrics"]["is_pv_surge"] is False


def test_missing_credentials_fail_closed_without_secret_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ZONE_ID", raising=False)
    monkeypatch.delenv("ONTIC_ENV_FILE", raising=False)
    monkeypatch.chdir(tmp_path)

    # Even if one secret is set, it must never appear in stdout/stderr
    secret_sentinel = "cf_super_secret_token_do_not_leak_12345"
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", secret_sentinel)

    exit_code = oar.main(["--json"])
    assert exit_code != 0

    out = capsys.readouterr()
    combined = out.out + out.err
    assert secret_sentinel not in combined
    payload = json.loads(out.out)
    assert payload["status"] == "config_missing"
    assert payload["missing"] == ["CLOUDFLARE_ZONE_ID"]
