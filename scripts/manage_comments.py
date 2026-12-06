#!/usr/bin/env python3
"""Deterministic local comment manager for ontic.top static JSON files."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import secrets
import sys
from pathlib import Path
from typing import Any

SLUG_RE = re.compile(r"^[a-z0-9-]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "comments"
DEFAULT_REPLY_AUTHOR = "max-KindAI"


class CommentError(Exception):
    """Domain or validation error raised by manage_comments."""


def validate_slug(slug: str) -> str:
    """Validate slug against ^[a-z0-9-]+$ to prevent path traversal."""
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise CommentError(f"Invalid slug {slug!r}: must match ^[a-z0-9-]+$")
    return slug


def validate_date(date_str: str | None) -> str:
    """Validate YYYY-MM-DD date string or return today's date."""
    if date_str is None:
        return dt.date.today().isoformat()
    if not DATE_RE.fullmatch(date_str):
        raise CommentError(f"Invalid date {date_str!r}: expected YYYY-MM-DD")
    try:
        dt.date.fromisoformat(date_str)
    except ValueError as exc:
        raise CommentError(f"Invalid calendar date {date_str!r}") from exc
    return date_str


def validate_non_empty(value: str, field_name: str) -> str:
    """Ensure a required text field is non-empty after stripping."""
    cleaned = value.strip() if isinstance(value, str) else ""
    if not cleaned:
        raise CommentError(f"{field_name} must not be empty")
    return cleaned


def resolve_comment_file(slug: str, data_dir: Path) -> Path:
    """Resolve and verify the comment JSON path stays inside data_dir."""
    valid_slug = validate_slug(slug)
    root = data_dir.resolve()
    target = (root / f"{valid_slug}.json").resolve()
    if target.parent != root:
        raise CommentError(f"Path traversal blocked for slug {slug!r}")
    return target


def load_comments_doc(path: Path, slug: str, *, create_if_missing: bool = False) -> dict[str, Any]:
    """Load a comment JSON document from disk."""
    if not path.exists():
        if create_if_missing:
            return {"slug": slug, "comments": []}
        raise CommentError(f"Comment file not found for slug {slug!r}: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CommentError(f"Corrupted JSON in {path}: {exc}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("comments"), list):
        raise CommentError(f"Invalid comment schema in {path}")
    return raw


def save_comments_doc(path: Path, doc: dict[str, Any]) -> None:
    """Persist comment document with Git-diff-friendly formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    path.write_text(payload, encoding="utf-8")


def generate_id(prefix: str, existing_ids: set[str]) -> str:
    """Generate a unique short ID with the given prefix."""
    for _ in range(16):
        candidate = f"{prefix}_{secrets.token_hex(4)}"
        if candidate not in existing_ids:
            return candidate
    raise CommentError("Failed to generate unique ID")


def add_comment(
    slug: str,
    author: str,
    content: str,
    date_str: str | None = None,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> dict[str, Any]:
    """Append a new top-level comment to data/comments/<slug>.json."""
    path = resolve_comment_file(slug, data_dir)
    clean_author = validate_non_empty(author, "author")
    clean_content = validate_non_empty(content, "content")
    clean_date = validate_date(date_str)

    doc = load_comments_doc(path, slug, create_if_missing=True)
    existing_ids = {str(c.get("id", "")) for c in doc["comments"]}
    comment = {
        "id": generate_id("c", existing_ids),
        "author": clean_author,
        "date": clean_date,
        "content": clean_content,
        "replies": [],
    }
    doc["comments"].append(comment)
    save_comments_doc(path, doc)
    return {"ok": True, "action": "add", "slug": slug, "file": str(path), "comment": comment}


def reply_comment(
    slug: str,
    comment_id: str,
    content: str,
    author: str = DEFAULT_REPLY_AUTHOR,
    date_str: str | None = None,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> dict[str, Any]:
    """Append an author reply to an existing comment."""
    path = resolve_comment_file(slug, data_dir)
    clean_id = validate_non_empty(comment_id, "comment_id")
    clean_author = validate_non_empty(author, "author")
    clean_content = validate_non_empty(content, "content")
    clean_date = validate_date(date_str)

    doc = load_comments_doc(path, slug, create_if_missing=False)
    target_comment = next((c for c in doc["comments"] if c.get("id") == clean_id), None)
    if target_comment is None:
        raise CommentError(f"Comment {clean_id!r} not found in slug {slug!r}")

    replies = target_comment.setdefault("replies", [])
    if not isinstance(replies, list):
        raise CommentError(f"Invalid replies field on comment {clean_id!r}")

    existing_ids = {str(r.get("id", "")) for r in replies}
    reply = {
        "id": generate_id("r", existing_ids),
        "author": clean_author,
        "date": clean_date,
        "content": clean_content,
    }
    replies.append(reply)
    save_comments_doc(path, doc)
    return {
        "ok": True,
        "action": "reply",
        "slug": slug,
        "comment_id": clean_id,
        "file": str(path),
        "reply": reply,
    }


def list_comments(slug: str, data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, Any]:
    """List all comments for a given article slug."""
    path = resolve_comment_file(slug, data_dir)
    doc = load_comments_doc(path, slug, create_if_missing=False)
    comments = doc["comments"]
    return {
        "ok": True,
        "action": "list",
        "slug": slug,
        "count": len(comments),
        "comments": comments,
    }


def delete_comment(
    slug: str,
    comment_id: str,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> dict[str, Any]:
    """Delete a top-level comment by ID from data/comments/<slug>.json."""
    path = resolve_comment_file(slug, data_dir)
    clean_id = validate_non_empty(comment_id, "comment_id")
    doc = load_comments_doc(path, slug, create_if_missing=False)

    remaining = [c for c in doc["comments"] if c.get("id") != clean_id]
    if len(remaining) == len(doc["comments"]):
        raise CommentError(f"Comment {clean_id!r} not found in slug {slug!r}")

    doc["comments"] = remaining
    save_comments_doc(path, doc)
    return {
        "ok": True,
        "action": "delete",
        "slug": slug,
        "comment_id": clean_id,
        "remaining": len(remaining),
    }


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--json", action="store_true", dest="json_output", help="Emit JSON output")
    shared.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Override data/comments directory",
    )

    parser = argparse.ArgumentParser(
        description="Manage static local comments for ontic.top",
        parents=[shared],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", parents=[shared], help="Add a new comment")
    p_add.add_argument("--slug", required=True, help="Article slug (^[a-z0-9-]+$)")
    p_add.add_argument("--author", required=True, help="Comment author name")
    p_add.add_argument("--content", required=True, help="Comment body text")
    p_add.add_argument("--date", default=None, help="Comment date (YYYY-MM-DD)")

    p_reply = sub.add_parser("reply", parents=[shared], help="Reply to an existing comment")
    p_reply.add_argument("--slug", required=True, help="Article slug (^[a-z0-9-]+$)")
    p_reply.add_argument("--comment-id", required=True, help="Target comment ID")
    p_reply.add_argument("--content", required=True, help="Reply body text")
    p_reply.add_argument("--author", default=DEFAULT_REPLY_AUTHOR, help="Reply author name")
    p_reply.add_argument("--date", default=None, help="Reply date (YYYY-MM-DD)")

    p_list = sub.add_parser("list", parents=[shared], help="List comments for an article")
    p_list.add_argument("--slug", required=True, help="Article slug (^[a-z0-9-]+$)")

    p_delete = sub.add_parser("delete", parents=[shared], help="Delete a comment by ID")
    p_delete.add_argument("--slug", required=True, help="Article slug (^[a-z0-9-]+$)")
    p_delete.add_argument("--comment-id", required=True, help="Comment ID to delete")

    return parser


def _format_human(result: dict[str, Any]) -> str:
    action = result.get("action")
    if action == "add":
        c = result["comment"]
        return f"Added comment {c['id']} to {result['slug']} ({c['date']} by {c['author']})"
    if action == "reply":
        r = result["reply"]
        return f"Added reply {r['id']} to {result['comment_id']} on {result['slug']}"
    if action == "delete":
        return f"Deleted comment {result['comment_id']} from {result['slug']} (remaining: {result['remaining']})"
    if action == "list":
        comments = result["comments"]
        if not comments:
            return f"{result['slug']}: 0 comments"
        lines = [f"{result['slug']}: {result['count']} comment(s)"]
        for c in comments:
            lines.append(f"- [{c['id']}] {c['date']} {c['author']}: {c['content']}")
            for r in c.get("replies", []):
                lines.append(f"  -> [{r['id']}] {r['date']} {r['author']}: {r['content']}")
        return "\n".join(lines)
    return json.dumps(result, ensure_ascii=False)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            result = add_comment(args.slug, args.author, args.content, args.date, args.data_dir)
        elif args.command == "reply":
            result = reply_comment(
                args.slug, args.comment_id, args.content, args.author, args.date, args.data_dir
            )
        elif args.command == "list":
            result = list_comments(args.slug, args.data_dir)
        elif args.command == "delete":
            result = delete_comment(args.slug, args.comment_id, args.data_dir)
        else:
            raise CommentError(f"Unknown command: {args.command}")
    except CommentError as exc:
        if args.json_output:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json_output:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(_format_human(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
