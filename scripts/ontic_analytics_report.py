#!/usr/bin/env python3
"""Deterministic Cloudflare Analytics report CLI for ontic.top."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CLOUDFLARE_GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"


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


def resolve_credentials(env_file: Path | None = None) -> tuple[str, str, list[str]]:
    """Resolve Cloudflare API credentials from env or optional env file.

    Never logs or returns secret values in error metadata.
    """
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    zone_id = os.environ.get("CLOUDFLARE_ZONE_ID", "").strip()

    candidate_files: list[Path] = []
    if env_file is not None:
        candidate_files.append(env_file)
    env_override = os.environ.get("ONTIC_ENV_FILE", "").strip()
    if env_override:
        candidate_files.append(Path(env_override))
    candidate_files.append(Path(".env"))

    for path in candidate_files:
        if token and zone_id:
            break
        loaded = load_env_file(path)
        if not token:
            token = loaded.get("CLOUDFLARE_API_TOKEN", "").strip()
        if not zone_id:
            zone_id = loaded.get("CLOUDFLARE_ZONE_ID", "").strip()

    missing: list[str] = []
    if not token:
        missing.append("CLOUDFLARE_API_TOKEN")
    if not zone_id:
        missing.append("CLOUDFLARE_ZONE_ID")
    return token, zone_id, missing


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
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        CLOUDFLARE_GRAPHQL_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "ontic-analytics-report/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Cloudflare API HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cloudflare API network error: {exc.reason}") from exc

    if raw.get("errors"):
        messages = [str(e.get("message", "unknown error")) for e in raw["errors"]]
        raise RuntimeError("Cloudflare GraphQL error: " + "; ".join(messages))
    return raw


def normalize_analytics_data(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize either mock JSON or Cloudflare GraphQL response into a uniform dict."""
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ontic.top Cloudflare Analytics Report CLI")
    parser.add_argument("--json", action="store_true", help="Output structured JSON to stdout")
    parser.add_argument("--output-md", type=Path, help="Write Markdown report to this path")
    parser.add_argument("--surge-ratio", type=float, default=1.5, help="Surge ratio threshold (default: 1.5)")
    parser.add_argument("--min-surge-visits", type=int, default=20, help="Minimum visits for surge (default: 20)")
    parser.add_argument("--mock-data", type=Path, help="Path to mock JSON data for offline testing")
    parser.add_argument("--env-file", type=Path, help="Optional .env file path for credentials")
    parser.add_argument("--date", type=str, help="Override report date (YYYY-MM-DD, defaults to yesterday)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    target_date = args.date or (dt.date.today() - dt.timedelta(days=1)).isoformat()
    since_date = (dt.date.fromisoformat(target_date) - dt.timedelta(days=7)).isoformat()

    if args.mock_data is not None:
        raw_data = json.loads(args.mock_data.read_text(encoding="utf-8"))
    else:
        token, zone_id, missing = resolve_credentials(args.env_file)
        if missing:
            err_payload = {
                "status": "config_missing",
                "missing": missing,
                "message": "Missing required Cloudflare credentials in environment.",
            }
            print(json.dumps(err_payload, ensure_ascii=False, indent=2))
            return 1
        try:
            raw_data = fetch_cloudflare_analytics(token, zone_id, since_date, target_date)
        except RuntimeError as exc:
            err_payload = {
                "status": "api_error",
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

    if args.json:
        output = {
            "status": "ok",
            "report_date": actual_date,
            "is_sunday": is_sunday,
            "is_surge": is_surge,
            "metrics": metrics,
            "markdown_report": markdown_report,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(markdown_report, end="")

    return 0


if __name__ == "__main__":
    sys.exit(main())
