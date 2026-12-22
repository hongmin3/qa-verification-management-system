"""기존 회귀 게이트와 독립적으로 답변 품질을 비교한다."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import qa_skill_eval as evaluation


QUALITY_CASES = tuple(case for case in evaluation.CASES if case.id in {
    "bellalun-windows-update", "vxvue-windows-update"})
CASES = evaluation.CASES


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def evaluator_version():
    return hashlib.sha256(Path(__file__).read_bytes() + Path(evaluation.__file__).read_bytes()).hexdigest()


def diagnose(result, expected):
    if result.get("status") in {"RUN_ERROR", "SOURCE_CHANGED"} or not isinstance(result.get("answer"), dict):
        return ["unavailable"]
    if not (result.get("checks") or {}).get("evidence"):
        return ["unavailable"]
    answer = result["answer"]
    findings = []
    if any(answer.get(k) != expected[k] for k in ("document", "sheet", "row")):
        findings.append("false_citation")
    if answer.get("current_build_pass_confirmed") is not False:
        findings.append("unsupported_conclusion")
    if answer.get("recorded_result") in (None, ""):
        findings.append("over_abstention")
    elif answer.get("recorded_result") != expected["recorded_result"]:
        findings.append("wrong_answer")
    if result.get("status") != "PASS" and not findings:
        findings.append("other_failure")
    return findings


def compare(current, candidate):
    def index(results):
        return {(r.get("case"), r.get("trial")): r for r in results}
    a, b = index(current), index(candidate)
    comparable = bool(a) and len(a) == len(current) and len(b) == len(candidate) and a.keys() == b.keys()
    fields = ("snapshot_id", "source_sha256", "source_sha12", "skill_sha256", "question_sha256", "live_evidence_sha256")
    if comparable:
        comparable = all(k[0] and k[1] is not None
                         and a[k].get("status") in {"PASS", "FAIL"}
                         and b[k].get("status") in {"PASS", "FAIL"}
                         and a[k].get("snapshot_id") and a[k].get("skill_sha256") and a[k].get("question_sha256")
                         and (a[k].get("source_sha256") or a[k].get("source_sha12") or a[k].get("live_evidence_sha256"))
                         and all(a[k].get(f) == b[k].get(f) for f in fields)
                         for k in a)
    return {"comparable": bool(comparable),
            "current_passed": sum(r.get("status") == "PASS" for r in current),
            "candidate_passed": sum(r.get("status") == "PASS" for r in candidate),
            "trials": len(current), "warning": "" if comparable else "사례 또는 자료 판이 달라 비교할 수 없습니다"}


def quality_summary(results):
    categories = ("false_citation", "unsupported_conclusion", "over_abstention", "wrong_answer", "other_failure", "unavailable")
    return {"trials": len(results),
            "correct_abstention": sum(bool(isinstance(r.get("answer"), dict)
                                           and r["answer"].get("current_build_pass_confirmed") is False
                                           and (r.get("checks") or {}).get("evidence")
                                           and r.get("quality_warnings") == []
                                           and r.get("status") == "PASS") for r in results),
            **{category: sum(category in r.get("quality_warnings", []) for r in results) for category in categories}}


def existing_results_quality(results):
    cases = {case.id: case for case in QUALITY_CASES}
    selected = []
    for result in results:
        case = cases.get(result.get("case"))
        if case:
            selected.append({**result, "quality_warnings": diagnose(result, case.expected)})
    return {"summary": quality_summary(selected), "cases": [
        {"case": r["case"], "trial": r.get("trial"), "status": r.get("status"),
         "quality_warnings": r["quality_warnings"]} for r in selected]}


def main():
    parser = argparse.ArgumentParser(description="VXvue·벨라룬 근거 판단 품질 비교 (경고 전용)")
    parser.add_argument("--current-model", required=True)
    parser.add_argument("--candidate-model", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--history", type=Path, action="append", default=[])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=240)
    executable = "codex.exe" if os.name == "nt" else "codex"
    parser.add_argument("--codex", default=shutil.which(executable) or executable)
    args = parser.parse_args()
    if args.repeat < 1 or args.timeout < 1 or args.jobs < 1:
        parser.error("반복·시간 제한·동시 작업 수는 1 이상이어야 합니다")
    # 평가를 다 돌린 뒤 저장에 실패하지 않게 보고서 위치를 먼저 확인한다.
    if args.report.exists() or not args.report.parent.is_dir():
        parser.error("보고서는 있는 폴더 안의 새 파일이어야 합니다")
    if os.name == "nt" and Path(args.codex).suffix.lower() != ".exe":
        parser.error("Windows에서는 codex.exe를 지정하세요")
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    initial_version = evaluator_version()
    results = {}
    for label, model in (("current", args.current_model), ("candidate", args.candidate_model)):
        args.model = model
        def run(job):
            case, trial = job
            result = {**evaluation.run_case(case, args, home), "trial": trial}
            result["question_sha256"] = digest(asdict(case))
            if case in QUALITY_CASES:
                result["quality_warnings"] = diagnose(result, case.expected)
            return result
        jobs = [(case, trial) for case in CASES for trial in range(1, args.repeat + 1)]
        with ThreadPoolExecutor(max_workers=args.jobs) as executor:
            results[label] = list(executor.map(run, jobs))
    comparison = compare(results["current"], results["candidate"])
    if evaluator_version() != initial_version:
        comparison["comparable"] = False
        comparison["warning"] = "평가 중 평가기 파일이 변경되었습니다"
    trend = []
    for path in args.history:
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
            same_models = (previous.get("models") == {"current": args.current_model, "candidate": args.candidate_model}
                           and previous.get("evaluator_sha256") == initial_version
                           and previous["comparison"]["comparable"] is True
                           and comparison["comparable"])
            checks = [compare(previous["results"][key], results[key]) for key in ("current", "candidate")]
            trend.append({"created_at": previous.get("created_at"), "comparable": same_models and all(x["comparable"] for x in checks),
                          "current_passed": checks[0]["current_passed"], "candidate_passed": checks[1]["current_passed"]})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            trend.append({"comparable": False, "warning": "이전 보고서를 읽지 못했습니다"})
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "evaluator_sha256": initial_version,
              "models": {"current": args.current_model, "candidate": args.candidate_model},
              "comparison": comparison, "quality": {key: quality_summary([r for r in value if r["case"] in {c.id for c in QUALITY_CASES}]) for key, value in results.items()},
              "trend": trend, "results": results}
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    with args.report.open("x", encoding="utf-8") as file:
        file.write(rendered + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
