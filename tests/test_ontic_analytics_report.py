import json
import subprocess
import sys
import urllib.error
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


def _clear_all_analytics_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in (
        "ONTIC_PB_URL",
        "ONTIC_PB_ADMIN_TOKEN",
        "ONTIC_PB_ADMIN_EMAIL",
        "ONTIC_PB_ADMIN_PASSWORD",
        "OPS_HUB_EMAIL",
        "OPS_HUB_PASSWORD",
        "OPS_FLOOR_EMAIL",
        "OPS_FLOOR_PASSWORD",
        "ONTIC_OPS_PY",
        "ONTIC_ECS_SSH_REMOTE",
        "ONTIC_ECS_SSH_KEY",
        "ONTIC_PRIVACY_DATA_FILE",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ZONE_ID",
        "ONTIC_ENV_FILE",
        "RESEND_API_KEY",
        "RESEND_FROM",
        "DEBATE_MAIL_FROM",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(oar, "DEFAULT_SECRET_ENV_FILE", tmp_path / "nonexistent_secret.env")
    monkeypatch.setattr(oar, "DEFAULT_PRIVACY_DATA_FILE", tmp_path / "nonexistent_privacy.md")
    monkeypatch.setattr(oar, "kc_get", lambda _service: (None, None))
    monkeypatch.setattr(oar, "probe_pocketbase_health", lambda *_args, **_kwargs: True)
    monkeypatch.chdir(tmp_path)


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
    _clear_all_analytics_env(monkeypatch, tmp_path)

    # Even if partial secrets are set, they must never appear in stdout/stderr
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
    assert "ONTIC_PB_*" in payload["message"]


def test_missing_all_credentials_reports_pb_and_cf_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)
    pb_pwd_sentinel = "pb_secret_pwd_never_leak"
    monkeypatch.setenv("ONTIC_PB_ADMIN_PASSWORD", pb_pwd_sentinel)

    exit_code = oar.main(["--json"])
    assert exit_code == 1
    out = capsys.readouterr()
    assert pb_pwd_sentinel not in (out.out + out.err)
    payload = json.loads(out.out)
    assert payload["status"] == "config_missing"
    assert payload["missing"] == ["ONTIC_PB_ADMIN_EMAIL"]


def test_pocketbase_site_visits_8d_aggregation_and_ip_dedup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ONTIC_PB_URL", "https://new.ontic.top")
    monkeypatch.setenv("ONTIC_PB_ADMIN_EMAIL", "admin@ontic.top")
    monkeypatch.setenv("ONTIC_PB_ADMIN_PASSWORD", "super-secret-password")

    # Build 8 days of records: 2026-11-29 .. 2026-12-06
    # Baseline (7 days): 2 PV / 2 UV per day; 2026-12-06: 25 PV across 21 unique IPs -> triggers surge
    baseline_dates = [
        "2026-11-29",
        "2026-11-30",
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
        "2026-12-05",
    ]
    records_page1: list[dict] = []
    for d in baseline_dates:
        records_page1.append({"created": f"{d} 08:00:00Z", "ip": f"10.0.0.1", "path": "/", "referrer": ""})
        records_page1.append({"created": f"{d} 09:00:00Z", "ip": f"10.0.0.2", "path": "/posts/a/", "referrer": "github.com"})

    records_page2: list[dict] = []
    for i in range(25):
        ip = f"192.168.1.{i % 21}"  # 21 unique IPs, 25 visits
        path = "/posts/stop-memorizing-laws-8b-finetune/" if i < 15 else f"/posts/p{i % 11}/"
        ref = "news.ycombinator.com" if i < 10 else ""
        records_page2.append({"created": "2026-12-06 12:00:00Z", "ip": ip, "path": path, "referrer": ref})

    called_urls: list[str] = []

    def fake_http(url: str, method: str = "GET", headers=None, payload=None, timeout: int = 15):
        called_urls.append(url)
        if url.endswith("/api/collections/_superusers/auth-with-password"):
            # Simulate legacy PocketBase returning 404 so fallback to /api/admins/auth-with-password is tested
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if url.endswith("/api/admins/auth-with-password"):
            assert payload["identity"] == "admin@ontic.top"
            return {"token": "pb_test_token_abc"}
        if "/api/collections/site_visits/records" in url:
            assert headers["Authorization"] == "Bearer pb_test_token_abc"
            if "page=1" in url:
                return {"page": 1, "totalPages": 2, "items": records_page1}
            if "page=2" in url:
                return {"page": 2, "totalPages": 2, "items": records_page2}
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(oar, "_http_json_request", fake_http)

    exit_code = oar.main(["--date", "2026-12-06", "--json"])
    assert exit_code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["source"] == "pocketbase"
    assert payload["report_date"] == "2026-12-06"
    assert payload["is_sunday"] is True
    assert payload["is_surge"] is True

    m = payload["metrics"]
    assert m["yesterday_pv"] == 25
    assert m["yesterday_uv"] == 21
    assert m["avg_7d_pv"] == 2.0
    assert m["avg_7d_uv"] == 2.0
    assert len(m["daily_series"]) == 8
    assert len(m["top_paths"]) <= 10
    assert m["top_paths"][0] == {"path": "/posts/stop-memorizing-laws-8b-finetune/", "views": 15}
    assert m["top_referrers"][0] == {"referrer": "(direct)", "views": 22}
    assert any(r["referrer"] == "news.ycombinator.com" and r["views"] == 10 for r in m["top_referrers"])
    assert any("/api/collections/_superusers/auth-with-password" in u for u in called_urls)
    assert any("/api/admins/auth-with-password" in u for u in called_urls)


def test_pocketbase_priority_over_cloudflare_and_cf_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)
    env_file = tmp_path / "test.env"
    env_file.write_text(
        "\n".join([
            "ONTIC_PB_ADMIN_TOKEN=pb_tok",
            "CLOUDFLARE_API_TOKEN=cf_tok",
            "CLOUDFLARE_ZONE_ID=cf_zone",
        ]),
        encoding="utf-8",
    )
    source, cfg, missing = oar.resolve_analytics_config(env_file=env_file)
    assert source == "pocketbase"
    assert cfg["pb_token"] == "pb_tok"
    assert missing == []

    # Now without PocketBase creds, falls back to Cloudflare
    cf_env = tmp_path / "cf.env"
    cf_env.write_text("CLOUDFLARE_API_TOKEN=cf_tok\nCLOUDFLARE_ZONE_ID=cf_zone\n", encoding="utf-8")
    source2, cfg2, missing2 = oar.resolve_analytics_config(env_file=cf_env)
    assert source2 == "cloudflare"
    assert cfg2["cf_token"] == "cf_tok"
    assert cfg2["cf_zone"] == "cf_zone"
    assert missing2 == []



def test_send_email_mock_smtplib_and_missing_smtp_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)
    for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "SMTP_FROM"):
        monkeypatch.delenv(k, raising=False)

    mock_file = tmp_path / "weekly.json"
    # 2026-12-06 is Sunday, not surging -> [ontic.top 访问周报]
    mock_file.write_text(json.dumps(_make_mock_payload(yesterday_pv=110, yesterday_uv=55)), encoding="utf-8")

    # 1. Missing SMTP config -> does not crash, outputs JSON normally with email_status="config_missing"
    smtp_pass_sentinel = "smtp_secret_pass_never_leak"
    monkeypatch.setenv("SMTP_PASS", smtp_pass_sentinel)
    exit_code = oar.main([
        "--mock-data", str(mock_file),
        "--date", "2026-12-06",
        "--send-email",
        "--to", "happydsz@126.com",
        "--json",
    ])
    assert exit_code == 0
    out = capsys.readouterr()
    assert smtp_pass_sentinel not in (out.out + out.err)
    payload = json.loads(out.out)
    assert payload["status"] == "ok"
    assert payload["email_status"] == "config_missing"
    assert "SMTP_HOST" in payload["email_missing"]

    # 2. Full SMTP config -> mock smtplib.SMTP_SSL sends multipart plain+html email
    sent_messages = []

    class FakeSMTPSSL:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def login(self, user, password):
            assert user == "bot@ontic.top"
            assert password == smtp_pass_sentinel

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setenv("SMTP_HOST", "smtp.126.com")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "bot@ontic.top")
    monkeypatch.setattr(oar.smtplib, "SMTP_SSL", FakeSMTPSSL)

    exit_code2 = oar.main([
        "--mock-data", str(mock_file),
        "--date", "2026-12-06",
        "--send-email",
        "--to", "happydsz@126.com",
        "--json",
    ])
    assert exit_code2 == 0
    payload2 = json.loads(capsys.readouterr().out)
    assert payload2["email_status"] == "sent"
    assert payload2["email_provider"] == "smtp"
    assert payload2["email_to"] == "happydsz@126.com"
    assert len(sent_messages) == 1

    msg = sent_messages[0]
    assert msg["To"] == "happydsz@126.com"
    assert msg["From"] == "bot@ontic.top"
    assert msg["Subject"].startswith("[ontic.top 访问周报]")
    assert msg.is_multipart()
    part_types = [part.get_content_type() for part in msg.walk()]
    assert "text/plain" in part_types
    assert "text/html" in part_types

    # 3. Surge case -> subject uses [ontic.top 流量激增告警]
    surge_file = tmp_path / "surge.json"
    surge_file.write_text(json.dumps(_make_mock_payload(yesterday_pv=140, yesterday_uv=80)), encoding="utf-8")
    exit_code3 = oar.main([
        "--mock-data", str(surge_file),
        "--date", "2026-12-06",
        "--send-email",
        "--to", "happydsz@126.com",
        "--json",
    ])
    assert exit_code3 == 0
    capsys.readouterr()
    assert len(sent_messages) == 2
    assert sent_messages[1]["Subject"].startswith("[ontic.top 流量激增告警]")


def test_kc_get_keychain_parsing_and_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd, capture_output=True, text=True):
        calls.append(cmd)
        if "-w" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="kc-secret-pass\n", stderr="")
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout='keychain: "/Users/test/Library/Keychains/login.keychain-db"\n    "acct"<blob>="admin@ontic.top"\n',
            stderr="",
        )

    monkeypatch.setattr(oar.subprocess, "run", fake_run)
    acct, pw = oar.kc_get("ontic-ops/floorplan-superuser")
    assert acct == "admin@ontic.top"
    assert pw == "kc-secret-pass"
    assert calls[0] == ["security", "find-generic-password", "-s", "ontic-ops/floorplan-superuser"]
    assert calls[1] == ["security", "find-generic-password", "-s", "ontic-ops/floorplan-superuser", "-w"]

    # Non-zero return code -> (None, None)
    monkeypatch.setattr(
        oar.subprocess,
        "run",
        lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 44, stdout="", stderr="not found"),
    )
    assert oar.kc_get("ontic-ops/missing") == (None, None)

    # Missing `security` binary -> (None, None) without raising
    def raise_fnf(*_args, **_kwargs):
        raise FileNotFoundError("security not found")

    monkeypatch.setattr(oar.subprocess, "run", raise_fnf)
    assert oar.kc_get("ontic-ops/floorplan-superuser") == (None, None)


def test_pocketbase_creds_ops_env_and_keychain_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)

    # 1. OPS_FLOOR_EMAIL / OPS_FLOOR_PASSWORD compatibility
    monkeypatch.setenv("OPS_FLOOR_EMAIL", "ops@ontic.top")
    monkeypatch.setenv("OPS_FLOOR_PASSWORD", "ops-pass")
    src, cfg, missing = oar.resolve_analytics_config()
    assert src == "pocketbase"
    assert cfg["pb_email"] == "ops@ontic.top"
    assert cfg["pb_password"] == "ops-pass"
    assert missing == []

    # 2. Keychain fallback when env vars are unset
    monkeypatch.delenv("OPS_FLOOR_EMAIL")
    monkeypatch.delenv("OPS_FLOOR_PASSWORD")
    monkeypatch.setattr(
        oar,
        "kc_get",
        lambda service: ("kc@ontic.top", "kc-pass") if service == "ontic-ops/floorplan-superuser" else (None, None),
    )
    src2, cfg2, missing2 = oar.resolve_analytics_config()
    assert src2 == "pocketbase"
    assert cfg2["pb_email"] == "kc@ontic.top"
    assert cfg2["pb_password"] == "kc-pass"
    assert missing2 == []


def test_send_email_resend_success_and_failure_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)
    mock_file = tmp_path / "weekly.json"
    mock_file.write_text(json.dumps(_make_mock_payload(yesterday_pv=110, yesterday_uv=55)), encoding="utf-8")

    # 1. Resend via Keychain + DEBATE_MAIL_FROM + HTTP 201
    resend_key_sentinel = "re_test_secret_key_never_leak"
    monkeypatch.setattr(
        oar,
        "kc_get",
        lambda service: ("", resend_key_sentinel) if service == "ontic-ops/resend-api-key" else (None, None),
    )
    monkeypatch.setenv("DEBATE_MAIL_FROM", "Ontic Bot <bot@mail.ontic.top>")

    captured_requests: list[tuple[str, dict[str, str], dict]] = []

    class FakeResp:
        def __init__(self, status: int = 201) -> None:
            self.status = status

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self) -> bytes:
            return b'{"id":"email_123"}'

    def fake_urlopen(req, timeout=15):
        headers = {k.lower(): v for k, v in req.header_items()}
        body = json.loads(req.data.decode("utf-8"))
        captured_requests.append((req.full_url, headers, body))
        return FakeResp(201)

    monkeypatch.setattr(oar.urllib.request, "urlopen", fake_urlopen)

    rc = oar.main([
        "--mock-data", str(mock_file),
        "--date", "2026-12-06",
        "--send-email",
        "--to", "happydsz@126.com",
        "--json",
    ])
    assert rc == 0
    out = capsys.readouterr()
    assert resend_key_sentinel not in (out.out + out.err)
    payload = json.loads(out.out)
    assert payload["email_status"] == "sent"
    assert payload["email_provider"] == "resend"
    assert payload["email_to"] == "happydsz@126.com"

    assert len(captured_requests) == 1
    url, headers, body = captured_requests[0]
    assert url == "https://api.resend.com/emails"
    assert headers["authorization"] == f"Bearer {resend_key_sentinel}"
    assert headers["content-type"] == "application/json"
    assert headers["user-agent"] == "ontic-analytics/1.0"
    assert body["from"] == "Ontic Bot <bot@mail.ontic.top>"
    assert body["to"] == ["happydsz@126.com"]
    assert body["subject"].startswith("[ontic.top 访问周报]")
    assert "ontic.top 访问统计报告" in body["text"]
    assert "<html>" in body["html"]

    # 2. Resend HTTP error path (e.g. 403)
    def fake_urlopen_http_err(req, timeout=15):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(oar.urllib.request, "urlopen", fake_urlopen_http_err)
    rc2 = oar.main([
        "--mock-data", str(mock_file),
        "--date", "2026-12-06",
        "--send-email",
        "--to", "happydsz@126.com",
        "--json",
    ])
    assert rc2 == 0
    out2 = capsys.readouterr()
    assert resend_key_sentinel not in (out2.out + out2.err)
    payload2 = json.loads(out2.out)
    assert payload2["email_status"] == "error"
    assert payload2["email_provider"] == "resend"
    assert payload2["email_error"] == "HTTP 403"


def test_ops_py_dynamic_tunnel_fallback_and_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)

    # Simulate direct /api/health failing
    def failing_urlopen(req, timeout=8):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(oar.urllib.request, "urlopen", failing_urlopen)

    marker_file = tmp_path / "tunnel_terminated.txt"
    fake_ops = tmp_path / "ops.py"
    fake_ops.write_text(
        "\n".join([
            "from pathlib import Path",
            "class FakeProc:",
            "    def __init__(self):",
            "        self.terminated = False",
            "    def poll(self):",
            "        return 0 if self.terminated else None",
            "    def terminate(self):",
            "        self.terminated = True",
            f"        Path({str(marker_file)!r}).write_text('terminated', encoding='utf-8')",
            "    def wait(self, timeout=5):",
            "        return 0",
            "_tunnel = {'proc': None}",
            "def api_base(which):",
            "    assert which == 'floor'",
            "    _tunnel['proc'] = FakeProc()",
            "    return 'http://127.0.0.1:18190'",
        ]),
        encoding="utf-8",
    )
    monkeypatch.setenv("ONTIC_OPS_PY", str(fake_ops))
    # Restore real probe_pocketbase_health so it exercises failing_urlopen
    monkeypatch.setattr(
        oar,
        "probe_pocketbase_health",
        lambda pb_url, timeout=8: False,
    )

    seen_urls: list[str] = []

    def fake_http(url: str, method: str = "GET", headers=None, payload=None, timeout: int = 15):
        seen_urls.append(url)
        if url.startswith("http://127.0.0.1:18190/api/collections/site_visits/records"):
            return {"page": 1, "totalPages": 1, "items": []}
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(oar, "_http_json_request", fake_http)

    res = oar.fetch_pocketbase_site_visits(
        {"pb_url": "https://new.ontic.top", "pb_token": "tok"},
        "2026-11-29",
        "2026-12-06",
    )
    assert res["source"] == "pocketbase"
    assert any(u.startswith("http://127.0.0.1:18190/api/collections/site_visits/records") for u in seen_urls)
    assert marker_file.read_text(encoding="utf-8") == "terminated"


def test_pocketbase_creds_hub_priority_over_floorplan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)

    # 1. OPS_HUB_* takes priority over OPS_FLOOR_*
    monkeypatch.setenv("OPS_FLOOR_EMAIL", "floor@ontic.top")
    monkeypatch.setenv("OPS_FLOOR_PASSWORD", "floor-pass")
    monkeypatch.setenv("OPS_HUB_EMAIL", "hub@ontic.top")
    monkeypatch.setenv("OPS_HUB_PASSWORD", "hub-pass")
    src, cfg, _ = oar.resolve_analytics_config()
    assert src == "pocketbase"
    assert cfg["pb_email"] == "hub@ontic.top"
    assert cfg["pb_password"] == "hub-pass"

    # 2. Keychain ontic-ops/hub-superuser takes priority over ontic-ops/floorplan-superuser
    for k in ("OPS_FLOOR_EMAIL", "OPS_FLOOR_PASSWORD", "OPS_HUB_EMAIL", "OPS_HUB_PASSWORD"):
        monkeypatch.delenv(k)

    def fake_kc(service: str):
        if service == "ontic-ops/hub-superuser":
            return ("kc-hub@ontic.top", "kc-hub-pass")
        if service == "ontic-ops/floorplan-superuser":
            return ("kc-floor@ontic.top", "kc-floor-pass")
        return (None, None)

    monkeypatch.setattr(oar, "kc_get", fake_kc)
    src2, cfg2, _ = oar.resolve_analytics_config()
    assert src2 == "pocketbase"
    assert cfg2["pb_email"] == "kc-hub@ontic.top"
    assert cfg2["pb_password"] == "kc-hub-pass"


def test_privacy_data_md_ecs_ip_discovery_filters_private_and_legacy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)

    fake_ops = tmp_path / "ops.py"
    fake_ops.write_text('SSH_REMOTE = "root@198.51.100.20"\n', encoding="utf-8")
    monkeypatch.setenv("ONTIC_OPS_PY", str(fake_ops))

    privacy_md = tmp_path / "privacy-data.md"
    privacy_md.write_text(
        "\n".join([
            "# Servers",
            "local: 127.0.0.1",
            "vpc: 10.0.0.5",
            "lan: 192.168.1.1",
            "docker: 172.17.0.2",
            "legacy_tencent: 198.51.100.20",
            "ecs_prod: 203.0.113.10",
        ]),
        encoding="utf-8",
    )
    monkeypatch.setenv("ONTIC_PRIVACY_DATA_FILE", str(privacy_md))

    assert oar._discover_ecs_ip_from_privacy_file() == "203.0.113.10"


def test_ecs_8202_ssh_tunnel_creation_health_check_and_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)

    privacy_md = tmp_path / "privacy-data.md"
    privacy_md.write_text("ecs: 203.0.113.10\n", encoding="utf-8")
    monkeypatch.setenv("ONTIC_PRIVACY_DATA_FILE", str(privacy_md))
    monkeypatch.setenv("ONTIC_ECS_SSH_KEY", str(tmp_path / "id_ed25519"))
    monkeypatch.setattr(oar, "_find_free_local_port", lambda: 48202)
    monkeypatch.setattr(
        oar,
        "probe_pocketbase_health",
        lambda url, timeout=8: url.startswith("http://127.0.0.1:48202"),
    )

    popen_calls: list[list[str]] = []

    class FakeSSHProc:
        def __init__(self) -> None:
            self.terminated = False

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self) -> None:
            self.terminated = True

        def wait(self, timeout: int = 5) -> int:
            return 0

    fake_proc = FakeSSHProc()

    def fake_popen(cmd, **_kwargs):
        popen_calls.append(cmd)
        return fake_proc

    monkeypatch.setattr(oar.subprocess, "Popen", fake_popen)

    seen_urls: list[str] = []

    def fake_http(url: str, method: str = "GET", headers=None, payload=None, timeout: int = 15):
        seen_urls.append(url)
        return {"page": 1, "totalPages": 1, "items": []}

    monkeypatch.setattr(oar, "_http_json_request", fake_http)

    res = oar.fetch_pocketbase_site_visits(
        {"pb_url": "https://new.ontic.top", "pb_token": "tok"},
        "2026-11-29",
        "2026-12-06",
    )
    assert res["source"] == "pocketbase"
    assert len(popen_calls) == 1
    assert "127.0.0.1:48202:127.0.0.1:8202" in popen_calls[0]
    assert "root@203.0.113.10" in popen_calls[0]
    assert any(u.startswith("http://127.0.0.1:48202/api/collections/site_visits/records") for u in seen_urls)
    assert fake_proc.terminated is True


def test_ecs_8202_ssh_tunnel_failure_falls_back_to_ops_py(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_all_analytics_env(monkeypatch, tmp_path)

    monkeypatch.setenv("ONTIC_ECS_SSH_REMOTE", "root@203.0.113.10")
    monkeypatch.setattr(oar, "_find_free_local_port", lambda: 48203)
    monkeypatch.setattr(oar, "probe_pocketbase_health", lambda *_a, **_kw: False)

    class ExitedSSHProc:
        def __init__(self) -> None:
            self.terminated = False

        def poll(self):
            return 255

        def terminate(self) -> None:
            self.terminated = True

        def wait(self, timeout: int = 5) -> int:
            return 255

    monkeypatch.setattr(oar.subprocess, "Popen", lambda *_a, **_kw: ExitedSSHProc())

    fake_ops = tmp_path / "ops.py"
    fake_ops.write_text(
        "\n".join([
            "_tunnel = {'proc': None}",
            "def api_base(which):",
            "    return 'http://127.0.0.1:18190'",
        ]),
        encoding="utf-8",
    )
    monkeypatch.setenv("ONTIC_OPS_PY", str(fake_ops))

    resolved_url, handle = oar.resolve_pocketbase_url("https://new.ontic.top")
    assert resolved_url == "http://127.0.0.1:18190"
    oar._cleanup_tunnel_handle(handle)
