"""기존 Redmine 이슈의 댓글·상태·사용자 정의 항목 수정 (Section 29.10) — 사용자가 해당 초안을 승인한 뒤에만 실행한다.

기본은 시험 실행: 이슈를 읽기만 하고 바뀔 값·댓글 전문·plan_sha256을 만든다.
실제 수정은 --execute 와 --approved-sha 가 모두 있어야 한다. plan_sha256에는 읽은 시점의 이슈 내용이 들어 있어,
시험 실행 뒤 다른 사람이 이슈를 고쳤거나 초안·서버 주소가 바뀌면 해시가 달라져 거부한다.

이슈마다 쓰기는 한 번이다(댓글·상태·항목을 한 요청으로 묶음). 응답이 불확실해도 다시 보내지 않고 재조회로 저장 여부를 가린다.
여러 이슈는 적은 순서대로 처리하고, 하나라도 실패하면 남은 이슈는 건드리지 않는다.

입력 JSON 예(plan.json). 제목·본문·담당자는 이 도구로 바꾸지 않는다.
{"issues": [{"issue_id": 25724, "status_id": 6, "custom_fields": [{"id": 4, "value": "D"}], "notes": "..."}]}

예:
    python update_redmine_issue.py plan.json --out out\\upd            # 시험 실행
    python update_redmine_issue.py plan.json --out out\\upd --execute --approved-sha <sha>
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import say, write_json, write_utf8  # noqa: E402
from register_redmine_issue import REDMINE, Redmine, api_key, load_rules  # noqa: E402

CLOSED, ON_HOLD = 5, 6
STATUS_NAMES = {1: "신규", 5: "완료", 6: "보류", 9: "사양처리", 12: "수정완료", 15: "수정안함"}
CLOSE_REASON, CLOSE_VERSION = 18, 22
NO_CLOSE_REASON_PROJECTS = {107}  # 사양문의에는 Close 사유 항목이 없다.
# 연결 끊김·시간 초과, 잘린 응답, JSON이 아닌 응답. 모두 "저장 여부를 모르는 상태"로 다룬다.
NO_ANSWER = (OSError, http.client.HTTPException, ValueError)
RECHECK_SECONDS = (2, 5, 10)
FIELDS = {"issue_id", "status_id", "custom_fields", "notes"}
YO_ENDING = re.compile(r"(어요|아요|해요|세요|네요|되요|돼요|에요|예요|나요|군요|죠|지요)[.!]?\s*$", re.M)


def text(value) -> str:
    return str(value or "").replace("\r\n", "\n").strip()


def same(a, b) -> bool:
    norm = lambda v: sorted(filter(None, map(text, v))) if isinstance(v, list) else text(v)  # noqa: E731
    return norm(a) == norm(b)


def filled(value) -> bool:
    return any(map(text, value)) if isinstance(value, list) else bool(text(value))


def fields_of(issue: dict) -> dict:
    return {f["id"]: f.get("value") for f in issue.get("custom_fields", [])}


def is_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def is_field(f) -> bool:
    value = f.get("value") if isinstance(f, dict) else None
    return isinstance(f, dict) and is_id(f.get("id")) and (
        isinstance(value, str) or (isinstance(value, list) and all(isinstance(v, str) for v in value)))


def read_plan(path: Path):
    """(항목 목록, 오류 목록). 형식만 본다."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = data.get("issues", [data]) if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        return [], ["수정할 이슈가 없습니다."]
    errors, seen = [], set()
    for item in items:
        if not isinstance(item, dict) or not is_id(item.get("issue_id")):
            errors.append("issue_id는 양의 정수여야 합니다.")
            continue
        tag = f"#{item['issue_id']}: "
        if item["issue_id"] in seen:
            errors.append(tag + "같은 이슈가 두 번 있습니다.")
        seen.add(item["issue_id"])
        unknown = set(item) - FIELDS
        if unknown:
            errors.append(tag + "바꿀 수 없는 항목: " + ", ".join(sorted(unknown)))
        if "status_id" in item and not is_id(item["status_id"]):
            errors.append(tag + "status_id는 양의 정수여야 합니다.")
        if not isinstance(item.get("notes", ""), str):
            errors.append(tag + "notes는 문자열이어야 합니다.")
        fields = item.get("custom_fields", [])
        if not isinstance(fields, list) or not all(map(is_field, fields)):
            errors.append(tag + 'custom_fields 항목은 {"id": 정수, "value": "문자열" 또는 문자열 목록} 형식입니다.')
        elif len({f["id"] for f in fields}) != len(fields):
            errors.append(tag + "custom_fields에 같은 id가 중복됩니다.")
    return items, errors


def payload_of(item: dict) -> dict:
    body = {}
    if "status_id" in item:
        body["status_id"] = item["status_id"]
    if item.get("custom_fields"):
        clean = lambda v: [text(x) for x in v] if isinstance(v, list) else text(v)  # noqa: E731
        body["custom_fields"] = sorted(({"id": f["id"], "value": clean(f["value"])} for f in item["custom_fields"]), key=lambda f: f["id"])
    if text(item.get("notes")):
        body["notes"] = text(item["notes"])
    return body


def check(item: dict, issue: dict, rules):
    """현재 이슈에 대고 계획을 검사한다. (오류, 경고, 바뀌는 값)"""
    errors, warnings, changes = [], [], []
    body, now = payload_of(item), fields_of(issue)
    if (issue.get("project") or {}).get("id") not in rules.ALLOWED_PROJECTS:
        errors.append("허용 프로젝트의 이슈가 아닙니다.")
    status = body.get("status_id", issue["status"]["id"])
    if status != issue["status"]["id"]:
        changes.append(f"상태: {issue['status']['name']}({issue['status']['id']}) → {STATUS_NAMES.get(status, '번호')}({status})")
    names = {f["id"]: f.get("name", "") for f in issue.get("custom_fields", [])}
    after = dict(now)
    for f in body.get("custom_fields", []):
        if f["id"] not in now:
            errors.append(f"이 이슈에 없는 항목입니다: cf {f['id']}")
        elif isinstance(now[f["id"]], list) != isinstance(f["value"], list):
            errors.append(f"값 형식(문자열·목록)이 현재 값과 다릅니다: cf {f['id']}")
        elif not same(now[f["id"]], f["value"]):
            changes.append(f"{names[f['id']]}(cf {f['id']}): {now[f['id']] if filled(now[f['id']]) else '(빈 값)'} → {f['value'] if filled(f['value']) else '(빈 값)'}")
        after[f["id"]] = f["value"]
    close = {n: filled(after.get(i)) for i, n in ((CLOSE_REASON, "Close 사유"), (CLOSE_VERSION, "Close Version"))}
    if CLOSE_REASON not in now and issue["project"]["id"] in NO_CLOSE_REASON_PROJECTS:
        close.pop("Close 사유")
    # 이미 완료·보류인 이슈에 댓글만 더할 때는 보지 않는다.
    touched = status != issue["status"]["id"] or {CLOSE_REASON, CLOSE_VERSION} & {f["id"] for f in body.get("custom_fields", [])}
    if touched and status == CLOSED and not all(close.values()):
        errors.append("완료 상태에는 " + "·".join(n for n, has in close.items() if not has) + " 값이 필요합니다.")
    if touched and status == ON_HOLD and any(close.values()):
        errors.append("보류는 종료가 아니므로 " + "·".join(n for n, has in close.items() if has) + " 값을 비워야 합니다.")
    note = body.get("notes", "")
    if not changes and not note:
        errors.append("바뀌는 값과 댓글이 없습니다.")
    if note and any(text(j.get("notes")) == note for j in issue.get("journals", [])):
        errors.append("같은 댓글이 이미 있습니다.")
    values = [f["value"] for f in body.get("custom_fields", [])]
    written = "\n".join([note] + [x for v in values for x in (v if isinstance(v, list) else [v])])
    for pattern, label in rules.SECRET_PATTERNS:
        if pattern.search(written):
            errors.append(f"민감정보로 보이는 값이 있습니다: {label}.")
    if YO_ENDING.search(note):
        warnings.append('댓글에 "-요" 어미가 있습니다(Section 29.7).')
    return errors, warnings, changes


def plan_sha(rows, base_url: str) -> str:
    """승인 대상: 서버 주소·읽은 시점의 이슈 내용·전송 내용."""
    bound = [base_url.rstrip("/")] + [{"current": cur, "issue": payload_of(i)} for i, cur in rows]
    return hashlib.sha256(json.dumps(bound, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def fetch(rm, number: int):
    try:
        status, data = rm.call("GET", f"/issues/{number}.json", params={"include": "journals"})
    except NO_ANSWER as exc:
        return None, type(exc).__name__
    return (data.get("issue") if status == 200 else None), f"HTTP {status}"


def verify(item: dict, before: dict, after: dict) -> dict:
    body, old, new = payload_of(item), fields_of(before), fields_of(after)
    wanted = {f["id"]: f["value"] for f in body.get("custom_fields", [])}
    known = {j["id"] for j in before.get("journals", [])}
    added = [text(j.get("notes")) for j in after.get("journals", []) if j["id"] not in known]
    return {"상태": after["status"]["id"] == body.get("status_id", before["status"]["id"]),
            "항목": set(new) == set(old) and all(same(new[k], v) for k, v in {**old, **wanted}.items()),
            "댓글": "notes" not in body or added.count(body["notes"]) == 1,
            "제목·본문 그대로": (after.get("subject"), after.get("description")) == (before.get("subject"), before.get("description"))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", type=Path, help="수정 계획 JSON(UTF-8)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--execute", action="store_true", help="실제 수정(쓰기). 없으면 시험 실행")
    ap.add_argument("--approved-sha", help="사용자가 승인한 시험 실행의 plan_sha256")
    ap.add_argument("--base-url", default=REDMINE)
    args = ap.parse_args(argv)
    report = {"mode": "execute" if args.execute else "dry-run", "plan_sha256": None, "errors": [], "warnings": [],
              "issues": [], "writes": 0}

    def save() -> Path:
        write_json(args.out / "result.json", report)
        lines = [f"# Redmine 이슈 수정 {'실행' if args.execute else '시험 실행'} 결과", "",
                 f"- plan_sha256: {report['plan_sha256'] or '-'}", f"- 쓰기 횟수: {report['writes']}"]
        lines += [f"- 오류: {e}" for e in report["errors"]] + [f"- 경고: {w}" for w in report["warnings"]]
        for row in report["issues"]:
            lines += ["", f"## #{row['issue_id']} {row['subject']}", ""] + [f"- {c}" for c in row["changes"]]
            lines += [f"- 결과: {row['result']}"] if row.get("result") else []
            lines += ["", "```text", row["notes"], "```"] if row["notes"] else []
        return write_utf8(args.out / "result.md", "\n".join(lines) + "\n")

    def finish(code: int) -> int:
        if report["plan_sha256"] is None:  # 거부된 계획의 값은 남기지 않는다. 민감정보가 결과 파일에 저장되는 것을 막는다.
            for row in report["issues"]:
                row.update(changes=[], notes="")
        out = save()
        say(f"[{report['mode']}] {'성공' if code == 0 else f'중단(코드 {code})'} · 이슈 {len(report['issues'])}건 · "
            f"sha {str(report['plan_sha256'])[:12]} · 쓰기 {report['writes']}회 -> {out}")
        return code

    try:
        items, report["errors"] = read_plan(args.plan)
    except (OSError, ValueError) as exc:
        items, report["errors"] = [], [f"계획 파일을 읽지 못했습니다({type(exc).__name__})."]
    if report["errors"]:
        return finish(1)
    key = api_key()
    if not key:
        report["errors"].append("REDMINE_API_KEY가 없습니다. 수정하지 않았습니다.")
        return finish(4)
    rm, rules, rows = Redmine(args.base_url, key), load_rules(), []
    for item in items:
        issue, why = fetch(rm, item["issue_id"])
        if issue is None:
            report["errors"].append(f"#{item['issue_id']}: 조회 실패({why})")
            return finish(5)
        errors, warnings, changes = check(item, issue, rules)
        report["errors"] += [f"#{item['issue_id']}: {e}" for e in errors]
        report["warnings"] += [f"#{item['issue_id']}: {w}" for w in warnings]
        report["issues"].append({"issue_id": item["issue_id"], "subject": issue.get("subject"), "changes": changes,
                                 "notes": payload_of(item).get("notes", "")})
        rows.append((item, issue))
    if report["errors"]:
        return finish(1)
    report["plan_sha256"] = plan_sha(rows, args.base_url)
    if not args.execute:
        return finish(0)
    if args.approved_sha != report["plan_sha256"]:
        report["errors"].append("--approved-sha가 현재 계획과 다릅니다. 초안이나 이슈가 바뀌었으니 다시 승인받아야 합니다.")
        return finish(3)

    for row in report["issues"]:
        row["result"] = "수정하지 않음"
    for (item, before), row in zip(rows, report["issues"]):
        number = item["issue_id"]
        latest, why = fetch(rm, number)  # 앞 이슈를 처리하는 사이에 바뀌었는지 쓰기 직전에 다시 본다.
        if latest != before:
            report["errors"].append(f"#{number}: 쓰기 직전에 " + (f"조회 실패({why})" if latest is None else "이슈가 바뀌었습니다."))
            return finish(5)
        row["result"] = "쓰기 시도 중. 이 문구가 남아 있으면 이슈를 직접 확인해야 합니다."
        save()  # 도중에 꺼져도 어디까지 갔는지 남긴다.
        try:
            status, data = rm.call("PUT", f"/issues/{number}.json", {"issue": payload_of(item)})
            answered = status < 500 and status != 408  # 중간 서버의 시간 초과는 뒤에서 저장이 이어질 수 있다.
            answer = f"HTTP {status}" + (f" {data['error']}" if data.get("error") else "")
        except NO_ANSWER as exc:
            answered, answer = False, f"응답 없음({type(exc).__name__})"
        report["writes"] = rm.writes
        after, why = fetch(rm, number)
        for wait in () if answered else RECHECK_SECONDS:  # 늦게 저장될 수 있으므로 읽기만 몇 번 더 한다.
            if after is not None and all(verify(item, before, after).values()):
                break
            time.sleep(wait)
            after, why = fetch(rm, number)
        if after is None:
            row["result"] = f"{answer}, 저장 여부 확인 못 함"
            report["errors"].append(f"#{number}: 재조회 실패({why}). 다시 실행하기 전에 이슈를 직접 확인해야 합니다.")
            return finish(6)
        checks = verify(item, before, after)
        row["verify"] = checks
        row["result"] = answer + " · " + ", ".join(f"{k} {'일치' if ok else '불일치'}" for k, ok in checks.items())
        if not all(checks.values()):
            report["errors"].append(f"#{number}: 저장값이 계획과 다릅니다. 남은 이슈는 수정하지 않았습니다." if answered else
                                    f"#{number}: 응답이 불확실하고 저장도 확인되지 않습니다. 늦게 저장될 수 있으니 이슈를 직접 확인해야 합니다.")
            return finish(7 if answered else 6)
    return finish(0)


if __name__ == "__main__":
    raise SystemExit(main())
