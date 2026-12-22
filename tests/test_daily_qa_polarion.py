"""Validates: REQ-DAILY-002 (TEST-DAILY-002), REQ-QAINTEL-003."""

from __future__ import annotations

import ast
import inspect

import pytest

from app.modules.daily_qa import polarion
from app.modules.daily_qa.polarion import PolarionError, ReadOnlyPolarionClient
from app.modules.daily_qa.product_adapter import normalize_issue, normalize_srs
from app.modules.daily_qa.settings import PolarionSettings
from app.modules.daily_qa.srs_snapshot import diff_snapshots, previous_snapshot, save_snapshot
from tests.daily_qa_fixtures import VXVUE_PROFILE, issue_item, srs_item

CONFIG = PolarionSettings(host="https://alm.example", token="pat", project_id="VXvue", srs_query="type:srs",
                          issue_query="type:issue", page_size=2, request_interval_seconds=0)


def test_client_module_only_issues_get_requests():
    """수집 코드에 GET 이외의 HTTP 호출이 없다 — 소스를 직접 읽어 확인한다."""
    tree = ast.parse(inspect.getsource(polarion))
    http_calls = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "httpx"
    }
    assert http_calls == {"get"}
    public = {name for name, _ in inspect.getmembers(ReadOnlyPolarionClient, inspect.isfunction)}
    assert not any(word in name for name in public for word in ("post", "patch", "put", "delete", "create", "update"))


def test_iter_workitems_pages_until_no_next_link():
    pages = {
        1: {"data": [srs_item("VP-1", "01-10-01", "A"), srs_item("VP-2", "01-10-02", "B")], "links": {"next": "x"}},
        2: {"data": [srs_item("VP-3", "01-10-03", "C")], "links": {}},
    }
    seen_params = []

    def transport(url, params):
        seen_params.append(params)
        assert url.endswith("/polarion/rest/v1/projects/VXvue/workitems")
        return pages[params["page[number]"]]

    client = ReadOnlyPolarionClient(CONFIG, transport=transport)
    ids = [item["attributes"]["id"] for item in client.iter_workitems("type:srs")]
    assert ids == ["VP-1", "VP-2", "VP-3"]
    assert [params["page[number]"] for params in seen_params] == [1, 2]


def test_client_refuses_without_credentials():
    with pytest.raises(PolarionError):
        ReadOnlyPolarionClient(PolarionSettings(host="", token="", project_id="VXvue", srs_query="", issue_query=""))


def test_normalize_srs_and_issue_fields():
    srs = normalize_srs(srs_item("VP-1108", "03-10-05", "목록 화면", text="기능 요약"), VXVUE_PROFILE)
    assert srs["id"] == "VP-1108" and srs["old_id"] == "03-10-05" and "기능 요약" in srs["text"]
    issue = normalize_issue(issue_item("VP-6669", "2026-09-27T10:00:00Z", ["VP-767"]), VXVUE_PROFILE)
    assert issue["rd_result_raw"] == "lab_fixed" and issue["rd_result"] == "FIXED"
    assert issue["linked_ids"] == ["VP-767"]
    assert "1. 실행" in issue["reproduction_step"]


def _item(item_id, text="a", title="T", old="01-10-01"):
    return {"id": item_id, "old_id": old, "title": title, "status": "draft", "text": text, "is_category": False}


def test_diff_classifies_added_removed_modified():
    before = [_item("VP-1"), _item("VP-2"), _item("VP-3", text="old")]
    after = [_item("VP-1"), _item("VP-3", text="new"), _item("VP-4")]
    diff = diff_snapshots(before, after)
    assert [item["id"] for item in diff.added] == ["VP-4"]
    assert [item["id"] for item in diff.removed] == ["VP-2"]
    assert [item["id"] for item in diff.modified] == ["VP-3"]
    assert diff.modified[0]["before"] == {"text": "old"} and diff.modified[0]["after"] == {"text": "new"}


def test_first_run_is_baseline_only():
    diff = diff_snapshots(None, [_item("VP-1")])
    assert diff.baseline_only and not diff.changed_ids


def test_previous_snapshot_excludes_same_day(tmp_path):
    save_snapshot(tmp_path, "2026-09-25", [_item("VP-1")])
    save_snapshot(tmp_path, "2026-09-28", [_item("VP-1")])
    assert previous_snapshot(tmp_path, "2026-09-28").stem == "2026-09-25"
    assert previous_snapshot(tmp_path, "2026-09-25") is None


def test_comment_pages_are_read_and_strict_failure_raises():
    pages = {1: {"data": [{"id": "c1"}], "links": {"next": "x"}}, 2: {"data": [{"id": "c2"}], "links": {}}}

    def transport(url, params):
        assert url.endswith("/workitems/VP-1/comments")
        return pages[params["page[number]"]]

    assert [item["id"] for item in ReadOnlyPolarionClient(CONFIG, transport=transport).get_comments("VXvue/VP-1")] == ["c1", "c2"]

    def broken(url, params):
        raise PolarionError("boom")

    client = ReadOnlyPolarionClient(CONFIG, transport=broken)
    assert client.get_comments("VP-1") == []
    with pytest.raises(PolarionError):
        client.get_comments("VP-1", strict=True)


def test_diff_ignores_whitespace_and_narrows_text_to_sentences():
    before = [_item("VP-1", text="표시 항목은 3개다. 정렬은 이름순이다."), _item("VP-2", title="A  B")]
    after = [_item("VP-1", text="표시 항목은 4개다. 정렬은 이름순이다."), _item("VP-2", title="A B\n")]
    diff = diff_snapshots(before, after)
    assert [item["id"] for item in diff.modified] == ["VP-1"]
    assert diff.modified[0]["added_sentences"] == ["표시 항목은 4개다."]
    assert diff.modified[0]["removed_sentences"] == ["표시 항목은 3개다."]


def test_collection_integrity_warnings_and_empty_intermediate_page():
    pages = {
        1: {"data": [srs_item("VP-1", "01", "A")], "links": {"next": "x"}, "meta": {"totalCount": 3}},
        2: {"data": [], "links": {"next": "x"}, "meta": {"totalCount": 3}},
        3: {"data": [srs_item("VP-1", "01", "A"), srs_item("VP-2", "02", "B")], "links": {}, "meta": {"totalCount": 3}},
    }
    client = ReadOnlyPolarionClient(CONFIG, transport=lambda url, params: pages[params["page[number]"]])
    assert len(list(client.iter_workitems("type:srs"))) == 2
    assert any("비었" in x for x in client.collection_warnings)
    assert any("중복" in x for x in client.collection_warnings)
    assert any("전체" in x for x in client.collection_warnings)


def test_collection_warns_when_paging_links_missing():
    client = ReadOnlyPolarionClient(CONFIG, transport=lambda url, params: {"data": [srs_item("VP-1", "01", "A")]})
    assert len(list(client.iter_workitems("type:srs"))) == 1
    assert any("이동" in x for x in client.collection_warnings)


def test_repeated_empty_pages_stop_with_warning():
    calls = []
    def transport(url, params):
        calls.append(params["page[number]"])
        return {"data": [], "links": {"next": "x"}}
    client = ReadOnlyPolarionClient(CONFIG, transport=transport)
    assert list(client.iter_workitems("type:srs")) == []
    assert calls == [1, 2, 3]
    assert any("중단" in warning for warning in client.collection_warnings)


def test_repeated_page_stops_and_duplicate_warnings_are_bounded():
    calls = []
    def transport(url, params):
        calls.append(params["page[number]"])
        return {"data": [srs_item("VP-1", "01", "A")] * 10, "links": {"next": "x"}}
    client = ReadOnlyPolarionClient(CONFIG, transport=transport)
    assert len(list(client.iter_workitems("type:srs"))) == 1
    assert calls == [1, 2, 3, 4]
    assert len(client.collection_warnings) <= 3
    assert any("중단" in warning for warning in client.collection_warnings)


@pytest.mark.parametrize("ids", [["VP-1"], ["VP-1", "VP-2"]], ids=["same-page", "alternating"])
def test_repeating_pages_stop_even_when_next_link_changes(ids):
    calls = []
    def transport(url, params):
        page = params["page[number]"]
        calls.append(page)
        assert page < 20, "수집이 끝나지 않는다"
        return {"data": [srs_item(ids[page % len(ids)], "01", "A")], "links": {"next": f"page={page + 1}"}}
    client = ReadOnlyPolarionClient(CONFIG, transport=transport)
    assert len(list(client.iter_workitems("type:srs"))) == len(ids)
    assert calls == list(range(1, len(ids) + 4))
    assert any("중단" in warning for warning in client.collection_warnings)


def test_one_repeated_page_does_not_drop_later_items():
    pages = {
        1: {"data": [srs_item("VP-1", "01", "A")], "links": {"next": "x"}},
        2: {"data": [srs_item("VP-1", "01", "A")], "links": {"next": "x"}},
        3: {"data": [srs_item("VP-2", "02", "B")], "links": {}},
    }
    client = ReadOnlyPolarionClient(CONFIG, transport=lambda url, params: pages[params["page[number]"]])
    assert [item["id"] for item in client.iter_workitems("type:srs")] == [pages[1]["data"][0]["id"], pages[3]["data"][0]["id"]]
    assert not any("중단" in warning for warning in client.collection_warnings)


@pytest.mark.parametrize("total", ["3", -1, True])
def test_invalid_total_count_only_warns(total):
    client = ReadOnlyPolarionClient(CONFIG, transport=lambda url, params: {
        "data": [srs_item("VP-1", "01", "A")], "links": {}, "meta": {"totalCount": total}})
    assert len(list(client.iter_workitems("type:srs"))) == 1
    assert any("전체 수" in warning for warning in client.collection_warnings)


def test_malformed_meta_only_warns():
    client = ReadOnlyPolarionClient(CONFIG, transport=lambda url, params: {
        "data": [srs_item("VP-1", "01", "A")], "links": {}, "meta": "invalid"})
    assert len(list(client.iter_workitems("type:srs"))) == 1
    assert any("전체 수" in warning for warning in client.collection_warnings)
