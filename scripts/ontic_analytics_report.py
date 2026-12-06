#!/usr/bin/env python3
"""Deterministic analytics report CLI for ontic.top (PocketBase site_visits + Cloudflare fallback)."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import importlib.util
import json
import os
import re
import smtplib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any

CLOUDFLARE_GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"
DEFAULT_PB_URL = "https://api.ontic.top"
KC_PB_SERVICES = ("ontic-ops/hub-superuser", "ontic-ops/floorplan-superuser")
KC_RESEND_SERVICE = "ontic-ops/resend-api-key"
RESEND_API_URL = "https://api.resend.com/emails"
DEFAULT_RESEND_FROM = "ontic.top <noreply@mail.ontic.top>"
_FILE_PARENTS = Path(__file__).resolve().parents
DEFAULT_SECRET_ENV_FILE = (
    _FILE_PARENTS[3] / "mySecret" / ".env"
    if len(_FILE_PARENTS) > 3
    else Path(".env")
)
DEFAULT_PRIVACY_DATA_FILE = (
    _FILE_PARENTS[3] / "mySecret" / "privacy-data.md"
    if len(_FILE_PARENTS) > 3
    else Path("/Volumes/orca_workspace/mySecret/privacy-data.md")
)


def kc_get(service: str) -> tuple[str | None, str | None]:
    """Read (account, password) from macOS Keychain; return (None, None) on failure."""
    try:
        meta = subprocess.run(
            ["security", "find-generic-password", "-s", service],
            capture_output=True,
            text=True,
        )
        if meta.returncode != 0:
            return None, None
        match = re.search(r'"acct"<blob>="(.*)"', meta.stdout)
        pw = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-w"],
            capture_output=True,
            text=True,
        )
        if pw.returncode != 0:
            return None, None
        return (match.group(1) if match else ""), pw.stdout.rstrip("\n")
    except (FileNotFoundError, OSError):
        return None, None


def load_env_file(path: Path) -> dict[str, str]:
    """Parse simple KEY=VALUE lines from an env file without executing it."""
    parsed: dict[str, str] = {}
    if not path.is_file():
        return parsed
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            parsed[key] = value
    return parsed


def _resolve_env_map(keys: tuple[str, ...], env_file: Path | None = None) -> dict[str, str]:
    """Resolve requested keys from process env and candidate .env files."""
    resolved: dict[str, str] = {k: os.environ.get(k, "").strip() for k in keys}

    candidate_files: list[Path] = []
    if env_file is not None:
        candidate_files.append(env_file)
    env_override = os.environ.get("ONTIC_ENV_FILE", "").strip()
    if env_override:
        candidate_files.append(Path(env_override))
    candidate_files.append(DEFAULT_SECRET_ENV_FILE)
    candidate_files.append(Path(".env"))

    for path in candidate_files:
        if all(resolved.values()):
            break
        loaded = load_env_file(path)
        for key in keys:
            if not resolved[key]:
                resolved[key] = loaded.get(key, "").strip()
    return resolved


def resolve_analytics_config(env_file: Path | None = None) -> tuple[str | None, dict[str, str], list[str]]:
    """Resolve analytics source with PocketBase priority and Cloudflare fallback.

    Never logs or returns secret values in error metadata.
    """
    keys = (
        "ONTIC_PB_URL",
        "ONTIC_PB_ADMIN_TOKEN",
        "ONTIC_PB_ADMIN_EMAIL",
        "ONTIC_PB_ADMIN_PASSWORD",
        "OPS_HUB_EMAIL",
        "OPS_HUB_PASSWORD",
        "OPS_FLOOR_EMAIL",
        "OPS_FLOOR_PASSWORD",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ZONE_ID",
    )
    vals = _resolve_env_map(keys, env_file=env_file)

    pb_url = (vals["ONTIC_PB_URL"] or DEFAULT_PB_URL).rstrip("/")
    pb_token = vals["ONTIC_PB_ADMIN_TOKEN"]
    pb_email = ""
    pb_password = ""
    for email_key, pass_key in (
        ("ONTIC_PB_ADMIN_EMAIL", "ONTIC_PB_ADMIN_PASSWORD"),
        ("OPS_HUB_EMAIL", "OPS_HUB_PASSWORD"),
        ("OPS_FLOOR_EMAIL", "OPS_FLOOR_PASSWORD"),
    ):
        if vals[email_key] and vals[pass_key]:
            pb_email = vals[email_key]
            pb_password = vals[pass_key]
            break
    else:
        pb_email = vals["ONTIC_PB_ADMIN_EMAIL"] or vals["OPS_HUB_EMAIL"] or vals["OPS_FLOOR_EMAIL"]
        pb_password = vals["ONTIC_PB_ADMIN_PASSWORD"] or vals["OPS_HUB_PASSWORD"] or vals["OPS_FLOOR_PASSWORD"]

    if not pb_token and not (pb_email and pb_password):
        for service in KC_PB_SERVICES:
            kc_email, kc_password = kc_get(service)
            if kc_email and kc_password:
                if not pb_email:
                    pb_email = kc_email
                if not pb_password:
                    pb_password = kc_password
                break

    if pb_token or (pb_email and pb_password):
        return (
            "pocketbase",
            {
                "pb_url": pb_url,
                "pb_token": pb_token,
                "pb_email": pb_email,
                "pb_password": pb_password,
            },
            [],
        )

    cf_token = vals["CLOUDFLARE_API_TOKEN"]
    cf_zone = vals["CLOUDFLARE_ZONE_ID"]
    if cf_token and cf_zone:
        return (
            "cloudflare",
            {
                "cf_token": cf_token,
                "cf_zone": cf_zone,
            },
            [],
        )

    missing: list[str] = []
    if cf_token and not cf_zone:
        missing.append("CLOUDFLARE_ZONE_ID")
    elif cf_zone and not cf_token:
        missing.append("CLOUDFLARE_API_TOKEN")
    elif pb_email and not pb_password:
        missing.append("ONTIC_PB_ADMIN_PASSWORD")
    elif pb_password and not pb_email:
        missing.append("ONTIC_PB_ADMIN_EMAIL")
    else:
        missing.extend(["ONTIC_PB_ADMIN_TOKEN", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ZONE_ID"])

    return None, {}, missing


def _http_json_request(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """Execute an HTTP JSON request using stdlib urllib."""
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"User-Agent": "ontic-analytics-report/1.0"}
    if headers:
        req_headers.update(headers)
    if payload is not None and "Content-Type" not in req_headers:
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def authenticate_pocketbase(pb_url: str, email: str, password: str) -> str:
    """Authenticate against PocketBase superusers (v0.23+) or legacy admins endpoint."""
    endpoints = (
        f"{pb_url}/api/collections/_superusers/auth-with-password",
        f"{pb_url}/api/admins/auth-with-password",
    )
    last_http_error: int | None = None
    for idx, endpoint in enumerate(endpoints):
        try:
            resp = _http_json_request(
                endpoint,
                method="POST",
                payload={"identity": email, "password": password},
            )
            token = str(resp.get("token") or "").strip()
            if not token:
                raise RuntimeError("PocketBase authentication response missing token")
            return token
        except urllib.error.HTTPError as exc:
            last_http_error = exc.code
            if exc.code in (404, 405) and idx == 0:
                continue
            raise RuntimeError(f"PocketBase authentication HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"PocketBase authentication network error: {exc.reason}") from exc

    raise RuntimeError(f"PocketBase authentication HTTP {last_http_error or 'error'}")


def probe_pocketbase_health(pb_url: str, timeout: int = 8) -> bool:
    """Return True if PocketBase /api/health responds HTTP 200 within timeout."""
    health_url = f"{pb_url.rstrip('/')}/api/health"
    req = urllib.request.Request(
        health_url,
        headers={"User-Agent": "ontic-analytics-report/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return getattr(resp, "status", 200) == 200
    except Exception:
        return False


def _default_ops_py_path() -> Path | None:
    env_path = os.environ.get("ONTIC_OPS_PY", "").strip()
    if env_path:
        return Path(env_path)
    if len(_FILE_PARENTS) > 2:
        return _FILE_PARENTS[2] / "tools" / "ops.py"
    return None


def _terminate_proc(proc: Any) -> None:
    """Safely terminate a subprocess without raising."""
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _cleanup_ops_tunnel(ops_mod: Any) -> None:
    """Terminate any SSH tunnel subprocess opened by dynamically loaded ops.py."""
    if ops_mod is None:
        return
    tunnel = getattr(ops_mod, "_tunnel", None)
    if not isinstance(tunnel, dict):
        return
    proc = tunnel.get("proc")
    if proc is None:
        return
    try:
        _terminate_proc(proc)
    finally:
        tunnel["proc"] = None


def _is_private_or_reserved_ipv4(ip: str) -> bool:
    """Return True if ip is invalid or in private/loopback/reserved ranges."""
    parts = ip.split(".")
    if len(parts) != 4:
        return True
    try:
        octets = [int(p) for p in parts]
    except ValueError:
        return True
    if any(o < 0 or o > 255 for o in octets):
        return True
    a, b, _, _ = octets
    if a in (0, 10, 127, 172):
        return True
    if a == 192 and b == 168:
        return True
    return False


def _ops_excluded_ips() -> set[str]:
    """Collect any legacy IPs mentioned in ops.py so they are not picked as ECS host."""
    ops_path = _default_ops_py_path()
    if ops_path is None or not ops_path.is_file():
        return set()
    try:
        text = ops_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return set()
    return set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text))


def _discover_ecs_ip_from_privacy_file() -> str | None:
    """Parse first non-private, non-legacy public IPv4 from privacy-data.md in memory."""
    override = os.environ.get("ONTIC_PRIVACY_DATA_FILE", "").strip()
    privacy_path = Path(override) if override else DEFAULT_PRIVACY_DATA_FILE
    if not privacy_path.is_file():
        return None
    try:
        text = privacy_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None

    excluded = _ops_excluded_ips()
    for candidate in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text):
        if candidate in excluded:
            continue
        if not _is_private_or_reserved_ipv4(candidate):
            return candidate
    return None


def _find_free_local_port() -> int:
    """Allocate an ephemeral free TCP port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_ecs_ssh_tunnel(
    ssh_remote: str,
    ssh_key: str,
    remote_port: int = 8202,
    timeout_sec: float = 15.0,
) -> tuple[str | None, Any | None]:
    """Start temporary SSH tunnel to ECS 127.0.0.1:8202 and verify /api/health returns 200."""
    local_port = _find_free_local_port()
    cmd = [
        "ssh",
        "-N",
        "-i",
        ssh_key,
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "BatchMode=yes",
        "-o",
        "ServerAliveInterval=20",
        "-L",
        f"127.0.0.1:{local_port}:127.0.0.1:{remote_port}",
        ssh_remote,
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except OSError:
        return None, None

    tunnel_url = f"http://127.0.0.1:{local_port}"
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            _terminate_proc(proc)
            return None, None
        if probe_pocketbase_health(tunnel_url, timeout=2):
            return tunnel_url, proc
        time.sleep(0.3)

    _terminate_proc(proc)
    return None, None


def resolve_pocketbase_url(pb_url: str) -> tuple[str, Any | None]:
    """Probe pb_url /api/health; if unreachable, try ECS 8202 SSH tunnel, then ops.py."""
    base = pb_url.rstrip("/")
    if probe_pocketbase_health(base, timeout=8):
        return base, None

    # 1. Prefer Aliyun ECS ontic-hub (127.0.0.1:8202) SSH tunnel
    ssh_remote = os.environ.get("ONTIC_ECS_SSH_REMOTE", "").strip()
    if not ssh_remote:
        ecs_ip = _discover_ecs_ip_from_privacy_file()
        if ecs_ip:
            ssh_remote = f"root@{ecs_ip}"
    if ssh_remote:
        ssh_key = os.environ.get("ONTIC_ECS_SSH_KEY", "").strip() or str(Path.home() / ".ssh" / "id_ed25519")
        tunnel_url, proc = _start_ecs_ssh_tunnel(ssh_remote, ssh_key, remote_port=8202)
        if tunnel_url is not None and proc is not None:
            return tunnel_url, {"proc": proc}

    # 2. Fallback to parent tools/ops.py
    ops_path = _default_ops_py_path()
    if ops_path is None or not ops_path.is_file():
        return base, None

    spec = importlib.util.spec_from_file_location("ontic_ops_dynamic", ops_path)
    if spec is None or spec.loader is None:
        return base, None

    ops_mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(ops_mod)
        tunnel_base = str(ops_mod.api_base("floor")).rstrip("/")
        return tunnel_base, ops_mod
    except Exception:
        _cleanup_ops_tunnel(ops_mod)
        return base, None


def _cleanup_tunnel_handle(handle: Any) -> None:
    """Clean up either a direct SSH Popen handle dict or a dynamically loaded ops module."""
    if handle is None:
        return
    if isinstance(handle, dict):
        proc = handle.get("proc")
        try:
            _terminate_proc(proc)
        finally:
            handle["proc"] = None
        return
    _cleanup_ops_tunnel(handle)


def fetch_pocketbase_site_visits(
    config: dict[str, str],
    since_date: str,
    until_date: str,
    per_page: int = 200,
) -> dict[str, Any]:
    """Fetch paginated site_visits records from PocketBase for [since_date, until_date]."""
    pb_url, tunnel_handle = resolve_pocketbase_url(config["pb_url"])
    try:
        token = config.get("pb_token", "").strip()
        if not token:
            token = authenticate_pocketbase(pb_url, config["pb_email"], config["pb_password"])

        filter_expr = f"created>='{since_date} 00:00:00' && created<='{until_date} 23:59:59'"
        records: list[dict[str, Any]] = []
        page = 1

        while True:
            query = urllib.parse.urlencode(
                {
                    "filter": filter_expr,
                    "sort": "-created",
                    "perPage": per_page,
                    "page": page,
                }
            )
            url = f"{pb_url}/api/collections/site_visits/records?{query}"
            try:
                resp = _http_json_request(
                    url,
                    method="GET",
                    headers={"Authorization": f"Bearer {token}"},
                )
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"PocketBase site_visits HTTP {exc.code}") from exc
            except urllib.error.URLError as exc:
                raise RuntimeError(f"PocketBase site_visits network error: {exc.reason}") from exc

            items = resp.get("items") or []
            if not isinstance(items, list):
                break
            records.extend(items)

            total_pages = int(resp.get("totalPages") or 1)
            if page >= total_pages or not items:
                break
            page += 1

        return {
            "source": "pocketbase",
            "since_date": since_date,
            "until_date": until_date,
            "records": records,
        }
    finally:
        _cleanup_tunnel_handle(tunnel_handle)


def build_graphql_payload(zone_id: str, since_date: str, until_date: str) -> dict[str, Any]:
    """Build Cloudflare GraphQL query payload for 8-day traffic and breakdowns."""
    query = """
    query OnticAnalytics($zoneTag: String!, $since: Date!, $until: Date!) {
      viewer {
        zones(filter: { zoneTag: $zoneTag }) {
          httpRequests1dGroups(
            limit: 14,
            filter: { date_geq: $since, date_leq: $until },
            orderBy: [date_ASC]
          ) {
            dimensions { date }
            sum {
              requests
              pageViews
              countryMap {
                clientCountryName
                requests
              }
            }
            uniq {
              uniques
            }
          }
          rumPageloadEventsAdaptiveGroups(
            limit: 20,
            filter: { date_geq: $since, date_leq: $until },
            orderBy: [count_DESC]
          ) {
            count
            dimensions {
              requestPath
              refererHost
            }
          }
        }
      }
    }
    """.strip()
    return {
        "query": query,
        "variables": {
            "zoneTag": zone_id,
            "since": since_date,
            "until": until_date,
        },
    }


def fetch_cloudflare_analytics(
    token: str, zone_id: str, since_date: str, until_date: str
) -> dict[str, Any]:
    """Fetch analytics from Cloudflare GraphQL API using stdlib urllib."""
    payload = build_graphql_payload(zone_id, since_date, until_date)
    try:
        raw = _http_json_request(
            CLOUDFLARE_GRAPHQL_URL,
            method="POST",
            headers={"Authorization": f"Bearer {token}"},
            payload=payload,
        )
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Cloudflare API HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cloudflare API network error: {exc.reason}") from exc

    if raw.get("errors"):
        messages = [str(e.get("message", "unknown error")) for e in raw["errors"]]
        raise RuntimeError("Cloudflare GraphQL error: " + "; ".join(messages))
    return raw


def _normalize_pocketbase_records(raw: dict[str, Any]) -> dict[str, Any]:
    """Aggregate PocketBase site_visits records into daily PV/UV and top breakdowns."""
    daily_pv: dict[str, int] = {}
    daily_ips: dict[str, set[str]] = {}
    path_totals: dict[str, int] = {}
    ref_totals: dict[str, int] = {}

    since_str = str(raw.get("since_date") or "").strip()
    until_str = str(raw.get("until_date") or "").strip()
    if since_str and until_str:
        cur = dt.date.fromisoformat(since_str)
        end = dt.date.fromisoformat(until_str)
        while cur <= end:
            d = cur.isoformat()
            daily_pv[d] = 0
            daily_ips[d] = set()
            cur += dt.timedelta(days=1)

    for rec in raw.get("records") or []:
        created = str(rec.get("created") or "").strip()
        date_str = created[:10]
        if len(date_str) == 10:
            daily_pv[date_str] = daily_pv.get(date_str, 0) + 1
            ips = daily_ips.setdefault(date_str, set())
            ip = str(rec.get("ip") or "").strip()
            if ip:
                ips.add(ip)

        req_path = str(rec.get("path") or "/").strip() or "/"
        ref = str(rec.get("referrer") or "").strip() or "(direct)"
        path_totals[req_path] = path_totals.get(req_path, 0) + 1
        ref_totals[ref] = ref_totals.get(ref, 0) + 1

    daily = [
        {"date": d, "pv": daily_pv[d], "uv": len(daily_ips.get(d, set()))}
        for d in sorted(daily_pv.keys())
    ]
    top_paths = [
        {"path": k, "views": v}
        for k, v in sorted(path_totals.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]
    top_referrers = [
        {"referrer": k, "views": v}
        for k, v in sorted(ref_totals.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]
    return {
        "daily": daily,
        "top_paths": top_paths,
        "top_referrers": top_referrers,
        "top_countries": [],
    }


def normalize_analytics_data(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize mock JSON, PocketBase site_visits, or Cloudflare GraphQL response."""
    if raw.get("source") == "pocketbase" or "records" in raw:
        return _normalize_pocketbase_records(raw)

    if "daily" in raw and isinstance(raw["daily"], list):
        daily = [
            {
                "date": str(item["date"]),
                "pv": int(item.get("pv", 0)),
                "uv": int(item.get("uv", 0)),
            }
            for item in raw["daily"]
        ]
        return {
            "daily": sorted(daily, key=lambda d: d["date"]),
            "top_paths": [
                {"path": str(x["path"]), "views": int(x.get("views", 0))}
                for x in raw.get("top_paths", [])
            ],
            "top_referrers": [
                {"referrer": str(x["referrer"]), "views": int(x.get("views", 0))}
                for x in raw.get("top_referrers", [])
            ],
            "top_countries": [
                {"country": str(x["country"]), "views": int(x.get("views", 0))}
                for x in raw.get("top_countries", [])
            ],
        }

    zones = ((raw.get("data") or {}).get("viewer") or {}).get("zones") or []
    zone = zones[0] if zones else {}

    daily_rows: list[dict[str, Any]] = []
    country_totals: dict[str, int] = {}
    for group in zone.get("httpRequests1dGroups") or []:
        date_str = str((group.get("dimensions") or {}).get("date", ""))
        sums = group.get("sum") or {}
        uniq = group.get("uniq") or {}
        pv = int(sums.get("pageViews") or sums.get("requests") or 0)
        uv = int(uniq.get("uniques") or 0)
        if date_str:
            daily_rows.append({"date": date_str, "pv": pv, "uv": uv})
        for c in sums.get("countryMap") or []:
            name = str(c.get("clientCountryName") or "Unknown")
            country_totals[name] = country_totals.get(name, 0) + int(c.get("requests") or 0)

    path_totals: dict[str, int] = {}
    ref_totals: dict[str, int] = {}
    for ev in zone.get("rumPageloadEventsAdaptiveGroups") or []:
        cnt = int(ev.get("count") or 0)
        dims = ev.get("dimensions") or {}
        req_path = str(dims.get("requestPath") or "/")
        ref_host = str(dims.get("refererHost") or "(direct)")
        path_totals[req_path] = path_totals.get(req_path, 0) + cnt
        ref_totals[ref_host] = ref_totals.get(ref_host, 0) + cnt

    top_countries = [
        {"country": k, "views": v}
        for k, v in sorted(country_totals.items(), key=lambda kv: kv[1], reverse=True)[:10]
    ]
    top_paths = [
        {"path": k, "views": v}
        for k, v in sorted(path_totals.items(), key=lambda kv: kv[1], reverse=True)[:10]
    ]
    top_referrers = [
        {"referrer": k, "views": v}
        for k, v in sorted(ref_totals.items(), key=lambda kv: kv[1], reverse=True)[:10]
    ]

    return {
        "daily": sorted(daily_rows, key=lambda d: d["date"]),
        "top_paths": top_paths,
        "top_referrers": top_referrers,
        "top_countries": top_countries,
    }


def analyze_metrics(
    normalized: dict[str, Any],
    report_date: str | None = None,
    surge_ratio: float = 1.5,
    min_surge_visits: int = 20,
) -> tuple[str, bool, bool, dict[str, Any]]:
    """Compute yesterday vs 7-day baseline metrics and surge detection."""
    daily = sorted(normalized.get("daily") or [], key=lambda d: d["date"])
    if not daily:
        actual_date = report_date or (dt.date.today() - dt.timedelta(days=1)).isoformat()
        is_sunday = dt.date.fromisoformat(actual_date).weekday() == 6
        return (
            actual_date,
            is_sunday,
            False,
            {
                "yesterday_pv": 0,
                "yesterday_uv": 0,
                "avg_7d_pv": 0.0,
                "avg_7d_uv": 0.0,
                "total_7d_pv": 0,
                "total_7d_uv": 0,
                "pv_ratio": 0.0,
                "uv_ratio": 0.0,
                "is_uv_surge": False,
                "is_pv_surge": False,
                "daily_series": [],
                "top_paths": normalized.get("top_paths", []),
                "top_referrers": normalized.get("top_referrers", []),
                "top_countries": normalized.get("top_countries", []),
            },
        )

    if report_date:
        matched_idx = next((i for i, d in enumerate(daily) if d["date"] == report_date), None)
        idx = matched_idx if matched_idx is not None else len(daily) - 1
    else:
        idx = len(daily) - 1

    yesterday = daily[idx]
    actual_date = str(yesterday["date"])
    baseline = daily[max(0, idx - 7) : idx]

    yesterday_pv = int(yesterday["pv"])
    yesterday_uv = int(yesterday["uv"])
    total_7d_pv = sum(int(d["pv"]) for d in baseline)
    total_7d_uv = sum(int(d["uv"]) for d in baseline)
    baseline_days = len(baseline)

    avg_7d_pv = round(total_7d_pv / baseline_days, 2) if baseline_days else 0.0
    avg_7d_uv = round(total_7d_uv / baseline_days, 2) if baseline_days else 0.0

    uv_ratio = round(yesterday_uv / avg_7d_uv, 2) if avg_7d_uv > 0 else (float(yesterday_uv) if yesterday_uv > 0 else 0.0)
    pv_ratio = round(yesterday_pv / avg_7d_pv, 2) if avg_7d_pv > 0 else (float(yesterday_pv) if yesterday_pv > 0 else 0.0)

    is_uv_surge = (yesterday_uv >= surge_ratio * avg_7d_uv) and (yesterday_uv >= min_surge_visits)
    is_pv_surge = (yesterday_pv >= surge_ratio * avg_7d_pv) and (yesterday_pv >= min_surge_visits)
    is_surge = is_uv_surge or is_pv_surge
    is_sunday = dt.date.fromisoformat(actual_date).weekday() == 6

    metrics = {
        "yesterday_pv": yesterday_pv,
        "yesterday_uv": yesterday_uv,
        "avg_7d_pv": avg_7d_pv,
        "avg_7d_uv": avg_7d_uv,
        "total_7d_pv": total_7d_pv,
        "total_7d_uv": total_7d_uv,
        "pv_ratio": pv_ratio,
        "uv_ratio": uv_ratio,
        "is_uv_surge": is_uv_surge,
        "is_pv_surge": is_pv_surge,
        "daily_series": daily[max(0, idx - 7) : idx + 1],
        "top_paths": normalized.get("top_paths", []),
        "top_referrers": normalized.get("top_referrers", []),
        "top_countries": normalized.get("top_countries", []),
    }
    return actual_date, is_sunday, is_surge, metrics


def render_markdown_report(
    report_date: str,
    is_sunday: bool,
    is_surge: bool,
    metrics: dict[str, Any],
    surge_ratio: float,
    min_surge_visits: int,
) -> str:
    """Render a concise Markdown analytics summary."""
    lines: list[str] = [
        f"# ontic.top 访问统计报告（{report_date}）",
        "",
        f"- **报告类型**：{'周报（周日）' if is_sunday else '日报'}{' · 流量激增告警' if is_surge else ''}",
        f"- **昨日浏览量 (PV)**：{metrics['yesterday_pv']}（7 日均值：{metrics['avg_7d_pv']}，倍率：{metrics['uv_ratio'] if metrics['is_uv_surge'] else metrics['pv_ratio']}x）",
        f"- **昨日独立访客 (UV)**：{metrics['yesterday_uv']}（7 日均值：{metrics['avg_7d_uv']}，倍率：{metrics['uv_ratio']}x）",
        f"- **前 7 日累计**：PV {metrics['total_7d_pv']} / UV {metrics['total_7d_uv']}",
        f"- **激增判定阈值**：倍率 >= {surge_ratio}x 且昨日访问 >= {min_surge_visits}（结果：`{'触发激增' if is_surge else '正常波动'}`）",
        "",
    ]

    if metrics.get("daily_series"):
        lines.extend(["## 近 8 日趋势", "", "| 日期 | PV | UV |", "| --- | ---: | ---: |"])
        for row in metrics["daily_series"]:
            lines.append(f"| {row['date']} | {row['pv']} | {row['uv']} |")
        lines.append("")

    def append_ranking(title: str, items: list[dict[str, Any]], key: str) -> None:
        if not items:
            return
        lines.extend([f"## {title}", "", f"| {title} | 访问量 |", "| --- | ---: |"])
        for item in items:
            lines.append(f"| {item[key]} | {item['views']} |")
        lines.append("")

    append_ranking("Top 文章路径", metrics.get("top_paths", []), "path")
    append_ranking("来源 Referrer", metrics.get("top_referrers", []), "referrer")
    append_ranking("国家/地区分布", metrics.get("top_countries", []), "country")

    return "\n".join(lines).rstrip() + "\n"


def render_html_report(
    report_date: str,
    is_sunday: bool,
    is_surge: bool,
    metrics: dict[str, Any],
    surge_ratio: float,
    min_surge_visits: int,
) -> str:
    """Render a clean HTML email body for the analytics summary."""
    report_type = "周报（周日）" if is_sunday else "日报"
    surge_badge = " · <strong style=\"color:#b42318;\">流量激增告警</strong>" if is_surge else ""
    surge_status = "触发激增" if is_surge else "正常波动"
    pv_ratio = metrics["uv_ratio"] if metrics["is_uv_surge"] else metrics["pv_ratio"]

    parts: list[str] = [
        "<!doctype html><html><body style=\"font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#24292f;line-height:1.6;max-width:680px;margin:0 auto;padding:16px;\">",
        f"<h2 style=\"margin:0 0 12px;\">ontic.top 访问统计报告（{html.escape(report_date)}）</h2>",
        "<ul style=\"padding-left:20px;margin:0 0 16px;\">",
        f"<li><strong>报告类型</strong>：{report_type}{surge_badge}</li>",
        f"<li><strong>昨日浏览量 (PV)</strong>：{metrics['yesterday_pv']}（7 日均值：{metrics['avg_7d_pv']}，倍率：{pv_ratio}x）</li>",
        f"<li><strong>昨日独立访客 (UV)</strong>：{metrics['yesterday_uv']}（7 日均值：{metrics['avg_7d_uv']}，倍率：{metrics['uv_ratio']}x）</li>",
        f"<li><strong>前 7 日累计</strong>：PV {metrics['total_7d_pv']} / UV {metrics['total_7d_uv']}</li>",
        f"<li><strong>激增判定阈值</strong>：倍率 &gt;= {surge_ratio}x 且昨日访问 &gt;= {min_surge_visits}（结果：<code>{surge_status}</code>）</li>",
        "</ul>",
    ]

    if metrics.get("daily_series"):
        parts.append("<h3>近 8 日趋势</h3>")
        parts.append("<table style=\"border-collapse:collapse;width:100%;margin-bottom:16px;font-size:14px;\">")
        parts.append("<thead><tr><th style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:left;background:#fbfaf6;\">日期</th><th style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:right;background:#fbfaf6;\">PV</th><th style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:right;background:#fbfaf6;\">UV</th></tr></thead><tbody>")
        for row in metrics["daily_series"]:
            parts.append(
                f"<tr><td style=\"border:1px solid #e7e3d8;padding:6px 10px;\">{html.escape(str(row['date']))}</td>"
                f"<td style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:right;\">{row['pv']}</td>"
                f"<td style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:right;\">{row['uv']}</td></tr>"
            )
        parts.append("</tbody></table>")

    def append_html_table(title: str, items: list[dict[str, Any]], key: str) -> None:
        if not items:
            return
        parts.append(f"<h3>{html.escape(title)}</h3>")
        parts.append("<table style=\"border-collapse:collapse;width:100%;margin-bottom:16px;font-size:14px;\">")
        parts.append(f"<thead><tr><th style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:left;background:#fbfaf6;\">{html.escape(title)}</th><th style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:right;background:#fbfaf6;\">访问量</th></tr></thead><tbody>")
        for item in items:
            parts.append(
                f"<tr><td style=\"border:1px solid #e7e3d8;padding:6px 10px;\">{html.escape(str(item[key]))}</td>"
                f"<td style=\"border:1px solid #e7e3d8;padding:6px 10px;text-align:right;\">{item['views']}</td></tr>"
            )
        parts.append("</tbody></table>")

    append_html_table("Top 文章路径", metrics.get("top_paths", []), "path")
    append_html_table("来源 Referrer", metrics.get("top_referrers", []), "referrer")
    append_html_table("国家/地区分布", metrics.get("top_countries", []), "country")
    parts.append("</body></html>")
    return "".join(parts)


def build_email_subject(report_date: str, is_sunday: bool, is_surge: bool) -> str:
    """Build email subject distinguishing weekly report and traffic surge alert."""
    if is_surge:
        return f"[ontic.top 流量激增告警] {report_date} 访问统计报告"
    if is_sunday:
        return f"[ontic.top 访问周报] {report_date} 访问统计报告"
    return f"[ontic.top 访问日报] {report_date} 访问统计报告"


def resolve_smtp_config(env_file: Path | None = None) -> tuple[dict[str, str] | None, list[str]]:
    """Resolve SMTP settings from env or .env files without leaking secrets."""
    keys = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "SMTP_FROM")
    vals = _resolve_env_map(keys, env_file=env_file)
    missing = [k for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS") if not vals[k]]
    if missing:
        return None, missing

    port_str = vals["SMTP_PORT"] or "465"
    try:
        int(port_str)
    except ValueError:
        return None, ["SMTP_PORT"]

    return {
        "host": vals["SMTP_HOST"],
        "port": port_str,
        "user": vals["SMTP_USER"],
        "pass": vals["SMTP_PASS"],
        "from": vals["SMTP_FROM"] or vals["SMTP_USER"],
    }, []


def resolve_resend_config(env_file: Path | None = None) -> tuple[str, str]:
    """Resolve Resend API key (env or Keychain) and sender address."""
    vals = _resolve_env_map(("RESEND_API_KEY", "RESEND_FROM", "DEBATE_MAIL_FROM"), env_file=env_file)
    api_key = vals["RESEND_API_KEY"]
    if not api_key:
        _, kc_key = kc_get(KC_RESEND_SERVICE)
        api_key = (kc_key or "").strip()
    from_addr = vals["RESEND_FROM"] or vals["DEBATE_MAIL_FROM"] or DEFAULT_RESEND_FROM
    return api_key, from_addr


def send_email_resend(
    api_key: str,
    from_addr: str,
    to_addr: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> dict[str, Any]:
    """Send report email via Resend HTTP API using stdlib urllib."""
    payload = {
        "from": from_addr,
        "to": [to_addr],
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }
    req = urllib.request.Request(
        RESEND_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "ontic-analytics/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = getattr(resp, "status", 200)
            if status in (200, 201):
                return {"email_status": "sent", "email_provider": "resend", "email_to": to_addr}
            return {
                "email_status": "error",
                "email_provider": "resend",
                "email_error": f"HTTP {status}",
            }
    except urllib.error.HTTPError as exc:
        return {
            "email_status": "error",
            "email_provider": "resend",
            "email_error": f"HTTP {exc.code}",
        }
    except Exception as exc:
        return {
            "email_status": "error",
            "email_provider": "resend",
            "email_error": f"{type(exc).__name__}",
        }


def send_report_email(
    to_addr: str,
    subject: str,
    text_body: str,
    html_body: str,
    env_file: Path | None = None,
) -> dict[str, Any]:
    """Send multipart plain+HTML report email; prefer Resend API, fall back to SMTP."""
    resend_key, resend_from = resolve_resend_config(env_file=env_file)
    if resend_key:
        return send_email_resend(
            api_key=resend_key,
            from_addr=resend_from,
            to_addr=to_addr,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
        )

    smtp_cfg, missing = resolve_smtp_config(env_file=env_file)
    if smtp_cfg is None:
        return {"email_status": "config_missing", "email_missing": missing}

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_cfg["from"]
    msg["To"] = to_addr
    msg.set_content(text_body, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    port = int(smtp_cfg["port"])
    host = smtp_cfg["host"]
    try:
        if port == 587:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_cfg["user"], smtp_cfg["pass"])
                server.send_message(msg)
        else:
            with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                server.login(smtp_cfg["user"], smtp_cfg["pass"])
                server.send_message(msg)
        return {"email_status": "sent", "email_provider": "smtp", "email_to": to_addr}
    except Exception as exc:
        return {"email_status": "error", "email_provider": "smtp", "email_error": f"{type(exc).__name__}"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ontic.top Analytics Report CLI")
    parser.add_argument("--json", action="store_true", help="Output structured JSON to stdout")
    parser.add_argument("--output-md", type=Path, help="Write Markdown report to this path")
    parser.add_argument("--surge-ratio", type=float, default=1.5, help="Surge ratio threshold (default: 1.5)")
    parser.add_argument("--min-surge-visits", type=int, default=20, help="Minimum visits for surge (default: 20)")
    parser.add_argument("--mock-data", type=Path, help="Path to mock JSON data for offline testing")
    parser.add_argument("--env-file", type=Path, help="Optional .env file path for credentials")
    parser.add_argument("--date", type=str, help="Override report date (YYYY-MM-DD, defaults to yesterday)")
    parser.add_argument("--send-email", action="store_true", help="Send report via SMTP email")
    parser.add_argument("--to", type=str, default="happydsz@126.com", help="Recipient email address (default: happydsz@126.com)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    target_date = args.date or (dt.date.today() - dt.timedelta(days=1)).isoformat()
    since_date = (dt.date.fromisoformat(target_date) - dt.timedelta(days=7)).isoformat()

    source_name = "mock"
    if args.mock_data is not None:
        raw_data = json.loads(args.mock_data.read_text(encoding="utf-8"))
        source_name = str(raw_data.get("source") or "mock")
    else:
        source, config, missing = resolve_analytics_config(args.env_file)
        if source is None:
            err_payload = {
                "status": "config_missing",
                "missing": missing,
                "message": (
                    "Missing analytics credentials. Configure ONTIC_PB_* "
                    "(ONTIC_PB_ADMIN_TOKEN or ONTIC_PB_ADMIN_EMAIL + ONTIC_PB_ADMIN_PASSWORD) "
                    "or CLOUDFLARE_* (CLOUDFLARE_API_TOKEN + CLOUDFLARE_ZONE_ID) in mySecret/.env."
                ),
            }
            print(json.dumps(err_payload, ensure_ascii=False, indent=2))
            return 1

        source_name = source
        try:
            if source == "pocketbase":
                raw_data = fetch_pocketbase_site_visits(config, since_date, target_date)
            else:
                raw_data = fetch_cloudflare_analytics(
                    config["cf_token"], config["cf_zone"], since_date, target_date
                )
        except RuntimeError as exc:
            err_payload = {
                "status": "api_error",
                "source": source,
                "message": str(exc),
            }
            print(json.dumps(err_payload, ensure_ascii=False, indent=2))
            return 2

    normalized = normalize_analytics_data(raw_data)
    actual_date, is_sunday, is_surge, metrics = analyze_metrics(
        normalized,
        report_date=target_date,
        surge_ratio=args.surge_ratio,
        min_surge_visits=args.min_surge_visits,
    )
    markdown_report = render_markdown_report(
        actual_date, is_sunday, is_surge, metrics, args.surge_ratio, args.min_surge_visits
    )

    if args.output_md is not None:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(markdown_report, encoding="utf-8")

    email_meta: dict[str, Any] = {}
    if args.send_email:
        html_report = render_html_report(
            actual_date, is_sunday, is_surge, metrics, args.surge_ratio, args.min_surge_visits
        )
        subject = build_email_subject(actual_date, is_sunday, is_surge)
        email_meta = send_report_email(
            to_addr=args.to,
            subject=subject,
            text_body=markdown_report,
            html_body=html_report,
            env_file=args.env_file,
        )

    if args.json:
        output: dict[str, Any] = {
            "status": "ok",
            "source": source_name,
            "report_date": actual_date,
            "is_sunday": is_sunday,
            "is_surge": is_surge,
            "metrics": metrics,
            "markdown_report": markdown_report,
        }
        output.update(email_meta)
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(markdown_report, end="")

    return 0


if __name__ == "__main__":
    sys.exit(main())
