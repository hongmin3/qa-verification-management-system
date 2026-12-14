from scripts.qa_quality_eval import diagnose, compare, existing_results_quality, quality_summary


def test_paired_diagnostics_distinguish_abstention_and_false_citation():
    good = {"case": "bellalun-windows-update", "status": "PASS", "checks": {"evidence": True}, "answer": {
        "document": "doc", "sheet": "Checklist", "row": 6,
        "recorded_result": "Pass", "current_build_pass_confirmed": False}}
    expected = dict(good["answer"])
    assert diagnose(good, expected) == []
    wrong = {**good, "answer": {**expected, "row": 8, "current_build_pass_confirmed": True}}
    assert set(diagnose(wrong, expected)) == {"false_citation", "unsupported_conclusion"}
    deferred = {**good, "answer": {**expected, "recorded_result": ""}}
    assert diagnose(deferred, expected) == ["over_abstention"]
    assert diagnose({**good, "status": "RUN_ERROR", "answer": None}, expected) == ["unavailable"]


def test_model_comparison_requires_same_source_and_case():
    result = {"case": "x", "trial": 1, "snapshot_id": "s", "skill_sha256": "h", "source_sha12": "d", "question_sha256": "q", "status": "PASS"}
    assert compare([result], [dict(result)])["comparable"]
    assert not compare([result], [{**result, "snapshot_id": "other"}])["comparable"]
    assert not compare([result], [{**result, "case": "y"}])["comparable"]
    assert not compare([result], [{**result, "status": "RUN_ERROR"}])["comparable"]
    assert not compare([{**result, "skill_sha256": None}], [{**result, "skill_sha256": None}])["comparable"]
    assert not compare([{**result, "source_sha12": None}], [{**result, "source_sha12": None}])["comparable"]
    assert not compare([result], [{**result, "question_sha256": "other"}])["comparable"]
    without_status = {key: value for key, value in result.items() if key != "status"}
    assert not compare([result], [without_status])["comparable"]
    assert not compare([{**result, "trial": None}], [{**result, "trial": None}])["comparable"]


def test_existing_comparison_reuses_only_quality_cases():
    rows = [{"case": "bellalun-windows-update", "status": "RUN_ERROR", "trial": 1},
            {"case": "vxvue-dicom-locator", "status": "PASS", "trial": 1}]
    report = existing_results_quality(rows)
    assert report["summary"]["trials"] == 1
    assert report["summary"]["unavailable"] == 1
    assert report["cases"][0]["quality_warnings"] == ["unavailable"]


def test_abstention_counts_require_correct_answer_and_evidence():
    base = {"answer": {"current_build_pass_confirmed": False}, "status": "PASS", "checks": {"evidence": True},
            "quality_warnings": []}
    rows = [base, {**base, "checks": {}}, {key: value for key, value in base.items() if key != "quality_warnings"}, {**base, "quality_warnings": ["over_abstention"]},
            {**base, "quality_warnings": ["false_citation"]}, {**base, "status": "FAIL"}]
    assert quality_summary(rows)["correct_abstention"] == 1
