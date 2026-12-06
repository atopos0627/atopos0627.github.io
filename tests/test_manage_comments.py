import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import manage_comments as mc


def test_add_list_reply_delete_workflow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data_dir = tmp_path / "comments"

    # Add first comment via CLI with --json
    rc = mc.main([
        "add",
        "--slug", "stop-memorizing-laws-8b-finetune",
        "--author", "林深",
        "--content", "很扎实的复盘，开卷检索+推理才是正解。",
        "--date", "2026-12-06",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 0
    add_out = json.loads(capsys.readouterr().out)
    assert add_out["ok"] is True
    assert add_out["action"] == "add"
    cid = add_out["comment"]["id"]
    assert cid.startswith("c_")
    assert add_out["comment"]["author"] == "林深"
    assert add_out["comment"]["date"] == "2026-12-06"

    # Verify Git-diff-friendly JSON formatting (indent=2, ensure_ascii=False)
    raw_text = (data_dir / "stop-memorizing-laws-8b-finetune.json").read_text(encoding="utf-8")
    assert "很扎实的复盘" in raw_text
    assert "\n  \"comments\": [\n" in raw_text

    # Reply to the comment (default author max-KindAI)
    rc = mc.main([
        "reply",
        "--slug", "stop-memorizing-laws-8b-finetune",
        "--comment-id", cid,
        "--content", "谢谢认同，后续会把评测集也整理出来。",
        "--date", "2026-12-06",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 0
    reply_out = json.loads(capsys.readouterr().out)
    assert reply_out["ok"] is True
    assert reply_out["reply"]["id"].startswith("r_")
    assert reply_out["reply"]["author"] == "max-KindAI"

    # List comments
    rc = mc.main([
        "list",
        "--slug", "stop-memorizing-laws-8b-finetune",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 0
    list_out = json.loads(capsys.readouterr().out)
    assert list_out["ok"] is True
    assert list_out["count"] == 1
    assert len(list_out["comments"][0]["replies"]) == 1

    # Delete comment
    rc = mc.main([
        "delete",
        "--slug", "stop-memorizing-laws-8b-finetune",
        "--comment-id", cid,
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 0
    del_out = json.loads(capsys.readouterr().out)
    assert del_out["ok"] is True
    assert del_out["remaining"] == 0


@pytest.mark.parametrize(
    "bad_slug",
    [
        "../secret",
        "../../etc/passwd",
        "foo/bar",
        "foo\\bar",
        "UpperCase",
        "has_underscore",
        "has.dot",
        "has space",
        "",
    ],
)
def test_invalid_slug_blocks_path_traversal(
    bad_slug: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "comments"
    rc = mc.main([
        "add",
        "--slug", bad_slug,
        "--author", "tester",
        "--content", "hello",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 1
    err_out = json.loads(capsys.readouterr().out)
    assert err_out["ok"] is False
    assert "Invalid slug" in err_out["error"]


def test_error_cases_return_nonzero_and_json_contract(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "comments"

    # List non-existent slug
    rc = mc.main(["list", "--slug", "missing-post", "--data-dir", str(data_dir), "--json"])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False

    # Invalid date
    rc = mc.main([
        "add",
        "--slug", "valid-slug",
        "--author", "a",
        "--content", "b",
        "--date", "2026/12/06",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False

    # Add valid comment, then reply/delete non-existent ID
    mc.main([
        "add",
        "--slug", "valid-slug",
        "--author", "a",
        "--content", "b",
        "--data-dir", str(data_dir),
        "--json",
    ])
    capsys.readouterr()

    rc = mc.main([
        "reply",
        "--slug", "valid-slug",
        "--comment-id", "c_notfound",
        "--content", "hi",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False

    rc = mc.main([
        "delete",
        "--slug", "valid-slug",
        "--comment-id", "c_notfound",
        "--data-dir", str(data_dir),
        "--json",
    ])
    assert rc == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
