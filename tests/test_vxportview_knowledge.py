"""Validates: REQ-SYNC-005."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.product_config import can_manual_upload, load_product_config
from app.core.product_knowledge import scan_source
from app.core import knowledge_push
from app.main import app
from app.modules.knowledge import router as knowledge_router


@pytest.fixture
def portview(tmp_path, monkeypatch):
    monkeypatch.setenv("QA_KNOWLEDGE_DIR_VXPORTVIEW", str(tmp_path))
    config = load_product_config("vxportview")
    pdf = tmp_path / "(사양서) VXPortView ALM 사양서(261215).pdf"
    md = pdf.with_suffix(".md")
    pdf.write_bytes(b"test PDF")
    md.write_text("# test SRS", encoding="utf-8")
    (tmp_path / "srs-export.json").write_text(json.dumps({
        "edition": "2026-12-15",
        "sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (pdf, md)},
    }), encoding="utf-8")
    return config, pdf, md


def test_profile_selects_current_pdf_and_top_level_tc_and_rules(portview):
    config, pdf, _ = portview
    source = Path(config.knowledge_source.dir)
    settings = "(TC) VXPortView Settings TC(261215).xlsx"
    rules = "(기준) VXPortView TC 작성 기준_261209.md"
    archive = source / "_이전판"
    archive.mkdir()
    (archive / "(TC) Other.xlsx").touch()
    for name in (settings, rules, "(TC) VXPortView Settings TC(261214).xlsx", "(사양서) OneNote.pdf"):
        (source / name).touch()

    knowledge_push._validate_published_srs(config, source)
    assert {(entry.kind, entry.file_name) for entry in scan_source(config).selected} == {
        ("specification", pdf.name), ("testcase", settings), ("qa_rules", rules),
    }
    assert can_manual_upload(config, "testcase")
    assert not can_manual_upload(config, "specification")
    assert not config.qa_intelligence.enabled


@pytest.mark.parametrize("damage", ["hash", "missing", "second-pdf"])
def test_bad_srs_never_reaches_upload(monkeypatch, portview, damage):
    config, pdf, md = portview
    if damage == "hash":
        md.write_text("changed", encoding="utf-8")
    elif damage == "missing":
        md.unlink()
    else:
        pdf.with_name("(사양서) VXPortView ALM 사양서(261216).pdf").touch()
    monkeypatch.setattr(knowledge_push, "sync_product", lambda *a, **kw: pytest.fail("invalid SRS was copied"))

    result = knowledge_push.push_product(config.product, "http://example.invalid", dry_run=True)
    assert result["status"] == "FAILED"
    assert "SRS 세트 검사 실패" in result["detail"]


def test_generated_specification_has_no_screen_write_route(portview, monkeypatch):
    config, pdf, _ = portview
    monkeypatch.setattr(knowledge_router.storage, "get_document", lambda _id: {
        "product": config.product, "kind": "specification", "path": str(pdf), "name": pdf.name,
    })
    client = TestClient(app)
    uploaded = client.post("/knowledge/products/vxportview/documents", data={
        "kind": "specification", "source": "knowledge_folder",
    }, files={"file": (pdf.name, b"replacement", "application/pdf")})
    deleted = client.post("/knowledge/delete/100", data={"source": "knowledge_folder"})
    assert uploaded.status_code == deleted.status_code == 409
    assert pdf.read_bytes() == b"test PDF"
