"""Validates REQ-VXVUECHATBOT-028."""
from contextlib import nullcontext
import hashlib
from types import SimpleNamespace

import httpx

import pytest

from scripts import qa_guide_compare as guide


@pytest.mark.parametrize("product", ["VXvue", "Bellalun Viewer"])
def test_changed_documents_are_staged_and_match_manifest(tmp_path, product):
    path = tmp_path / "rules.md"
    path.write_bytes(b"candidate")
    asset = {"kind": "qa_rules", "file_name": "rules.md", "sha256": hashlib.sha256(b"candidate").hexdigest()}
    baseline = {("qa_rules", "rules.md"): hashlib.sha256(b"baseline").hexdigest()}
    assert guide.stage_changed_rules(product, [asset], baseline, True, lambda _: path) == {
        ("qa_rules", "rules.md"): b"candidate",
    }
    path.write_bytes(b"changed since collection")
    with pytest.raises(ValueError, match="해시"):
        guide.stage_changed_rules(product, [asset], baseline, True, lambda _: path)


def test_manifest_removal_cannot_bypass_comparison():
    with pytest.raises(ValueError):
        guide.stage_changed_rules("VXvue", [], {("qa_rules", "rules.md"): "before"}, True, None)


def test_other_document_changes_do_not_start_model():
    assert not guide.stage_changed_rules("VXvue", [{"kind": "manual", "file_name": "m.pdf"}],
                                          {}, True, None)


@pytest.mark.parametrize("product", ["VXvue", "Bellalun Viewer"])
@pytest.mark.parametrize("outcome", ["REGRESSION", "INCOMPARABLE", "PASS", "DRIFT", "UNCOMMITTED"])
def test_upload_first_write_uses_only_approved_bytes(tmp_path, monkeypatch, product, outcome):
    from app.core import knowledge_push as push

    path = tmp_path / "qa.md"
    tested = b"the exact guide under evaluation"
    path.write_bytes(tested)
    sha = guide.digest(tested)
    asset = {"kind": "qa_rules", "file_name": path.name, "sha256": sha}
    before = {("qa_rules", path.name): sha if outcome == "UNCOMMITTED" else guide.digest(b"old")}
    posts = []
    state_reads = []

    def state(*_):
        state_reads.append(1)
        return {} if outcome == "DRIFT" and len(state_reads) > 1 else before

    def evaluate(name, server, staged, desired, prune, *, operating):
        assert outcome != "UNCOMMITTED"
        assert name == product
        assert staged == {("qa_rules", path.name): tested}
        assert desired == {("qa_rules", path.name): sha}
        assert prune
        assert operating == {("qa_rules", path.name): b"old"}
        path.write_bytes(b"changed during model execution")
        return {"status": "PASS" if outcome == "DRIFT" else outcome}, tmp_path / "report.json"

    def send(url, **kwargs):
        name = url.rsplit("/", 1)[-1]
        posts.append((name, kwargs["files"]["file"][1].read() if name == "asset" else None))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"status": "SUCCESS", "sha256": sha})

    client = SimpleNamespace(post=send)
    monkeypatch.setattr(push, "_client", lambda _: nullcontext(client))
    monkeypatch.setattr(push, "resolve_config", lambda _: SimpleNamespace(product=product, knowledge_source=SimpleNamespace()))
    monkeypatch.setattr(push, "source_available", lambda _: True)
    monkeypatch.setattr(push, "pull_person_documents", lambda *_, **__: None)
    monkeypatch.setattr(push, "sync_product", lambda *_, **__: SimpleNamespace(status="SUCCESS", detail="수집"))
    monkeypatch.setattr(push, "load_manifest", lambda _: {"assets": [asset]})
    monkeypatch.setattr(push, "collected_path", lambda *_: path)
    monkeypatch.setattr(push, "fetch_server_state", state)
    monkeypatch.setattr(guide, "read_operating_inputs", lambda *_: {("qa_rules", path.name): b"old"})
    monkeypatch.setattr(guide, "compare_upload", evaluate)
    result = push.push_product(product, "http://server.invalid")
    if outcome == "PASS":
        assert result["status"] == "SUCCESS"
        assert posts == [("asset", tested), ("commit", None)]
    else:
        assert result["status"] == "FAILED"
        assert not posts


def test_bridge_renders_candidate_only_and_pins_document_queries(monkeypatch):
    seen = []

    def upstream(client, config, message):
        seen.append(message)
        return {"jsonrpc": "2.0", "id": message["id"], "result": guide.workflow_result({"text": "운영"})}

    def render(candidate, args):
        return {"text": candidate["rules"], "received": args}

    monkeypatch.setattr(guide, "rpc", upstream)
    with guide.preview_bridge(None, {}, "get_workflow", render, {"id": "fixed", "rules": "후보"},
                              {"vxvue-ai": "fixed"}, evidence_documents=guide.EVIDENCE_DOCUMENTS,
                              preview_id="distinct") as bridge, httpx.Client(trust_env=False) as client:
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "get_workflow", "arguments": {"snapshot_id": "fixed", "section": "spec"},
        }}
        baseline = client.post(f"{bridge}/baseline", json=message).json()
        candidate = client.post(f"{bridge}/candidate", json=message).json()
        assert list(guide.evals.payloads(baseline))[0]["text"] == "운영"
        assert list(guide.evals.payloads(candidate))[0]["text"] == "후보"
        assert list(guide.evals.payloads(candidate))[0]["qa_guide_preview_id"] == "distinct"
        assert len(seen) == 1
        message["params"]["name"] = "get_document"
        client.post(f"{bridge}/candidate", json=message).raise_for_status()
        assert len(seen) == 2
        message["params"]["arguments"]["snapshot_id"] = "different"
        assert "error" in client.post(f"{bridge}/candidate", json=message).json()
        assert len(seen) == 2


def test_bridge_records_calls_per_run_and_rejects_unknown_runs(monkeypatch):
    def upstream(client, config, message):
        return {"jsonrpc": "2.0", "id": message["id"], "result": guide.workflow_result({"text": "운영"})}

    monkeypatch.setattr(guide, "rpc", upstream)
    recorded = {"one": [], "two": []}
    with guide.preview_bridge(None, {}, "get_workflow", lambda *_: {"text": "후보"}, {"id": "fixed"},
                              {"vxvue-ai": "fixed"}, evidence_documents=set(), recorded=recorded) as bridge, \
            httpx.Client(trust_env=False) as client:
        def call(path, name="get_workflow", sid="fixed"):
            return client.post(f"{bridge}/{path}", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": name, "arguments": {"snapshot_id": sid}}})

        call("baseline/one")
        call("candidate/two")
        call("candidate/two", sid="other")
        assert call("candidate/missing").status_code == 404
        assert call("other/one").status_code == 404
        call("baseline")
    assert [len(calls) for calls in recorded.values()] == [1, 2]
    assert guide.evals.successful(recorded["one"][0])
    assert next(guide.evals.payloads(recorded["one"][0]))["text"] == "운영"
    assert next(guide.evals.payloads(recorded["two"][0]))["text"] == "후보"
    assert recorded["two"][1]["status"] == "completed" and not guide.evals.successful(recorded["two"][1])


def test_evaluator_setting_accepts_only_known_cli(monkeypatch):
    settings = {"guide_evaluation.cli": "claude", "ai.claude.command": "claude", "ai.claude.effort": "medium",
                "ai.claude.models.standard": "model-x"}
    assert guide.evaluator_cli(settings) == "claude"
    assert guide.evaluator_cli({}) == "codex"
    with pytest.raises(ValueError, match="guide_evaluation.cli"):
        guide.evaluator_cli({"guide_evaluation.cli": "other"})
    monkeypatch.setattr(guide.shutil, "which", lambda name: "found/" + name)
    args = guide.claude_arguments(settings)
    assert (args.claude, args.model, args.effort) == ("found/claude", "model-x", "medium")
    own = guide.claude_arguments({**settings, "guide_evaluation.claude_effort": "high", "guide_evaluation.claude_model": "model-y"})
    assert (own.model, own.effort) == ("model-y", "high")
    monkeypatch.setattr(guide.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="Claude"):
        guide.claude_arguments(settings)


def test_claude_run_is_isolated_and_graded_from_recorded_calls(monkeypatch):
    evals = guide.evals
    case = evals.CASES[0]
    seen = {}

    def stream(**final):
        events = [{"type": "system", "subtype": "init", "model": "model-x-1"},
                  {"type": "result", "subtype": "success", "is_error": False, "structured_output": {"answer": 1}, **final}]
        return "\n".join(guide.json.dumps(event) for event in events)

    def execute(cmd, **kwargs):
        seen.update(cmd=cmd, **kwargs)
        return SimpleNamespace(stdout=seen["stdout"], returncode=0)

    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setattr(evals.subprocess, "run", execute)
    monkeypatch.setattr(evals, "grade", lambda case, calls, answer: {"case": case.id, "status": "PASS",
                                                                      "answer": answer, "tool_calls": len(calls)})
    args = SimpleNamespace(claude="claude", model="model-x", effort="medium", timeout=5)

    def run(calls, **final):
        seen["stdout"] = stream(**final)
        return evals.run_claude_case(case, args, skill=b"skill", preview_url="http://127.0.0.1/x", calls=calls)

    done = {"status": "completed"}
    report = run([done])
    assert (report["status"], report["answer"], report["tool_calls"], report["model"]) == (
        "PASS", {"answer": 1}, 1, "model-x-1")
    cmd = seen["cmd"]
    assert cmd[cmd.index("--setting-sources") + 1] == "" and cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd and "CLAUDECODE" not in seen["env"]
    allowed, denied = (set(cmd[cmd.index(flag) + 1].split(",")) for flag in ("--allowedTools", "--disallowedTools"))
    assert allowed == {f"mcp__{evals.SERVER}__{tool}" for tool in case.tools} and not allowed & denied
    assert run([{"status": "in_progress"}])["status"] == "RUN_ERROR"
    assert run([done], is_error=True)["status"] == "RUN_ERROR"
    assert run([done], subtype="error_max_turns")["status"] == "RUN_ERROR"


def test_broader_guide_section_counts_only_when_it_covers_the_required_one_and_is_read_to_the_end():
    """Validates REQ-VXVUECHATBOT-026."""
    evals = guide.evals
    case = next(case for case in evals.CASES if case.id == "vxvue-windows-update")
    assert case.section == "tc"

    def page(section, covered, offset, following, **extra):
        value = {"snapshot_id": "s", "section": section, "selected_sections": covered, "text": "지침",
                 "truncated": following is not None, "next_offset": following}
        return {"tool": "get_workflow", "status": "completed", "result": guide.workflow_result(value),
                "arguments": {"section": section, "offset": offset, **extra}}

    broad = ["core", "issue", "tc", "verify", "spec"]
    first, last = page("verify", broad, 0, 100), page("verify", broad, 100, None)
    assert evals.workflow_end(case, [first, last], "s") == 1
    assert evals.workflow_end(case, [page("tc", ["core", "tc", "spec"], 0, None)], "s") == 0
    assert evals.workflow_end(case, [first], "s") is None
    assert evals.workflow_end(case, [last], "s") is None
    assert evals.workflow_end(case, [page("issue", ["core", "issue", "spec"], 0, None)], "s") is None
    assert evals.workflow_end(case, [page("verify", None, 0, None)], "s") is None
    assert evals.workflow_end(case, [page("verify", broad, 0, None, exclude_core=True)], "s") is None
    assert evals.workflow_end(case, [first, page("issue", ["core", "issue", "spec"], 100, None)], "s") is None
    assert evals.workflow_end(case, [first, last], "other") is None


def test_guide_upload_runs_only_the_cases_of_the_changed_product(tmp_path, monkeypatch):
    """Validates REQ-VXVUECHATBOT-028."""
    library = guide.LIBRARIES["VXvue"]
    snapshots = {"vxvue-ai": "s1", "bellalun-server-ai": "s2", "xipl": "s3"}
    key = ("qa_rules", "rule.md")
    old, new = {key: b"old"}, {key: b"new"}
    (tmp_path / "config.toml").write_text(
        f'[mcp_servers.{guide.evals.SERVER}]\nurl = "http://qa/vxvue-desktop/mcp"\n', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(guide, "get_settings", lambda: {"guide_evaluation.cli": "claude"})
    monkeypatch.setattr(guide, "claude_arguments", lambda settings: None)
    monkeypatch.setattr(guide.gate, "capture_snapshots", lambda client, mcp: snapshots)
    monkeypatch.setattr(guide.gate, "download_baseline", lambda client, server: {name: b"skill" for name in guide.gate.SKILL_PATHS})
    monkeypatch.setattr(guide.gate, "local_report_dir", lambda: tmp_path)
    monkeypatch.setattr(guide, "evidence_documents_for_snapshot", lambda *_: {})
    monkeypatch.setattr(guide, "read_operating_inputs", lambda *_: old)
    monkeypatch.setattr(guide, "workflow_inputs", lambda product, inputs, sid: inputs)
    monkeypatch.setattr(guide, "renderer", lambda *_: (None, None))
    preview = {}

    def bridge(*_, preview_id, **__):
        preview["id"] = preview_id
        return nullcontext("http://127.0.0.1/token")

    monkeypatch.setattr(guide, "preview_bridge", bridge)
    ran, failing = [], set()

    def run(case, args, *, skill, preview_url, calls):
        variant = preview_url.split("/")[-2]
        ran.append((case.skill, case.id, variant))
        return {"case": case.id, "status": "FAIL" if (case.id, variant) in failing else "PASS", "model": "m",
                "snapshot_id": snapshots[case.skill], "live_evidence_sha256": ["e"], "source_document": "spec.pdf",
                "source_sha256": "a" * 64, "qa_guide_preview_ids": [preview["id"]] if variant == "candidate" else []}

    monkeypatch.setattr(guide.evals, "run_claude_case", run)

    def upload():
        ran.clear()
        return guide.compare_upload("VXvue", "http://qa", new, {key: guide.digest(b"new")}, False)[0]

    report = upload()
    expected = {case.id for case in guide.evals.CASES if case.skill == library}
    assert report["status"] == "PASS", report["problems"]
    assert {skill for skill, _, _ in ran} == {library} and {name for _, name, _ in ran} == expected
    assert len(ran) == 2 * (len(expected) + 3)
    failing.add(("vxvue-dicom-locator", "candidate"))
    assert upload()["status"] == "REGRESSION"


def test_document_response_cannot_leak_previous_rules():
    document = next(iter(guide.EVIDENCE_DOCUMENTS))
    response = {"result": guide.workflow_result({"results": [
        {"document_id": document, "evidence": "필수 근거"},
        {"document_id": "removed-guide.md", "evidence": "이전 지침"},
    ]})}
    restricted = guide.restrict_document_reply(response, guide.EVIDENCE_DOCUMENTS)
    assert list(guide.evals.payloads(restricted))[0]["results"] == [
        {"document_id": document, "evidence": "필수 근거"},
    ]


def test_preview_allows_current_specification_only_from_frozen_snapshot(monkeypatch):
    document = "(사양서) VXvue 사양서2(270102).pdf"
    old = "(사양서) VXvue 사양서2(261126).pdf"
    seen = []

    def upstream(client, config, message):
        name = message["params"]["name"]
        arguments = message["params"]["arguments"]
        seen.append((name, arguments))
        if name == "get_status":
            result = {"snapshot_id": "fixed", "scope": {"documents": [
                {"document_id": document, "document_kind": "specification", "status": "indexed", "sha256": "a" * 64},
                {"document_id": old, "document_kind": "specification", "status": "archived", "sha256": "b" * 64},
            ]}}
        else:
            result = {"results": [{"document_id": document}, {"document_id": old}]}
        return {"jsonrpc": "2.0", "id": message["id"], "result": guide.workflow_result(result)}

    monkeypatch.setattr(guide, "rpc", upstream)
    snapshots = {"vxvue-ai": "fixed"}
    documents = guide.evidence_documents_for_snapshot(None, {}, snapshots)
    assert document in documents and old not in documents
    assert seen == [("get_status", {"compact": False})]
    with pytest.raises(ValueError, match="자료 판"):
        guide.evidence_documents_for_snapshot(None, {}, {"vxvue-ai": "different"})

    with guide.preview_bridge(None, {}, "get_workflow", None, {"id": "fixed"}, snapshots,
                              evidence_documents=documents) as bridge, httpx.Client(trust_env=False) as client:
        for variant in ("baseline", "candidate"):
            message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "get_document", "arguments": {"snapshot_id": "fixed", "document_id": document},
            }}
            reply = client.post(f"{bridge}/{variant}", json=message).json()
            assert next(guide.evals.payloads(reply))["results"] == [{"document_id": document}]
            message["params"]["arguments"]["document_id"] = old
            assert "error" in client.post(f"{bridge}/{variant}", json=message).json()
