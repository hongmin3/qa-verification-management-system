"""QA Intelligence 점검 한 번의 실행 순서 (SPEC REQ-DAILY-001, specs/qa-intelligence.md).

    잠금 → 사전 점검 → SRS 수집 → 이슈 수집 → TC 색인 → 스냅샷 저장 + 변경 이벤트 저장
    → AI 없는 계산(삭제 SRS 참조, 주 1회 사양–TC 연결 점검)
    → 분석 대상 고르기 → 후보 압축 → Claude Skill → 근거 검증 → Finding 저장
    → (주 1회) 매뉴얼 누락 후보 점검 → 초안 Excel → 실행 결과 → 메일

변경이 없으면 AI 를 부르지 않는다(NFR-QAINTEL-001). 수집이 믿을 수 없으면 스냅샷 기준을 옮기지
않는다(REQ-QAINTEL-009). AI 만 실패하면 이벤트를 남겨 다음 실행에서 다시 분석한다(REQ-QAINTEL-006).
Claude 사용량 한도에 걸리면 남은 AI 작업을 멈추고 초기화 시각을 기록한다(REQ-QAINTEL-025).

외부와 닿는 부분(Polarion, Claude, 메일, 규칙 확인, 지식 파일 위치, 사양서 조각)은 모두 인자로 바꿔
끼울 수 있다. 테스트는 가짜를 넣고, 운영은 `scripts/run_daily_qa.py` 가 기본값으로 부른다.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html import escape as escape_html
from pathlib import Path

from app.core.claude_cli import login_status as claude_login_status
from app.modules.daily_qa import automation_policy, claude_limits, issue_audit, limit_evidence, packages, report, result_cache, rules, snapshots
from app.modules.daily_qa.agent_runner import ClaudeRunner, FakeRunner
from app.modules.daily_qa.cancellation import RunCancelled, bind_lock
from app.modules.daily_qa.change_events import (
    ANALYSIS_ORDER,
    COMMENT,
    ENTITY_SRS,
    FIXED_ISSUE,
    ISSUE_AUDIT,
    ISSUE_AUDIT_TARGET,
    SPEC_COVERAGE,
    SRS_CREATED,
    SRS_REMOVED,
    SRS_UPDATED,
    TC_CHECK,
    TC_DRAFT,
    ChangeEvent,
    detect_issue_events,
    detect_srs_events,
    group_targets,
    merge_comment_targets,
)
from app.modules.daily_qa.checklist_xlsx import coverage_rows_from_finding, draft_rows_from_finding, write_draft
from app.modules.daily_qa.collector import CollectionError, collect_issues, collect_srs, fetch_all_comments
from app.modules.daily_qa.evidence_validation import draft_key, validate_finding
from app.modules.daily_qa.intelligence import ANALYSIS_SKILLS, ON_DEMAND_SKILLS, AnalysisTarget, Corpus, build_item, build_tasks
from app.modules.daily_qa.input_budget import select_backlog, split_tasks
from app.core import claude_usage
from app.core.notifier import mask_address
from app.modules.daily_qa import execution_budget
from app.modules.daily_qa.polarion import PolarionError, ReadOnlyPolarionClient
from app.modules.daily_qa.schema import (
    ANALYSIS_SKILL_NAMES,
    SKILL_ALIASES,
    SKILL_COVERAGE,
    SKILL_E,
    SKILL_F,
    SKILL_TC_DRAFT,
    ResultFileError,
    parse_result,
)
from app.modules.daily_qa.settings import WEEKDAYS, DailyQaSettings
from app.modules.daily_qa.srs_snapshot import diff_snapshots
from app.modules.daily_qa.store import RUN_STATUSES, DailyQaStore, now_iso
from app.modules.daily_qa.tc_index import build_index
from app.modules.daily_qa.workspace import WorkspaceError, prepare, write_context, write_task_input

logger = logging.getLogger("regression_analyzer")

LOCK_STALE_SECONDS = 6 * 3600
#: 상태 키 (제품 slug 가 앞에 붙는다: `vxvue:claude_limit`, REQ-QAINTEL-023).
#: `manual_check_due` 는 매뉴얼 점검이 자동이던 때의 키다. 이제 읽지도 쓰지도 않는다 (REQ-QAINTEL-034).
STATE_MANUAL_DUE = "manual_check_due"
STATE_CLAUDE_LIMIT = "claude_limit"
STATE_CATCHUP_AFTER = "catchup_after"
#: 개편 전 전역 상태 키. 옛 제품만 한 번 읽는다.
LEGACY_STATE_B_PENDING = "spec_change_pending"
#: 사람이 버튼으로 요청하는 실행 (REQ-QAINTEL-016·032·034). `--on-demand` 값이다.
ON_DEMAND_TC_CHECK = "tc-check"
ON_DEMAND_TC_DRAFT = "tc-draft"
ON_DEMAND_MANUAL = "manual-check"
ON_DEMAND_KINDS = (ON_DEMAND_TC_CHECK, ON_DEMAND_TC_DRAFT, ON_DEMAND_MANUAL)
ON_DEMAND_LABELS = {ON_DEMAND_TC_CHECK: "TC 점검", ON_DEMAND_TC_DRAFT: "검증 TC 초안", ON_DEMAND_MANUAL: "매뉴얼 점검"}
ON_DEMAND_REFUSALS = {
    ON_DEMAND_TC_CHECK: "사양 변경 분석에서만 TC 점검을 할 수 있습니다.",
    ON_DEMAND_TC_DRAFT: "수정 완료 이슈 분석에서만 검증 TC 초안을 만들 수 있습니다.",
}
#: 요청 실행이 저장하는 Finding 의 분석 종류.
ON_DEMAND_STORED_KIND = {ON_DEMAND_TC_CHECK: TC_CHECK, ON_DEMAND_TC_DRAFT: TC_DRAFT}
#: AI 단계 키 (단계 상태에 쓴다). 분석 종류 이름을 그대로 쓴다.
AI_STAGES = (*ANALYSIS_ORDER, "F")
SRS_REMOVED_ANALYSIS = "SRS_REMOVED"


@dataclass
class Inputs:
    """지식 폴더에서 읽을 파일. 기본값은 수집된 지식 사본(`data/product_knowledge`)이다."""

    tc_paths: list[Path] = field(default_factory=list)
    manuals: dict[str, str] = field(default_factory=dict)
    checklist_template: Path | None = None


class RunLocked(RuntimeError):
    pass


class _Lock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if lock_is_stale(self.path):
            self.path.unlink(missing_ok=True)
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise RunLocked(f"다른 QA Agent 점검이 실행 중입니다 ({self.path}).") from exc
        os.write(descriptor, str(os.getpid()).encode())
        os.close(descriptor)
        self.owner = self.path.read_text(encoding="utf-8")
        return self

    def bind(self, run_id: str, product: str) -> None:
        if self.path.read_text(encoding="utf-8") != self.owner:
            raise RunLocked("실행 잠금의 소유자가 바뀌었습니다.")
        bind_lock(self.path, run_id, product)
        self.owner = self.path.read_text(encoding="utf-8")

    def __exit__(self, *_):
        if self.path.exists() and self.path.read_text(encoding="utf-8") == self.owner:
            self.path.unlink(missing_ok=True)


def lock_is_stale(path: Path) -> bool:
    return path.exists() and time.time() - path.stat().st_mtime > LOCK_STALE_SECONDS


def is_running(cfg: DailyQaSettings) -> bool:
    """실행 잠금이 있고 6시간이 지나지 않았는가 (REQ-QAINTEL-021)."""
    return cfg.lock_path.exists() and not lock_is_stale(cfg.lock_path)


def default_inputs(product: str, root: Path, checklist_marker: str = "") -> Inputs:
    from app.core.product_knowledge import KIND_MANUAL, KIND_TESTCASE, collected_assets, collected_path

    tc_paths = [collected_path(product, asset, root) for asset in collected_assets(product, KIND_TESTCASE, root)]
    template = next((path for path in tc_paths if checklist_marker and checklist_marker in path.name), None)
    manuals: dict[str, str] = {}
    for asset in collected_assets(product, KIND_MANUAL, root):
        normalized = asset.get("normalized_path") or ""
        path = (root / normalized) if normalized and not Path(normalized).is_absolute() else Path(normalized)
        if normalized and not path.is_file():
            from app.core.product_knowledge import product_dir

            path = product_dir(product, root) / normalized
        if normalized and path.is_file():
            manuals[f"{Path(asset['file_name']).stem}.txt"] = path.read_text(encoding="utf-8", errors="replace")
    return Inputs(tc_paths=[path for path in tc_paths if path.is_file()], manuals=manuals, checklist_template=template)


def default_spec_chunks(product: str, cfg: DailyQaSettings) -> tuple[list, dict, list[str]]:
    """Knowledge 에 등록한 사양서 조각 (기존 문서 로더 재사용, REQ-QAINTEL-011). 실패는 이름만 남긴다."""
    from app.core.knowledge_documents import load_specification_chunks
    from app.core.storage import Storage

    failures: list[dict] = []
    documents = Storage(db_path=cfg.db_path).active_documents("specification", product)
    chunks, _, labels = load_specification_chunks(documents, failures=failures)
    return chunks, labels, [str(item.get("name") or item.get("id") or "") for item in failures]


def _usage_lines(reading: dict) -> dict:
    """`Contract: UsageReading` 값을 메일 본문 줄로 바꾼다. 값을 모르면 `사용률 미확인`이다."""
    def percent(value) -> str:
        return "사용률 미확인" if value is None else f"{value:g}%"
    before, after = reading.get("before") or {}, reading.get("after") or {}
    return {
        "5시간 사용률": f"실행 전 {percent(before.get('five_hour'))} → 실행 후 {percent(after.get('five_hour'))}"
                      + (f" · 초기화 {after.get('five_hour_resets_kst') or before.get('five_hour_resets_kst')}" if (after.get('five_hour_resets_kst') or before.get('five_hour_resets_kst')) else ""),
        "주간 사용률": f"실행 전 {percent(before.get('seven_day'))} → 실행 후 {percent(after.get('seven_day'))}"
                      + (f" · 초기화 {after.get('seven_day_resets_kst') or before.get('seven_day_resets_kst')}" if (after.get('seven_day_resets_kst') or before.get('seven_day_resets_kst')) else ""),
    }


def _saved_usage_reading() -> dict:
    try:
        return claude_usage.saved_reading()
    except Exception:  # noqa: BLE001 - 사용량 기록을 못 읽어도 점검은 계속한다
        return {"five_hour": None, "seven_day": None, "measured_at": ""}


def _mail_note(email: dict, recipients: tuple[str, ...], now: datetime) -> str:
    """메일 단계 비고: `발송 <한국 시간> · 수신 <가린 주소> · Message-ID <값>` (REQ-MAIL-002). 주소 원문은 쓰지 않는다."""
    masks = list(email.get("recipient_masks") or []) or [mask_address(item) for item in recipients]
    stamp = now.astimezone(claude_limits.KST).strftime("%Y-%m-%d %H:%M")
    return f"발송 {stamp} · 수신 {', '.join(masks) or '기본 수신자'} · Message-ID {email.get('message_id') or '확인 못 함'}"


def _stage(status: str, note: str = "", **counts) -> dict:
    return {"status": status, "note": note, **({"counts": counts} if counts else {})}


def _is_weekly(today: datetime, weekly_day: str) -> bool:
    local = today.astimezone(claude_limits.KST) if today.tzinfo else today
    return WEEKDAYS[local.weekday()] == weekly_day


def run_daily(
    cfg: DailyQaSettings,
    *,
    today: datetime | None = None,
    dry_run: bool = False,
    force_weekly: bool = False,
    polarion_factory: Callable[[], ReadOnlyPolarionClient] | None = None,
    runner=None,
    inputs: Inputs | None = None,
    rules_state: rules.RulesState | None = None,
    send_email: Callable[[str, str, str, tuple[str, ...]], dict] | None = None,
    store: DailyQaStore | None = None,
    spec_chunks_loader: Callable[[], tuple[list, dict, list[str]]] | None = None,
    trigger: str = "scheduled",
    since: date | None = None,
    until: date | None = None,
    issue_audit: bool = False,
    on_demand: str = "",
    finding_id: int | None = None,
    selection_id: str = "",
    analysis_scope: str = "all",
    deferred_since: date | None = None,
    deferred_until: date | None = None,
) -> dict:
    """`since`·`until` 을 주면 그 기간의 변경을 분석한다 (REQ-QAINTEL-027).

    기준은 `since` 날짜(또는 그 전 가장 가까운) 스냅샷이다. `until` 이 오늘이면 Polarion 을 새로 읽고,
    지난 날이면 그날(또는 그 전 가장 가까운) 저장 스냅샷을 쓴다. 지난 날 기간은 스냅샷을 저장하지 않는다.
    """
    today = today or datetime.now(claude_limits.KST)
    store = store or DailyQaStore(cfg.db_path)
    with _Lock(cfg.lock_path) as lock:
        run_id = f"{today.strftime('%Y%m%d-%H%M%S')}-{cfg.slug}"
        store.create_run(run_id, dry_run, cfg.slug)
        lock.bind(run_id, cfg.slug)
        run = None
        try:
            run = _Run(cfg, store, run_id, today, dry_run, force_weekly, polarion_factory, runner, inputs,
                       rules_state, spec_chunks_loader, trigger, since, until, issue_audit=issue_audit,
                       on_demand=on_demand, finding_id=finding_id, selection_id=selection_id, analysis_scope=analysis_scope,
                       sender=send_email, deferred_since=deferred_since, deferred_until=deferred_until)
            outcome = run.execute()
            run._check_cancel()
        except RunCancelled:
            outcome = run._cancelled_outcome()
        except Exception as exc:  # 예상 못 한 오류도 실행 기록과 메일에 남긴다
            logger.exception("daily_qa_crashed run=%s", run_id)
            summary = report.summarize([], 0)
            if run is not None:
                # 멈추기 전에 쓴 Claude 사용량도 비용 대시보드에 남긴다 (REQ-QAINTEL-026).
                summary.update({"product": cfg.slug, "trigger": trigger, "claude_calls": run.claude_calls,
                                "token_usage": run.token_usage, "result_cache_hits": run.result_cache["hits"],
                                "result_cache": run.result_cache})
            outcome = {"stages": {"preflight": _stage("failed", f"예상 못 한 오류: {type(exc).__name__}")},
                       "status": "FAILED", "summary": summary, "rules_warning": ""}
        if run is not None:
            run.restore_deferred()   # 성공·한도·중단·실패 어느 쪽이든 끝나지 않은 밀린 변경은 되돌린다 (REQ-ALMCHG-005 6번)
        if on_demand or selection_id or trigger in ('prepare', 'collect') or (cfg.savings_enabled and trigger.startswith("manual")) or outcome["status"] == "CANCELLED":
            # 버튼으로 요청한 실행은 누른 사람이 화면에서 결과를 본다. 메일을 보내지 않는다.
            store.set_email_status(run_id, "skipped")
            outcome["status"] = store.finish_run(run_id, outcome["status"], outcome["stages"], outcome["summary"])
            progress = (store.get_run(run_id) or {}).get("progress") or {}
            cancelled = outcome["status"] == "CANCELLED"
            store.update_progress(run_id, {**progress, "phase": "cancelled" if cancelled else "finished",
                                          "label": "사용자 중단" if cancelled else "완료", "updated_at": now_iso()})
            outcome.update({"run_id": run_id, "email": {"status": "skipped"}})
            return outcome
        base = cfg.review_base_url
        review_url = f"{base}/qa-agent/runs/{run_id}" if base else f"/qa-agent/runs/{run_id}"
        sender = send_email or _default_sender
        progress = (store.get_run(run_id) or {}).get("progress") or {}
        if not store.begin_email(run_id, {**progress, "phase": "email", "label": "메일", "updated_at": now_iso()}, outcome["stages"]):
            outcome = run._cancelled_outcome()
            store.set_email_status(run_id, "skipped")
            store.finish_run(run_id, "CANCELLED", outcome["stages"], outcome["summary"])
            store.update_progress(run_id, {**progress, "phase": "cancelled", "label": "사용자 중단", "updated_at": now_iso()})
            outcome.update({"run_id": run_id, "email": {"status": "skipped"}})
            return outcome
        try:
            from app.modules.daily_qa.scheduled_jobs import schedule_settings
            outcome["summary"]["automation_policy"] = automation_policy.get_policy(store, cfg.slug)
            outcome["summary"]["automatic_resume_enabled"] = bool(not cfg.savings_enabled and cfg.enabled and schedule_settings()["enabled"])
            outcome["summary"]["pending_analysis_events"] = len(store.list_events(product=cfg.slug, statuses=("pending", "failed")))
            usage = None
            if cfg.savings_enabled:
                # 보조 정보(다음 실행 시각·사용량)를 못 읽어도 요약 메일은 나간다. 그 줄만 빠진다.
                try:
                    next_run = automation_policy.next_run(cfg, store, schedule_settings(), today)
                    outcome["summary"]["next_run"] = next_run.astimezone(claude_limits.KST).strftime("%Y-%m-%d %H:%M") if next_run else ""
                except Exception as exc:  # noqa: BLE001
                    logger.warning("daily_qa_mail_next_run_failed run=%s error_type=%s", run_id, type(exc).__name__)
                try:
                    usage = claude_usage.reading_for_run(run_id, store.storage, before=outcome["summary"].get("usage_before"))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("daily_qa_mail_usage_failed run=%s error_type=%s", run_id, type(exc).__name__)
            subject, text, body = report.build_email(
                run_id, RUN_STATUSES[outcome["status"]], outcome["stages"], outcome["summary"], review_url, outcome["rules_warning"],
                product=cfg.product, usage=usage,
            )
            # 진행 중인 분석은 끝내고, 발송 직전에 현재 제품 설정을 다시 읽는다 (REQ-QAINTEL-038).
            if automation_policy.get_policy(store, cfg.slug)["mode"] == "off":
                email = {"status": "skipped", "reason": "자동 점검이 중지되어 메일을 보내지 않았습니다."}
            else:
                email = sender(subject, text, body, cfg.email_to)
        except Exception as exc:
            # 사용자 제공 발송기도 실행 잠금과 종료 기록을 남긴다.
            email = {"status": "failed", "error": type(exc).__name__}
        store.set_email_status(run_id, str(email.get("status", "")))
        sent = email.get("status") == "sent"
        outcome["stages"]["email"] = _stage("failed" if email.get("status") == "failed" else "ok" if sent else "skipped",
                                            _mail_note(email, cfg.email_to, datetime.now(timezone.utc)) if sent
                                            else str(email.get("error") or email.get("reason") or ""))
        if email.get("status") == "failed" and outcome["status"] != "FAILED":
            outcome["status"] = "PARTIAL"
        store.finish_run(run_id, outcome["status"], outcome["stages"], outcome["summary"])
        store.update_progress(run_id, {**progress, "phase": "finished", "label": "완료", "updated_at": now_iso()})
        outcome.update({"run_id": run_id, "email": email})
        return outcome


def _default_sender(subject: str, text: str, body: str, recipients: tuple[str, ...]) -> dict:
    from app.core.notifier import send_report

    return send_report(subject, text, body, recipients)


def _load_json_state(store: DailyQaStore, key: str, default):
    raw = store.get_state(key)
    if not raw:
        return default
    try:
        value = json.loads(raw)
    except ValueError:
        logger.warning("daily_qa_state_unreadable key=%s", key)
        return default
    return value if isinstance(value, type(default)) else default


def capture_limit_evidence(limit: claude_limits.LimitInfo, cfg: DailyQaSettings) -> list[str]:
    """한도에 걸린 순간의 Claude `/usage` 화면을 증거로 찍는다 (REQ-QAINTEL-039). 실패해도 예외를 내지 않는다. 저장한 파일 이름을 돌려준다."""
    result = limit_evidence.capture(limit, claude_command=cfg.claude_command, claude_token=cfg.claude_token)
    return list(getattr(result, "files", None) or [])


def active_limit(store: DailyQaStore, cfg: DailyQaSettings, now: datetime | None = None) -> claude_limits.LimitInfo | None:
    info = claude_limits.load(store.get_state(cfg.state_key(STATE_CLAUDE_LIMIT)))
    return info if info and info.active(now, cfg.claude_token) else None


def _tc_key(tc_ref: dict | None) -> tuple:
    if not tc_ref:
        return ()
    workbook, sheet = tc_ref.get("workbook", ""), tc_ref.get("sheet", "")
    return (workbook, sheet, tc_ref.get("tc_id")) if tc_ref.get("tc_id") else (workbook, sheet, int(tc_ref.get("row") or 0))


def _finding_key(item: dict) -> tuple:
    key = (item["subject"], item["verdict"], _tc_key(item.get("tc_ref")), draft_key(item))
    if item.get("analysis_type") in (TC_CHECK, TC_DRAFT):
        return (*key, item["analysis_type"], (item.get("sections") or {}).get("source_finding"))
    return key


class _OpenFindings:
    """Finding 저장 창구. 같은 기록인지 가리는 기준은 점검·대상·판정·대상 TC 위치·초안 제목이다 (REQ-DAILY-018).

    대상 TC 를 기준에 넣어, 같은 SRS 를 가리키는 TC 가 여럿이면 TC 마다 Finding 이 남는다
    (MISMATCH 4-5). 이름을 바꾼 Skill 은 옛 이름의 Finding 과도 겹침을 본다(`SKILL_ALIASES`).
    열린 Finding 목록은 점검마다 한 번만 읽는다. 시험 실행은 저장하지 않는다.
    """

    OPEN = ("PENDING", "APPROVED", "NEED_EVIDENCE")

    def __init__(self, store: DailyQaStore, dry_run: bool = False, product: str = "", include_legacy: bool = False) -> None:
        self.store = store
        self.dry_run = dry_run
        self.product = product
        self.include_legacy = include_legacy
        self._keys: dict[str, set[tuple]] = {}

    def _open_keys(self, skill: str) -> set[tuple]:
        if skill not in self._keys:
            keys: set[tuple] = set()
            for name in (skill, *SKILL_ALIASES.get(skill, ())):
                for status in self.OPEN:
                    for item in self.store.list_findings(skill=name, review_status=status, limit=1_000_000,
                                                         product=self.product or None, include_legacy=self.include_legacy):
                        keys.add(_finding_key(item))
            self._keys[skill] = keys
        return self._keys[skill]

    def save(self, run_id: str, skill: str, task_id: str, finding: dict, dedupe: bool = True) -> int:
        """저장한 Finding 번호. 저장하지 않았으면 0."""
        if self.dry_run:
            return 0
        if dedupe:
            key = _finding_key(finding)
            keys = self._open_keys(skill)
            if key in keys:
                return 0
            keys.add(key)
        return self.store.add_finding(run_id, skill, task_id, finding, self.product)


def _failure_reason(entry: dict) -> str:
    for attempt in ("attempt2", "attempt1"):
        info = entry.get(attempt) or {}
        text = " ".join(str(info.get(name) or "") for name in ("error", "result_error")).strip()
        if text:
            return " ".join(text.split())[:120]
    return ""


@dataclass
class _TaskOutcome:
    task: packages.Task
    ok: bool
    finding_ids: dict[str, list[int]] = field(default_factory=dict)
    error: str = ""
    limit: claude_limits.LimitInfo | None = None


class _Run:
    def __init__(self, cfg, store, run_id, today, dry_run, force_weekly, polarion_factory, runner, inputs, rules_state,
                 spec_chunks_loader, trigger, since=None, until=None, issue_audit=False, on_demand="", finding_id=None, selection_id="", analysis_scope="all", sender=None,
                 deferred_since=None, deferred_until=None):
        self.selection_id = selection_id
        #: [밀린 변경 분석]이 고른 기간(한국 날짜)과, 이번 실행이 밀린 변경에서 꺼낸 이벤트 번호 (REQ-ALMCHG-005).
        self.deferred_since = deferred_since
        self.deferred_until = deferred_until
        self.deferred_chosen: list[int] = []
        self.mail_sender = sender
        #: 자동 변경 리포트 메일 결과 (REQ-ALMCHG-004). 보내지 않는 실행은 None.
        self.change_mail: dict | None = None
        #: 실행을 시작할 때 저장해 둔 가장 최근 사용률. 메일의 "실행 전 값"이다 (REQ-QAINTEL-048). 못 읽으면 값 없음.
        self.usage_before = _saved_usage_reading()
        self.srs_only = (cfg.change_report.srs_only and trigger in ("scheduled", "collect")
                         and not (on_demand or selection_id or issue_audit or since or until))
        self.collection_only = self.srs_only or (cfg.savings_enabled and trigger == 'prepare' and not on_demand) or trigger == 'collect'
        #: 수집만 하는 실행(REQ-ALMCHG-001)이 AI 분석을 하지 않는 까닭. 분석 실행이면 빈 값.
        self.collect_reason = ''
        self.deferred_events = 0
        if self.srs_only:
            self.collect_reason = 'srs_only'
        elif trigger == 'collect':
            self.collect_reason = 'policy_off' if automation_policy.get_policy(store, cfg.slug)['mode'] == 'off' else 'weekly_not_due'
        if analysis_scope not in ('all', 'spec', 'issues'):
            raise ValueError('알 수 없는 분석 범위입니다.')
        self.analysis_scope = analysis_scope
        self.verification_sheet = None
        self.selection_review = False
        self.plan_id = ''
        self.target_keys = {}
        self.target_reused = []
        self.scope_targets = {'spec': 0, 'issues': 0}
        self.selected_keys = None
        self.call_budget_exhausted = False
        self.guard_stop: dict | None = None      # 호출 직전 사용률 확인에서 멈춘 기록 (REQ-QAINTEL-043)
        self.evidence_files: list[str] = []      # 한도 증거 파일 이름 (REQ-QAINTEL-039·049)
        self.cfg: DailyQaSettings = cfg
        self.store: DailyQaStore = store
        self.run_id = run_id
        self.today = today
        self.dry_run = dry_run
        self.force_weekly = force_weekly
        self.polarion_factory = polarion_factory
        self.runner = runner
        self.inputs = inputs
        self.rules_state = rules_state
        self.spec_chunks_loader = spec_chunks_loader
        self.trigger = trigger
        self.profile = cfg.product_profile
        self.stages: dict[str, dict] = {}
        self.all_findings: list[dict] = []
        self.question_count = 0
        self.claude_calls = 0
        self.result_cache = {"hits": 0, "reused_findings": 0, "sources": []}
        #: Claude CLI 가 돌려준 사용량 합계. 비용 대시보드·하루 토큰 한도가 읽는다 (REQ-QAINTEL-026).
        self.token_usage: dict = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0,
                                  "cache_read_input_tokens": 0, "total_tokens": 0, "cost_usd": 0.0}
        self.out_dir = cfg.output_dir / run_id
        self.run_date = (today.astimezone(claude_limits.KST) if today.tzinfo else today).strftime("%Y-%m-%d")
        self.audit: dict = {"run_id": run_id, "product": cfg.slug, "dry_run": dry_run, "trigger": trigger, "tasks": []}
        self.audit["ai_settings"] = {"analysis_model": cfg.claude_model, "audit_model": cfg.intelligence.audit_model,
                                     "comment_model": cfg.intelligence.comment_model, "effort": cfg.claude_effort}
        self.ai_done = 0
        self.ai_total = 0
        self.snapshots = snapshots.for_settings(cfg)
        self.findings_box = _OpenFindings(store, dry_run=dry_run, product=cfg.slug, include_legacy=cfg.is_legacy_product)
        self.limit: claude_limits.LimitInfo | None = None
        self.workspace = None
        self.context_written = False
        self.baseline_created = False
        #: 이번 실행이 저장한 새 이벤트 (이미 있던 이벤트는 빼고 센다).
        self.new_events: list[ChangeEvent] = []
        #: 이번 실행이 찾은 이벤트 전부 (`change_events.json`).
        self.detected_events: list[ChangeEvent] = []
        #: 이번 실행이 저장한 이벤트 번호 (지난 날 기간 실행은 이것만 분석한다).
        self.stored_event_ids: list[int] = []
        #: 종류별 비교 기준 스냅샷 날짜 (같은 전이가 다른 날 또 일어나면 새 이벤트, REQ-QAINTEL-006).
        self.basis: dict[str, str] = {}
        self.targets_found = 0
        #: 이번 실행에 남은 AI 작업 수. 분석과 매뉴얼 점검이 나눠 쓴다 (NFR-DAILY-001).
        self.budget = cfg.max_tasks_per_run
        local_today = today.astimezone(claude_limits.KST).date() if today.tzinfo else today.date()
        #: 기간 분석 (REQ-QAINTEL-027). 종료일이 지난 날이면 새로 수집하지 않고 저장 스냅샷끼리 비교한다.
        self.since: date | None = since
        self.until: date | None = until if until and until < local_today else None
        self.period = since is not None or self.until is not None
        #: 현재 상태 기준 이슈 점검 (REQ-QAINTEL-030). 점검 작업은 따로 정한 모델로 부른다.
        self.issue_audit = issue_audit
        #: 분석 종류별로 따로 정한 모델의 실행기 (점검·새 댓글, REQ-DAILY-016 5번). 없으면 기본 실행기.
        self.kind_runners: dict = {}
        #: 수정 완료 이슈 분석에 합친 새 댓글 분석: 이슈 번호 → 댓글 이벤트 번호 (REQ-QAINTEL-010).
        self.merged_comments: dict[str, list[int]] = {}
        self.audit_summary: dict | None = None
        self._audit_left: list[dict] | None = None
        #: 사람이 버튼으로 요청한 실행. 이때만 TC·매뉴얼을 AI 에 보낸다 (REQ-QAINTEL-016·032·034).
        self.on_demand = on_demand
        self.finding_id = finding_id
        self.on_demand_events: list[dict] | None = None
        self.only_kind: str | None = None
        self.source_finding: dict | None = None
        self._partial_outcomes: list[_TaskOutcome] = []
        self._active_event_ids: list[int] = []
        if self.period:
            self.audit["period"] = {"since": since.isoformat() if since else "", "until": (until or local_today).isoformat()}

    # -- 흐름 --------------------------------------------------------------
    def _progress(self, phase: str, label: str) -> None:
        self._check_cancel()
        self.store.update_progress(self.run_id, {"phase": phase, "label": label,
                                   "done": self.ai_done, "total": self.ai_total, "updated_at": now_iso()}, self.stages)

    def _check_cancel(self) -> None:
        if (self.store.get_run(self.run_id) or {}).get("cancel_requested_at"):
            raise RunCancelled("사용자 중단")

    def execute(self) -> dict:
        if self.trigger == "deferred":
            return self._execute_deferred()
        if self.selection_id:
            return self._execute_selection()
        if self.on_demand:
            return self._execute_on_demand()
        if self.issue_audit:
            return self._execute_audit()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._preflight()
        client = self._client() if self.until is None else self._stored_only()
        srs = self._collect_srs(client)
        if self.srs_only:
            self._persist(srs, None)
            self._send_change_mail()
            self.stages["collect_issues"] = _stage("skipped", "SRS 변경 메일 전용 실행")
            self.stages["AI"] = _stage("skipped", "SRS 변경 메일 전용 실행")
            return self._finish()
        issues = self._collect_issues(client)
        tc_rows = self._tc_index()
        self._persist(srs, issues)
        self._send_change_mail()
        srs_items = srs.items if srs else self._saved_srs()
        issue_items = issues.items if issues else self._saved_issues()
        if not self.dry_run:
            self.store.storage.qa_save_reporters(self.cfg.slug, issue_items)
        self._deterministic(srs, srs_items, tc_rows)
        self._analyses(client, srs_items, issue_items, tc_rows)
        self.stages["F"] = _stage("not_due", "매뉴얼 점검은 자동으로 돌지 않습니다. 사람이 요청할 때만 돕니다(`--on-demand manual-check`).")
        self._draft_excel()
        return self._finish()

    def _execute_deferred(self) -> dict:
        """[밀린 변경 분석]. 새로 수집하지 않고 저장된 최신 스냅샷으로 고른 밀린 변경만 분석한다 (REQ-ALMCHG-005)."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._preflight()
        note = "밀린 변경 분석: 저장된 최신 스냅샷을 씁니다(Polarion 을 새로 읽지 않음)"
        self.stages["collect_srs"] = _stage("ok", note)
        self.stages["collect_issues"] = _stage("ok", note)
        tc_rows = self._tc_index()
        srs_items, issue_items = self._saved_srs(), self._saved_issues()
        self._analyses(None, srs_items, issue_items, tc_rows)
        self._draft_excel()
        return self._finish()

    def _deferred_bounds(self) -> tuple[str | None, str | None]:
        """고른 한국 날짜 기간을 저장 시각(UTC) 범위로 바꾼다. 비워 둔 쪽은 제한이 없다."""
        since = until = None
        if self.deferred_since is not None:
            since = datetime.combine(self.deferred_since, datetime.min.time(), tzinfo=claude_limits.KST).astimezone(timezone.utc).isoformat(timespec="seconds")
        if self.deferred_until is not None:
            until = datetime.combine(self.deferred_until + timedelta(days=1), datetime.min.time(), tzinfo=claude_limits.KST).astimezone(timezone.utc).isoformat(timespec="seconds")
        return since, until

    def _take_deferred(self) -> list[dict]:
        since, until = self._deferred_bounds()
        events = self.store.list_events(product=self.cfg.slug, statuses=("deferred",), since=since, until=until)
        if self.dry_run or not events:
            return events
        ids = [event["id"] for event in events]
        self.store.update_events(ids, "pending")   # 남은 분석(`remaining_analyses`)은 저장 때부터 있어 그대로다
        self.deferred_chosen = ids
        return self.store.list_events(ids=ids)

    def restore_deferred(self) -> None:
        """이번 실행이 꺼낸 밀린 변경 가운데 아직 끝나지 않은 것(대기·실패)을 밀린 변경으로 되돌린다."""
        if not self.deferred_chosen:
            return
        try:
            left = [event["id"] for event in self.store.list_events(ids=self.deferred_chosen)
                    if event["analysis_status"] in ("pending", "failed")]
            self.store.update_events(left, "deferred", error="")
        except Exception as exc:  # noqa: BLE001 - 되돌리기 실패가 실행 결과를 바꾸지 않는다
            logger.warning("deferred_restore_failed run=%s error_type=%s", self.run_id, type(exc).__name__)

    def _preflight(self) -> None:
        self._progress("preflight", "준비")
        cfg = self.cfg
        self.rules_state = self.rules_state or rules.check(cfg.product, cfg.root, self.profile.supported_rules_rev)
        marker = (self.profile.checklist or {}).get("template_name_contains") or ""
        self.inputs = self.inputs or default_inputs(cfg.product, cfg.root, marker)
        self.ai_block = ""
        if cfg.savings_enabled and not self.on_demand and (not self.rules_state.prompt_path or not self.rules_state.prompt_path.is_file()):
            self.rules_state.ok = False
            self.rules_state.reason = "사용자 지침 프롬프트 원문이 없습니다. 지식 동기화를 확인하세요."
        if cfg.savings_enabled and not self.on_demand:
            from app.modules.daily_qa.execution_plan import _hash
            self.audit['rule_files'] = {}
            for name, path in [('guide', self.rules_state.guide_path), ('instruction', self.rules_state.prompt_path)]:
                try:
                    if not path or not path.read_text(encoding='utf-8-sig').strip():
                        raise ValueError('empty')
                    self.audit['rule_files'][name] = _hash(path)
                except (OSError, UnicodeError, ValueError):
                    self.rules_state.ok = False
                    self.rules_state.reason = '사용자 지침 또는 QA 규칙 원문을 읽지 못했습니다.'
        collect = self.trigger == 'collect' or self.srs_only   # 수집만 하는 실행은 AI 전용 점검(규칙·한도·작업 폴더)을 보지 않는다 (REQ-ALMCHG-001)
        if not self.rules_state.ok and not collect:
            self.ai_block = "rules"
        self.claude_login = None
        if not self.collection_only and not self.dry_run and not cfg.claude_token and self.runner is None:
            # 토큰이 없으면 이 PC 의 Claude CLI 로그인을 쓴다(담당자 PC). 서버처럼 로그인이 없으면 AI 를 막는다.
            login = claude_login_status(cfg.claude_command)
            if login["logged_in"]:
                self.claude_login = login
                self.audit["claude_auth"] = {"mode": "login", "method": login["method"], "subscription": login["subscription"]}
            else:
                self.ai_block = self.ai_block or "token"
        if not self.dry_run and not collect:
            self.limit = active_limit(self.store, cfg, self.today)
            if self.limit is not None and self.limit.kind == claude_limits.KIND_AUTH and self.claude_login:
                # 로그인 방식은 토큰 지문이 늘 같아 인증 실패 기록이 풀리지 않는다. 로그인이 다시 확인되면 푼다.
                self.store.set_state(cfg.state_key(STATE_CLAUDE_LIMIT), "")
                self.limit = None
            if self.limit is not None:
                self.ai_block = self.ai_block or "limit"
        try:
            if not collect:
                self.workspace = prepare(cfg.product_workspace_dir, cfg.root, self.run_id, self.rules_state.guide_path,
                                         self.rules_state.prompt_path, cfg.product, self.profile.skills_dir, self.profile.product_skill)
        except WorkspaceError as exc:
            self.ai_block = self.ai_block or "workspace"
            self.stages["preflight"] = _stage("failed", str(exc))
        if "preflight" not in self.stages:
            notes = {"rules": self.rules_state.reason,
                     "token": "CLAUDE_CODE_OAUTH_TOKEN 이 없고 Claude CLI 도 로그인돼 있지 않아 AI 단계를 건너뜁니다.",
                     "limit": self.limit.describe() + (" 한도가 풀린 뒤 다시 요청하세요." if self.on_demand else
                                                       " AI 분석은 대기로 남깁니다.") if self.limit else ""}
            note = "수집만 실행 · Claude 점검 없음" if collect else notes.get(self.ai_block, "")
            if not self.ai_block and self.claude_login:
                note = f"Claude CLI 로그인({self.claude_login['method'] or '로그인'})으로 부릅니다."
            self.stages["preflight"] = _stage("ok" if not self.ai_block else "partial", note)
        if cfg.savings_enabled and not self.on_demand:
            self.audit["ai_settings"].update(analysis_model=cfg.review_model if self.selection_review else cfg.analysis_model, effort="medium")
        if self.runner is None:
            self.runner = FakeRunner() if self.dry_run else ClaudeRunner(cfg.claude_command, cfg.claude_token, cfg.task_timeout_seconds,
                                                                                  model=(cfg.review_model if self.selection_review else cfg.analysis_model) if cfg.savings_enabled and not self.on_demand else cfg.claude_model, effort="medium" if cfg.savings_enabled and not self.on_demand else cfg.claude_effort,
                                                                                  cancel_check=self._check_cancel)
            if not self.dry_run:
                # 이슈 정합성 점검·새 댓글 분석은 입력이 작아 따로 정한 모델로 부른다 (REQ-QAINTEL-030 순서 6, REQ-DAILY-016 5번).
                for kind, model in ((ISSUE_AUDIT, cfg.intelligence.audit_model), (COMMENT, cfg.intelligence.comment_model)):
                    self.kind_runners[kind] = ClaudeRunner(cfg.claude_command, cfg.claude_token, cfg.task_timeout_seconds,
                                                           model=cfg.review_model if self.selection_review else model, effort="medium" if cfg.savings_enabled else cfg.claude_effort, cancel_check=self._check_cancel)
                self.audit["audit_model"] = cfg.intelligence.audit_model
                self.audit["comment_model"] = cfg.intelligence.comment_model

    def _client(self):
        cfg = self.cfg
        if not (cfg.polarion.configured or self.polarion_factory):
            reason = "POLARION_HOST / POLARION_TOKEN 이 설정되지 않았습니다."
            self.stages["collect_srs"] = _stage("skipped", reason)
            self.stages["collect_issues"] = _stage("skipped", "Polarion 연결이 없어 건너뜁니다.")
            return None
        try:
            client = self.polarion_factory() if self.polarion_factory else ReadOnlyPolarionClient(cfg.polarion, cancel_check=self._check_cancel)
            from app.modules.daily_qa.cancellation import CheckedClient
            return CheckedClient(client, self._check_cancel)
        except PolarionError as exc:
            self.stages["collect_srs"] = _stage("failed", str(exc))
            self.stages["collect_issues"] = _stage("failed", str(exc))
            return None

    def _stored_only(self):
        note = f"기간 분석: {self.until.isoformat()} 저장 스냅샷을 씁니다(Polarion 을 새로 읽지 않음)"
        self.stages["collect_srs"] = _stage("ok", note)
        self.stages["collect_issues"] = _stage("ok", note)
        return None

    def _baseline(self, kind: str) -> Path | None:
        """비교 기준 스냅샷. 기간 분석이면 시작일(또는 그 전 가장 가까운) 스냅샷이다."""
        if self.since is not None:
            current_date = (self.until.isoformat() if self.until else self.run_date)
            found = self.snapshots.at_or_before(kind, self.since.isoformat())
            if found is None:
                # 시작일 전 스냅샷이 없으면 가장 오래된 스냅샷을 기준으로 삼는다(그보다 앞선 변경은 알 수 없다).
                return self.snapshots.oldest_before(kind, current_date)
            return found if found.stem < current_date else self.snapshots.previous(kind, current_date)
        return self.snapshots.previous(kind, self.run_date)

    def _stored_collection(self, kind: str):
        """종료일이 지난 날인 기간 분석: 그날 저장 스냅샷을 오늘 수집처럼 쓴다."""
        from app.modules.daily_qa.collector import IssueCollection, SrsCollection

        current = self.snapshots.at_or_before(kind, self.until.isoformat())
        if current is None:
            key = "collect_srs" if kind == snapshots.KIND_SRS else "collect_issues"
            self.stages[key] = _stage("failed", f"{self.until.isoformat()} 이전 저장 스냅샷이 없습니다.")
            return None
        items = self.snapshots.load(current) or []
        base_path = (self.snapshots.at_or_before(kind, self.since.isoformat()) or self.snapshots.oldest_before(kind, current.stem))             if self.since else self.snapshots.previous(kind, current.stem)
        if base_path is not None and base_path.stem >= current.stem:
            base_path = self.snapshots.previous(kind, current.stem)
        previous = self.snapshots.load(base_path)
        self.basis[kind] = base_path.stem if base_path is not None else ""
        self._record_coverage(kind, self.basis[kind], current.stem)
        if kind == snapshots.KIND_SRS:
            return SrsCollection(items=items, previous=previous, diff=diff_snapshots(previous, items))
        return IssueCollection(items=items, previous=previous, previous_collected_at=self.snapshots.meta(base_path).get("collected_at", ""))

    def _record_coverage(self, kind, start, end):
        if not self.cfg.savings_enabled or self.on_demand:
            return
        requested_start = self.since.isoformat() if self.since else start
        requested_end = self.until.isoformat() if self.until else self.run_date
        warnings = []
        if not start:
            warnings.append('비교 기준 자료가 없어 이전 변경을 확인할 수 없습니다.')
        elif requested_start and start > requested_start:
            warnings.append(f'{requested_start} ~ {start} 사이의 변경을 확인할 기준 자료가 없습니다.')
        if end < requested_end:
            warnings.append(f'{end} 이후 ~ {requested_end} 자료가 없어 해당 기간 변경을 확인하지 못했습니다.')
        self.audit.setdefault('coverage', {})[kind] = dict(start=start, end=end,
            requested_start=requested_start, requested_end=requested_end, warnings=warnings)
        key = 'collect_srs' if kind == snapshots.KIND_SRS else 'collect_issues'
        stage = self.stages.setdefault(key, _stage('ok', '저장 자료 비교'))
        if warnings:
            stage.update(status='partial', note=' '.join(warnings))

    def _collect_srs(self, client):
        self._progress("collect_srs", "SRS 수집")
        if self.until is not None:
            return self._stored_collection(snapshots.KIND_SRS)
        if client is None:
            return None
        previous_path = self._baseline(snapshots.KIND_SRS)
        self.basis[snapshots.KIND_SRS] = previous_path.stem if previous_path is not None else ""
        try:
            result = collect_srs(client, self.profile, self.snapshots.load(previous_path))
        except (PolarionError, CollectionError) as exc:
            self.stages["collect_srs"] = _stage("failed", str(exc))
            return None
        diff = result.diff
        (self.out_dir / "srs_diff.json").write_text(json.dumps(diff.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        note = "기준 스냅샷만 저장(비교 대상 없음)" if diff.baseline_only else ""
        if self.dry_run:
            note = "dry-run: 스냅샷을 저장하지 않았습니다"
        warnings = list(getattr(client, "collection_warnings", []))
        if warnings:
            note = " · ".join(filter(None, [note, *warnings]))
        self.stages["collect_srs"] = _stage("ok", note, total=len(result.items), added=len(diff.added),
                                            removed=len(diff.removed), modified=len(diff.modified))
        if warnings:
            self.stages["collect_srs"]["warnings"] = warnings
        self._record_coverage(snapshots.KIND_SRS, self.basis[snapshots.KIND_SRS], self.run_date)
        return result

    def _collect_issues(self, client):
        self._progress("collect_issues", "이슈 수집")
        if self.until is not None:
            return self._stored_collection(snapshots.KIND_ISSUES)
        if client is None:
            return None
        intel = self.cfg.intelligence
        previous_path = self._baseline(snapshots.KIND_ISSUES)
        self.basis[snapshots.KIND_ISSUES] = previous_path.stem if previous_path is not None else ""
        try:
            result = collect_issues(client, self.profile, self.snapshots.load(previous_path), self.snapshots.meta(previous_path),
                                    comment_fetch_limit=intel.comment_fetch_limit, drop_ratio=intel.issue_drop_ratio)
        except (PolarionError, CollectionError) as exc:
            self.stages["collect_issues"] = _stage("failed", str(exc))
            return None
        notes = []
        if result.baseline_only:
            notes.append("기준 스냅샷만 저장(비교 대상 없음)")
        if result.comments_failed:
            notes.append(f"댓글 읽기 실패 {len(result.comments_failed)}건(다음 실행에서 다시 읽음)")
        if result.comments_deferred:
            notes.append(f"댓글 읽기 상한으로 {result.comments_deferred}건 다음 실행으로 미룸")
        if self.dry_run:
            notes.append("dry-run: 스냅샷을 저장하지 않았습니다")
        warnings = list(getattr(client, "collection_warnings", []))
        notes.extend(warnings)
        self.stages["collect_issues"] = _stage("ok", " · ".join(notes), total=len(result.items),
                                               comments_fetched=result.comments_fetched, comments_failed=len(result.comments_failed))
        if warnings:
            self.stages["collect_issues"]["warnings"] = warnings
        self._record_coverage(snapshots.KIND_ISSUES, self.basis[snapshots.KIND_ISSUES], self.run_date)
        return result

    def _tc_index(self):
        self._progress("tc_index", "TC 색인")
        if self.cfg.savings_enabled and not self.on_demand:
            from app.modules.daily_qa import workflow_settings
            paths = workflow_settings.checklist_paths(self.inputs, self.profile)
            options, errors = workflow_settings.versions(paths)
            self.verification_sheet = workflow_settings.selected(self.store, self.cfg.slug, options)
            rows, row_errors = workflow_settings.selected_rows(paths, self.verification_sheet)
            errors += row_errors
            self.audit['verification_sheet'] = self.verification_sheet
            if errors and self.trigger == 'collect':
                # 수집만 하는 실행은 시트를 못 읽어도 부분 실패가 아니다. AI 차단·preflight 변경 없이 읽은 행만 쓴다 (REQ-ALMCHG-001).
                # 읽은 행은 SRS 삭제 결과(REQ-QAINTEL-028)에 필요하므로 계속 돌려준다.
                self.stages['tc_index'] = _stage('skipped', '; '.join(errors), rows=len(rows))
                return rows
            self.stages['tc_index'] = _stage('failed' if errors else 'ok', '; '.join(errors), rows=len(rows))
            if errors:
                self.ai_block = self.ai_block or 'tc_version'
                self.stages['preflight'] = _stage('partial', '; '.join(errors))
            return rows
        tc_rows, tc_errors = build_index(self.inputs.tc_paths)
        if not self.inputs.tc_paths:
            self.stages["tc_index"] = _stage("failed", "수집된 TC 파일이 없습니다. 지식 폴더 동기화를 확인하세요.")
        else:
            self.stages["tc_index"] = _stage("partial" if tc_errors else "ok", "; ".join(tc_errors),
                                             files=len(self.inputs.tc_paths), rows=len(tc_rows))
        return tc_rows

    def _saved(self, kind: str):
        """수집하지 못했을 때 대신 쓸 저장 스냅샷. 지난 날 기간 실행은 종료일 뒤 스냅샷을 쓰지 않는다."""
        if self.until is not None:
            return self.snapshots.at_or_before(kind, self.until.isoformat())
        return self.snapshots.latest(kind)

    def _saved_srs(self) -> list[dict]:
        latest = self._saved(snapshots.KIND_SRS)
        if latest and "collect_srs" in self.stages:
            note = self.stages["collect_srs"].get("note", "")
            self.stages["collect_srs"]["note"] = (note + f" · 저장된 {latest.stem} 스냅샷 사용").strip(" ·")
        return self.snapshots.load(latest) or []

    def _saved_issues(self) -> list[dict]:
        return self.snapshots.load(self._saved(snapshots.KIND_ISSUES)) or []

    # -- 스냅샷·이벤트 (REQ-QAINTEL-006) ------------------------------------------
    def _persist(self, srs, issues) -> None:
        self._progress("events", "이벤트")
        intel = self.cfg.intelligence
        events: dict[str, list[ChangeEvent]] = {}
        if srs is not None:
            events[snapshots.KIND_SRS] = detect_srs_events(srs.diff)
            self.baseline_created |= srs.baseline_only
        if issues is not None:
            events[snapshots.KIND_ISSUES] = detect_issue_events(
                issues.previous, issues.items, previous_collected_at=issues.previous_collected_at,
                comment_min_chars=intel.comment_min_chars, noise_patterns=self.profile.comment_noise_patterns)
            self.baseline_created |= issues.baseline_only
        for kind, kind_events in events.items():
            for event in kind_events:
                event.basis = self.basis.get(kind, "")
        collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        stored: dict[str, int] = {}
        for kind, result in ((snapshots.KIND_SRS, srs), (snapshots.KIND_ISSUES, issues)):
            if result is None:
                continue
            kind_events = events.get(kind, [])
            if self.dry_run:
                self.detected_events.extend(kind_events)
                self.new_events.extend(kind_events)
                continue
            stage_key = "collect_srs" if kind == snapshots.KIND_SRS else "collect_issues"
            try:
                if self.until is None:
                    self.snapshots.save(kind, self.run_date, result.items, collected_at)
            except OSError as exc:
                self.stages[stage_key] = _stage("failed", f"스냅샷을 저장하지 못했습니다: {type(exc).__name__}")
                continue
            rows = [event.as_dict() for event in kind_events]
            try:
                ids = self.store.add_events(self.cfg.slug, self.run_id, rows, skip_known_after=self.period)
            except Exception as exc:  # 이벤트를 못 남기면 스냅샷을 되돌려 다음 실행이 같은 변경을 다시 찾게 한다
                if self.until is None:
                    self.snapshots.discard(kind, self.run_date)
                self.stages[stage_key] = _stage("failed", f"변경 이벤트를 저장하지 못해 스냅샷을 되돌렸습니다: {type(exc).__name__}")
                continue
            # 스냅샷·이벤트 저장이 성공한 종류만 이번 실행이 찾은 이벤트로 남긴다(실패하면 다음 실행이 다시 찾는다).
            self.detected_events.extend(kind_events)
            stored[kind] = len(ids)
            self.stored_event_ids.extend(ids)
            self._defer_while_off(rows)
            # 이미 있던 이벤트(같은 기준으로 다시 돈 실행, 기간 실행이 이미 아는 끝 상태)는 새 이벤트로 세지 않는다.
            self.new_events.extend(event for event, row in zip(kind_events, rows) if row.get("id"))
        if not self.dry_run:
            self._import_legacy_pending()
        (self.out_dir / "change_events.json").write_text(
            json.dumps([event.as_dict() for event in self.detected_events], ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        required = sum(event.analysis_required for event in self.new_events)
        by_type: dict[str, int] = {}
        for event in self.new_events:
            by_type[event.event_type] = by_type.get(event.event_type, 0) + 1
        note = "" if required else ("AI 분석이 필요한 변경이 없습니다" if self.new_events else "")
        known = len(self.detected_events) - len(self.new_events) if not self.dry_run else 0
        if known:
            note = (note + f" · 이미 저장된 변경 {known}건은 다시 넣지 않았습니다").strip(" ·")
        self.stages["events"] = _stage("ok", note, total=len(self.new_events), analysis_required=required,
                                       stored=sum(stored.values()), detected=len(self.detected_events),
                                       **{f"type_{key}": value for key, value in by_type.items()})
        self.audit["events"] = by_type

    def _send_change_mail(self) -> None:
        """수집·저장 직후 변경 리포트 메일을 보낸다. AI 분석을 기다리지 않고, 실패해도 실행 결과를 바꾸지 않는다 (REQ-ALMCHG-004)."""
        if (self.trigger not in ("scheduled", "collect") or self.dry_run or self.since is not None or self.until is not None
                or not self.cfg.change_report.enabled):
            return
        from app.modules.daily_qa import change_mail

        from app.modules.daily_qa.scheduled_jobs import schedule_settings

        cfg, key = self.cfg, self.cfg.state_key("change_mail_date")
        since = self.basis.get(snapshots.KIND_ISSUES) or self.basis.get(snapshots.KIND_SRS) or ""
        self.change_mail = {"status": "skipped", "reason": "", "since": since, "until": self.run_date}
        compared = False     # 기록을 비교했는가. 비교한 메일만 오늘 기록을 메일 기준 기록으로 남긴다
        try:
            if not schedule_settings().get("enabled", True):
                self.change_mail["reason"] = "자동 실행이 꺼져 있어 보내지 않았습니다."
                return
            if self.store.get_state(key, "") == self.run_date:
                self.change_mail["reason"] = "오늘 이미 변경 리포트 메일을 보냈습니다."
                return
            url = change_mail.page_url(cfg, cfg.product, since or self.run_date, self.run_date)
            required = ("collect_srs",) if self.srs_only else ("collect_srs", "collect_issues")
            failed = any((self.stages.get(name) or {}).get("status") in ("failed", "skipped") for name in required)
            if failed:
                subject, text, body = change_mail.build_change_failure_email(cfg.product, self.stages, kind="collect_failed", url=url)
            elif not since:
                subject, text, body = change_mail.build_change_failure_email(cfg.product, self.stages, kind="baseline", url=url)
            else:
                subject, text, body, built = change_mail.compose_for_period(
                    cfg, self.store, self.snapshots, since, self.run_date, mail_base=change_mail.mail_base_paths(cfg))
                if not built.issues and not built.srs and not cfg.change_report.send_when_empty:
                    self.change_mail["reason"] = "변경이 없어 보내지 않았습니다."
                    self._keep_mail_base()
                    return
            compared = not failed
            collection_warnings = [f"{report.STAGE_LABELS[name]} 경고: {warning}" for name in required
                                   for warning in (self.stages.get(name) or {}).get("warnings", [])]
            if collection_warnings:
                text += "\n\n" + "\n".join(collection_warnings)
                block = "".join(f"<p>{escape_html(warning)}</p>" for warning in collection_warnings)
                head, closing_tag, tail = body.rpartition("</body>")
                body = head + block + closing_tag + tail if closing_tag else body + block
            result = (self.mail_sender or _default_sender)(subject, text, body, cfg.email_to)
            status = str(result.get("status", "")) if isinstance(result, dict) else ""
            if status == "disabled":   # --no-email 처럼 발송을 끈 실행: 실패가 아니고 그날의 진짜 메일을 막지도 않는다
                self.change_mail["reason"] = "메일 끔"
                return
            self.change_mail["status"] = status if status in ("sent", "failed", "not_configured") else "failed"
            if status == "sent" and isinstance(result, dict):
                # 메일함에서 찾을 수 있게 요약 메일의 메일 단계와 같은 형식으로 남긴다 (REQ-ALMCHG-004, REQ-MAIL-002)
                self.change_mail["message_id"] = str(result.get("message_id") or "")
                self.change_mail["note"] = _mail_note(result, cfg.email_to, datetime.now(timezone.utc))
            if status == "failed" and isinstance(result, dict):
                self.change_mail["reason"] = str(result.get("error", ""))
        except Exception as exc:  # noqa: BLE001 - 메일 실패가 수집·분석을 막지 않는다
            logger.warning("change_mail_failed run=%s error_type=%s", self.run_id, type(exc).__name__)
            self.change_mail.update(status="failed", reason=type(exc).__name__)
        try:
            self.store.set_state(key, self.run_date)
        except Exception as exc:  # noqa: BLE001
            logger.warning("change_mail_state_failed run=%s error_type=%s", self.run_id, type(exc).__name__)
        if compared:
            self._keep_mail_base()

    def _keep_mail_base(self) -> None:
        """다음 자동 메일이 이어서 비교할 기록을 남긴다. 같은 날 다시 수집해 그날 기록이 덮어써져도
        아침 메일 뒤의 변경이 다음 메일에 실린다 (REQ-ALMCHG-004). 실패해도 실행 결과를 바꾸지 않는다."""
        from app.modules.daily_qa import change_mail

        try:
            change_mail.keep_mail_base(self.cfg, self.snapshots, self.run_date)
        except OSError as exc:
            logger.warning("change_mail_base_failed run=%s error_type=%s", self.run_id, type(exc).__name__)

    def _defer_while_off(self, rows) -> None:
        """자동 분석이 꺼진 동안 자동 실행이 저장한 새 이벤트는 밀린 변경으로 둔다 (REQ-ALMCHG-005)."""
        if self.trigger not in ("scheduled", "collect") or automation_policy.get_policy(self.store, self.cfg.slug)["mode"] != "off":
            return
        deferred = [row["id"] for row in rows if row.get("id") and row.get("analysis_required")]
        if deferred:
            self.store.update_events(deferred, "deferred")
            self.deferred_events += len(deferred)

    def _import_legacy_pending(self) -> None:
        """개편 전에 미뤄 둔 사양 변경(`spec_change_pending`)을 대기 이벤트로 바꾼다 (REQ-QAINTEL-006 참고)."""
        if not self.cfg.is_legacy_product:
            return
        pending = _load_json_state(self.store, LEGACY_STATE_B_PENDING, [])
        if not pending:
            return
        events = []
        for change in pending:
            srs = change.get("srs") or {}
            if not srs.get("id"):
                continue
            kind = SRS_CREATED if change.get("change") == "added" else SRS_UPDATED
            events.append(ChangeEvent(ENTITY_SRS, srs["id"], kind, dict(change.get("before") or {}),
                                      dict(change.get("after") or {}), list(change.get("fields") or []), True,
                                      "개편 전에 미뤄 둔 사양 변경", [SPEC_COVERAGE]).as_dict())
        self.store.add_events(self.cfg.slug, self.run_id, events)
        self.store.set_state(LEGACY_STATE_B_PENDING, "[]")

    # -- AI 없는 계산 ------------------------------------------------------------
    def _deterministic(self, srs, srs_items, tc_rows) -> None:
        self._progress("trace", "사양–TC 연결 점검")
        if srs is not None and tc_rows:
            removed_ids = {event.entity_id: event for event in self.new_events if event.event_type == SRS_REMOVED}
            for finding in packages.removed_srs_findings(srs.diff, tc_rows):
                data = finding.as_dict()
                data.update({"verdict": "UPDATE_EXISTING", "analysis_type": SRS_REMOVED_ANALYSIS,
                             "summary": data["summary"], "related_ids": {"srs": [data["subject"]], "tcs": [data["tc_ref"]["tc_id"] or ""]}})
                if data["subject"] in removed_ids:
                    data["sections"] = {"change": {"summary": f"{data['subject']} 가 오늘 SRS 에 없습니다."}}
                if self.findings_box.save(self.run_id, SKILL_COVERAGE, "COV-removed", data):
                    self.all_findings.append({"skill": SKILL_COVERAGE, "verdict": data["verdict"]})
        weekly = self.force_weekly or _is_weekly(self.today, self.cfg.weekly_day)
        if not weekly:
            self.stages["E"] = _stage("not_due", f"매주 {self.cfg.weekly_day} 에만 돕니다.")
        elif not srs_items or not tc_rows:
            self.stages["E"] = _stage("skipped", "SRS 스냅샷 또는 TC 색인이 없습니다.")
        else:
            gaps = packages.trace_gaps(srs_items, tc_rows)
            saved = 0
            for finding in gaps.findings:
                if self.findings_box.save(self.run_id, SKILL_E, "E-weekly", finding.as_dict()):
                    saved += 1
                    self.all_findings.append({"skill": SKILL_E, "verdict": finding.verdict})
            note = f"구 번호로 확인 불가 {gaps.legacy_unmatched}종" + (" · dry-run: Finding 을 저장하지 않았습니다" if self.dry_run else "")
            self.stages["E"] = _stage("ok", note, srs_seen=gaps.srs_seen, srs_examined=gaps.srs_examined,
                                      tc_rows=gaps.tc_rows_seen, found=len(gaps.findings), new=saved)

    # -- AI 분석 -----------------------------------------------------------------
    def _target_events(self) -> list[dict]:
        if self.trigger == "deferred":
            return self._take_deferred()
        if self.on_demand_events is not None:
            return self.on_demand_events
        if self.dry_run:
            return [{"id": None, **event.as_dict()} for event in self.new_events]
        if self.issue_audit:
            # 이번에 만든 점검 대상과, 앞선 점검이 한도에 걸려 남긴 대상을 함께 이어 간다.
            events = self.store.list_events(ids=self.stored_event_ids) if self.stored_event_ids else []
            seen = {event["id"] for event in events}
            events += [event for event in self._remaining_audit(refresh=True) if event["id"] not in seen]
            return events
        if self.until is not None:
            # 지난 날 기간 실행은 재시도 대기열을 다루지 않는다. 지난 스냅샷으로 오늘의 대기 이벤트를
            # 판단하면 최신 이슈가 포기로 바뀐다. 대기열은 다음 매일 실행이 오늘 스냅샷으로 처리한다.
            return self.store.list_events(ids=self.stored_event_ids) if self.stored_event_ids else []
        return self._limit_backlog(self.store.list_events(product=self.cfg.slug, statuses=("pending", "failed")))

    def _limit_backlog(self, events: list[dict]) -> list[dict]:
        """지난 날 대기 이벤트는 오래된 것부터 `backlog_max_events` 건만 올린다 (REQ-QAINTEL-006 6번).

        오늘 만든 이벤트(실행 번호의 날짜가 오늘)는 상한에 들지 않는다. 같은 날 다시 도는 실행도 오늘 몫은 모두 돈다.
        """
        today = self.run_id[:8]   # 실행 번호 앞 8자리가 그 실행의 날짜다 (YYYYMMDD)
        selected, self.audit["backlog"] = select_backlog(events, today, self.cfg.intelligence.backlog_max_events)
        return selected

    def _analyses(self, client, srs_items, issue_items, tc_rows) -> None:
        self._progress("prepare_ai", "AI 분석 준비")
        if self.trigger == 'collect':
            reason = '자동 분석 꺼짐' if self.collect_reason == 'policy_off' else '주간 모드의 분석일 아님'
            self.stages["AI"] = _stage("skipped", f"수집만 실행 · AI 분석 없음 ({reason})")
            return
        if self.collection_only:
            self._prepare_plan(srs_items, issue_items, tc_rows)
            self.stages["AI"] = _stage("skipped", "수집 완료 · AI 미분석. 대상 목록에서 선택하세요.")
            return
        events = self._target_events()
        if self.cfg.savings_enabled and not self.on_demand and self.selected_keys is None:
            events = self._events_with_completed(events)
        self._active_event_ids = [event["id"] for event in events if event.get("id")]
        grouped = group_targets(events)
        if not self.on_demand:
            self.merged_comments = merge_comment_targets(grouped)
        for kind in grouped:
            if (self.analysis_scope == 'spec' and kind != SPEC_COVERAGE) or (self.analysis_scope == 'issues' and kind == SPEC_COVERAGE):
                grouped[kind] = {}
            if self.selected_keys is not None:
                grouped[kind] = {subject: values for subject, values in grouped[kind].items()
                                 if f'{kind}:{subject}' in self.selected_keys}
        self.targets_found = sum(len(targets) for targets in grouped.values())
        if not self.targets_found:
            for kind in ANALYSIS_ORDER:
                self.stages[kind] = _stage("skipped", "AI 분석이 필요한 변경이 없습니다.")
            return
        corpus = self._corpus(srs_items, issue_items, tc_rows)
        known = corpus.known()
        from app.modules.daily_qa import target_reuse
        if self.cfg.savings_enabled and self.workspace is not None:
            self.reuse_context = target_reuse.context(corpus, self.workspace, self.cfg, self.verification_sheet,
                                                     {kind: self._answers(self._skill(kind)) for kind in ANALYSIS_ORDER})
        self.audit["result_cache_corpus"] = result_cache.corpus_digest(corpus)
        if any(item.get("comments_error") or item.get("comments_deferred") for item in issue_items):
            self.audit["result_cache_unreadable"] = True
        comment_cache: dict[str, list[dict]] = {}
        issues_by_id = {item.get("id"): item for item in issue_items}

        def comments_loader(issue_id: str) -> list[dict]:
            """Polarion 에서 댓글 전체를 읽는다. 못 읽으면(지난 날 기간 실행, 읽기 실패) 스냅샷의 댓글을 쓴다."""
            if issue_id not in comment_cache:
                comments, ok = fetch_all_comments(client, issue_id) if client is not None else ([], False)
                if not ok:
                    if client is not None:
                        self.audit["result_cache_unreadable"] = True
                    saved = (issues_by_id.get(issue_id) or {}).get("comments") or []
                    comments = [comment for comment in saved if comment.get("text")][-20:]
                elif target_reuse.digest(comments) != target_reuse.digest(((issues_by_id.get(issue_id) or {}).get('comments') or [])[-20:]):
                    self.audit['result_cache_unreadable'] = True
                comment_cache[issue_id] = comments
            return comment_cache[issue_id]

        answers = {kind: self._answers(self._skill(kind)) for kind in ANALYSIS_ORDER}
        planned = []
        for kind in ANALYSIS_ORDER:
            targets = grouped[kind] if self.only_kind in (None, kind) else {}
            if not targets:
                self.stages[kind] = _stage("skipped", "대상 없음")
                continue
            items, item_events = [], {}
            self.scope_targets['spec' if kind == SPEC_COVERAGE else 'issues'] += len(targets)
            for entity_id, target_events in targets.items():
                event_ids = [event["id"] for event in target_events if event.get("id")]
                if self.cfg.savings_enabled and not self.on_demand and self.ai_block in ('', 'token', 'limit') and not corpus.unreadable_documents:
                    key = target_reuse.key(self.cfg.slug, kind, entity_id, target_events, self.reuse_context)
                    self.target_keys[(kind, entity_id)] = key
                    cached = None if self.selection_review or self.audit.get('result_cache_unreadable') else target_reuse.load(
                        self.store.storage, key, self.cfg.slug, kind, entity_id)
                    if cached:
                        self.target_reused.append({**cached, 'kind': kind, 'subject': entity_id})
                        if not self.dry_run:
                            self.store.storage.qa_link_results(self.run_id, cached['finding_ids'], kind, entity_id)
                            self.store.mark_analysis(event_ids, kind, 'done', self.run_id, finding_ids=cached['finding_ids'])
                            if kind == FIXED_ISSUE and self.merged_comments.get(entity_id):
                                self.store.mark_analysis(self.merged_comments[entity_id], COMMENT, 'done', self.run_id,
                                                         finding_ids=cached['finding_ids'])
                        continue
                item = build_item(AnalysisTarget(kind, entity_id, event_ids, target_events), corpus, known, self.cfg,
                                  comments_loader=comments_loader, with_tc=self._tc_mode,
                                  latest_analysis_loader=lambda subject: self.store.latest_issue_analysis(
                                      subject, self.cfg.slug, exclude_run_id=self.run_id))
                if item is None:
                    if not self.dry_run and self.until is None and not self.on_demand and self.trigger != "deferred":
                        # 밀린 변경은 지우지 않는다. 대상이 스냅샷에 없어도 밀린 변경으로 남는다 (REQ-ALMCHG-005).
                        self.store.update_events(event_ids, "abandoned", self.run_id, error="대상이 오늘 스냅샷에 없습니다")
                    continue
                if self.cfg.savings_enabled and not self.on_demand:
                    item['verification_sheet'] = self.verification_sheet
                    item['verification_mode'] = True
                items.append(item)
                item_events[entity_id] = event_ids
            if not items:
                reused = sum(item['kind'] == kind for item in self.target_reused)
                self.stages[kind] = _stage("ok" if reused else "skipped", "기존 결과 사용" if reused else "분석할 대상 없음", reused=reused)
                continue
            if self.ai_block or self.limit is not None:
                self._blocked_stage(kind, len(items))
                continue
            if kind == ISSUE_AUDIT:
                tasks = issue_audit.build_tasks(items, corpus, self.cfg.intelligence.audit_batch_size, answers[kind],
                                                corpus.unreadable_documents)
            else:
                tasks = build_tasks(kind, items, self.cfg.batch_size, answers[kind], corpus.unreadable_documents,
                                    skill=self._skill(kind))
            tasks = split_tasks(tasks, self.cfg.intelligence.max_input_chars)
            selected = tasks[:max(self.budget, 0)]
            self.budget -= len(selected)
            overflow = len(tasks) - len(selected)
            planned.append((kind, selected, item_events, overflow))
        self.ai_total = sum(len(selected) for _, selected, _, _ in planned)
        if self.cfg.savings_enabled and not self.on_demand:
            # Give both scopes a turn; older issue work must not starve behind daily new issues.
            planned.sort(key=lambda item: (item[0] != SPEC_COVERAGE,
                min((event_id for ids in item[2].values() for event_id in ids), default=0)))
        self._progress("ai", "AI 분석")
        for kind, selected, item_events, overflow in planned:
            if self.limit is not None:
                self._blocked_stage(kind, len(selected))
                continue
            if self._tc_mode:
                self._write_context(srs_items, tc_rows, self.inputs.manuals)
            else:
                self._write_context(srs_items, [], {})
            try:
                outcomes = self._run_tasks(selected, known, kind)
            except RunCancelled:
                self._record_events(kind, self._partial_outcomes, item_events)
                self.stages[kind] = self._stage_result(kind, selected, self._partial_outcomes, overflow)
                self.stages[kind].update(status="cancelled", note="사용자 중단. 남은 분석은 대기로 남깁니다.")
                raise
            self._record_events(kind, outcomes, item_events)
            self.stages[kind] = self._stage_result(kind, selected, outcomes, overflow)
        if corpus.unreadable_documents:
            # 사양서 없이 SRS 후보만으로 진행했다는 사실을 대상이 있던 분석 단계 비고에 남긴다 (REQ-QAINTEL-011 6번)
            names = ", ".join(corpus.unreadable_documents)
            for kind in ANALYSIS_ORDER:
                if grouped[kind]:
                    stage = self.stages[kind]
                    stage["note"] = (str(stage.get("note") or "") + f" · 읽지 못한 사양서: {names}").strip(" ·")

    def _skill(self, kind: str) -> str:
        """자동 실행은 가벼운 Skill, 버튼 요청은 TC 를 보는 Skill 이다."""
        if self.cfg.savings_enabled and not self.on_demand and kind == SPEC_COVERAGE:
            return ON_DEMAND_SKILLS[kind]
        return ON_DEMAND_SKILLS[kind] if self.on_demand and kind in ON_DEMAND_SKILLS else ANALYSIS_SKILLS[kind]

    @property
    def _tc_mode(self):
        return bool(self.on_demand or self.cfg.savings_enabled)

    def _events_with_completed(self, events):
        existing = {event.get('fingerprint') for event in events}
        # 이미 밀린 변경(deferred)이나 포기(abandoned)로 저장된 변경은 같은 날 다시 수집돼도 자동 분석에 다시 넣지 않는다.
        # 같은 지문이 다시 만들어져도 저장 쪽이 무시하므로 id 없는 사본이 분석되는 일을 막는다 (REQ-ALMCHG-005).
        held = {event.get('fingerprint') for event in self.store.list_events(product=self.cfg.slug, statuses=('deferred', 'abandoned'))}
        return [*events, *[event.as_dict() for event in self.detected_events
                          if event.analysis_required and event.fingerprint not in existing and event.fingerprint not in held]]

    def _prepare_plan(self, srs_items, issue_items, tc_rows):
        from app.modules.daily_qa import execution_plan, target_reuse
        from app.modules.daily_qa.workspace import SKILLS_SOURCE
        events = self._events_with_completed(self._target_events())
        grouped = group_targets(events)
        merge_comment_targets(grouped)
        titles = {row['id']: row.get('title', '') for row in [*srs_items, *issue_items]}
        targets = [{'key': f'{kind}:{subject}', 'kind': kind, 'subject': subject, 'title': titles.get(subject, '')}
                   for kind, items in grouped.items() for subject in items
                   if self.analysis_scope == 'all' or (kind == SPEC_COVERAGE) == (self.analysis_scope == 'spec')]
        corpus = self._corpus(srs_items, issue_items, tc_rows)
        context = target_reuse.context(corpus, self.workspace, self.cfg, self.verification_sheet,
                                      {kind: self._answers(self._skill(kind)) for kind in ANALYSIS_ORDER}) if self.workspace else ''
        for target in targets:
            key = target_reuse.key(self.cfg.slug, target['kind'], target['subject'], grouped[target['kind']][target['subject']], context)
            source = target_reuse.load(self.store.storage, key, self.cfg.slug, target['kind'], target['subject']) if context and self.ai_block in ('', 'token', 'limit') and not corpus.unreadable_documents else None
            target.update(state='reused' if source else 'pending', source=source)
        paths = [self.cfg.snapshot_dir, self.cfg.root / 'data/product_knowledge' / self.cfg.slug,
                 self.cfg.root / 'config/products', SKILLS_SOURCE,
                 self.rules_state.guide_path, self.rules_state.prompt_path, *self.inputs.tc_paths]
        plan = execution_plan.create(self.store.storage, self.cfg.slug, targets,
            {'events': events, 'srs': srs_items, 'issues': issue_items, 'context': context}, [path for path in paths if path],
            execution_plan.policy(self.cfg, self.verification_sheet), scope=self.analysis_scope,
            basis={**self.basis, **self.audit.get('period', {}), 'version': self.verification_sheet,
                   'coverage': self.audit.get('coverage', {})})
        self.plan_id = plan['id']
        self.targets_found = len(targets)

    def _execute_selection(self):
        from app.modules.daily_qa import execution_plan
        if not self.cfg.savings_enabled:
            raise ValueError('대상 선택 실행은 절약 모드에서만 사용할 수 있습니다.')
        self.out_dir.mkdir(parents=True, exist_ok=True)
        selection = self.store.storage.qa_claim_selection(self.selection_id, self.cfg.slug)
        if selection is None:
            raise ValueError('이미 사용했거나 유효하지 않은 선택입니다.')
        self.selection_review = selection.get('review', False)
        self._preflight()
        tc_rows = self._tc_index()
        try:
            plan = execution_plan.validate(self.store.storage.qa_get_plan(selection['plan_id'], self.cfg.slug),
                                           self.cfg.slug, execution_plan.policy(self.cfg, self.verification_sheet))
        except ValueError as exc:
            self.stages['selection'] = _stage('failed', str(exc))
            return self._finish()
        self.selected_keys = set(selection['keys'])
        self.plan_id = plan['id']
        self.on_demand_events = plan['data']['events']
        self.analysis_scope = plan['scope']
        self.basis = plan['basis']
        self.audit['coverage'] = plan['basis'].get('coverage', {})
        self.audit['period'] = {key: plan['basis'][key] for key in ('since', 'until') if key in plan['basis']}
        from app.modules.daily_qa import target_reuse
        corpus = self._corpus(plan['data']['srs'], plan['data']['issues'], tc_rows)
        current = target_reuse.context(corpus, self.workspace, self.cfg, self.verification_sheet,
                                      {kind: self._answers(self._skill(kind)) for kind in ANALYSIS_ORDER}) if self.workspace else ''
        if not current or current != plan['data'].get('context'):
            self.stages['selection'] = _stage('failed', '자료·지침 또는 질문 답변이 바뀌었습니다. 대상을 다시 준비하세요.')
            return self._finish()
        self.stages['collect_srs'] = self.stages['collect_issues'] = _stage('ok', '준비한 동일 자료 사용')
        for kind, coverage in self.audit['coverage'].items():
            self.stages['collect_srs' if kind == snapshots.KIND_SRS else 'collect_issues'] = _stage(
                'partial' if coverage['warnings'] else 'ok', ' '.join(coverage['warnings']) or '준비한 동일 자료 사용')
        self._analyses(None, plan['data']['srs'], plan['data']['issues'], tc_rows)
        self._draft_excel()
        return self._finish()

    def _answers(self, skill: str) -> list[dict]:
        """이 제품 질문의 답변. 이름을 바꾼 Skill 의 옛 답변도 넣는다 (REQ-DAILY-009 4번, REQ-QAINTEL-023)."""
        return self.store.answered_questions(skill, product=self.cfg.slug, include_legacy=self.cfg.is_legacy_product,
                                             aliases=SKILL_ALIASES.get(skill, ()))

    def _until_limit(self, tasks):
        for task in tasks:
            if self.limit is not None:
                return
            yield task

    def _blocked_stage(self, kind: str, count: int) -> None:
        if self.ai_block == "rules":
            self.stages[kind] = _stage("rules", self.rules_state.reason, targets=count)
        elif self.limit is not None:
            note = " 한도가 풀린 뒤 다시 요청하세요." if self.on_demand else " 분석 대상은 대기로 남깁니다."
            self.stages[kind] = _stage("limit", self.limit.describe() + note, targets=count)
        else:
            self.stages[kind] = _stage("skipped", self.stages["preflight"]["note"], targets=count)

    def _corpus(self, srs_items, issue_items, tc_rows) -> Corpus:
        chunks, labels, unreadable = [], {}, []
        if self.cfg.intelligence.use_knowledge_documents:
            try:
                loader = self.spec_chunks_loader or (lambda: default_spec_chunks(self.cfg.product, self.cfg))
                chunks, labels, unreadable = loader()
            except Exception as exc:  # 사양서 조각을 못 읽으면 SRS 후보만으로 진행한다 (REQ-QAINTEL-011 6번)
                unreadable = [f"사양서 문서 목록: {type(exc).__name__}"]
        if unreadable:
            self.audit["unreadable_documents"] = unreadable
        return Corpus(self.profile, issue_items, srs_items, tc_rows, chunks, labels, self.inputs.manuals, unreadable)

    def _write_context(self, srs_items, tc_rows, manuals: dict[str, str]) -> None:
        if self.workspace is not None and not self.context_written:
            self.audit["context"] = write_context(self.workspace, srs_items, [row.as_dict() for row in tc_rows], manuals)
            self.context_written = True

    def _run_tasks(self, selected, known, kind):
        outcomes = []
        self._partial_outcomes = outcomes
        for task in self._until_limit(selected):
            if self.call_budget_exhausted:
                break
            self._progress("ai", "AI 분석")
            try:
                outcome = self._run_task(task, known, kind)
            except execution_budget.BudgetExhausted:
                self.call_budget_exhausted = True
                break
            outcomes.append(outcome)
            if outcome.limit is None:
                self.ai_done += 1
            self._progress("ai", "AI 분석")
        return outcomes

    def _run_task(self, task: packages.Task, known, kind: str | None) -> _TaskOutcome:
        """작업 하나. 형식 오류면 한 번 더 돈다. 사용량 한도면 다시 돌지 않고 멈춘다."""
        workspace, out_dir = self.workspace, self.out_dir
        entry = {"task_id": task.task_id, "skill": task.skill}
        input_path, masking = write_task_input(workspace, task.task_id, task.payload)
        entry["input_chars"] = len(input_path.read_text(encoding="utf-8"))
        entry["input_oversize"] = entry["input_chars"] > self.cfg.intelligence.max_input_chars
        (out_dir / "sent").mkdir(exist_ok=True)
        shutil.copy2(input_path, out_dir / "sent" / input_path.name)
        entry["masking"] = masking
        result_path = workspace.out_dir / f"{task.task_id}.json"
        checked = None
        limit = None
        self._check_cancel()
        runner = self.kind_runners.get(kind) or self.runner
        if self.cfg.savings_enabled and not self.on_demand:
            from app.modules.daily_qa.rule_context import guide_context
            try:
                guide_context(task, workspace, strict=True)
            except ValueError as exc:
                entry.update(status='failed', rule_error=str(exc))
                self.audit['tasks'].append(entry)
                return _TaskOutcome(task, False, error=str(exc))
        kind_model = {ISSUE_AUDIT: self.cfg.intelligence.audit_model, COMMENT: self.cfg.intelligence.comment_model}.get(kind, "")
        default_model = (self.cfg.review_model if self.selection_review else kind_model or self.cfg.analysis_model) if self.cfg.savings_enabled and not self.on_demand else kind_model or self.cfg.claude_model
        model = getattr(runner, "model", None) or default_model
        effort = getattr(runner, "effort", None) or ('medium' if self.cfg.savings_enabled and not self.on_demand else self.cfg.claude_effort)
        cache_key = None
        cache_source = None
        if (self.cfg.result_cache_enabled and not self.selection_review and not self.dry_run and not self.audit.get("result_cache_unreadable")
                and kind and task.skill in ANALYSIS_SKILL_NAMES and model and effort):
            try:
                cache_key = result_cache.fingerprint(task, workspace, self.cfg.slug, kind, self.on_demand, model, effort,
                                                     {"axes": self.profile.regression_axes, "checklist": self.profile.checklist,
                                                      "corpus": self.audit.get("result_cache_corpus", "")})
                hit = result_cache.load(self.store.storage, cache_key, result_path, task, kind, known,
                                        tuple(self.profile.regression_axes), self._tc_mode, entry)
                if hit is not None:
                    checked, cache_source = hit
                    if self.cfg.savings_enabled and not self.on_demand:
                        from app.modules.daily_qa.completion import missing_reviews
                        if missing_reviews(checked, kind, tuple(self.profile.regression_axes)):
                            checked, cache_source = None, None
            except (OSError, ValueError, TypeError) as exc:
                cache_key = None
                entry["cache_error"] = f"input: {type(exc).__name__}"
        self._check_cancel()
        attempts = (1,) if self.cfg.savings_enabled else (1, 2)
        for attempt in (() if checked is not None else attempts):
            self._check_cancel()
            result_path.unlink(missing_ok=True)
            ticket = None
            if self.cfg.savings_enabled and not self.dry_run:
                reading_now = self._usage_now()
                allowed, reason = execution_budget.may_call(reading_now, self.cfg, datetime.now(timezone.utc))
                if not allowed:
                    self._stop_for_usage(reason, reading_now)
                    raise execution_budget.BudgetExhausted()
                ticket = execution_budget.reserve_call(self.store.storage, self.run_id, self.cfg.slug, datetime.now(claude_limits.KST))
            try:
                outcome = runner.run(task, workspace)
            except BaseException:
                if ticket:
                    execution_budget.finish_call(self.store.storage, ticket, {})
                raise
            if ticket:
                # 메일의 대상별 사용량(REQ-QAINTEL-048)이 읽도록 모델·분석 종류·대상 번호를 호출 기록에 함께 남긴다.
                execution_budget.finish_call(self.store.storage, ticket, {
                    **(outcome.meta or {}), "model": model, "kind": kind or "",
                    "targets": [item.get("target") for item in task.payload.get("items") or [] if item.get("target")]})
            self.claude_calls += 0 if self.dry_run or (outcome.meta or {}).get("cli_started") is False else 1
            self._add_usage(outcome.meta)
            entry[f"attempt{attempt}"] = {"ok": outcome.ok, "seconds": round(outcome.seconds, 1), "error": outcome.error[:300], "meta": outcome.meta}
            # Claude 가 읽고 검색한 기록(도구 호출)을 보낸 입력과 같은 실행 폴더에 모은다 (NFR-SEC-001).
            claude_log = workspace.run_dir / "logs" / f"{task.task_id}.claude.json"
            if claude_log.is_file():
                (out_dir / "claude_logs").mkdir(exist_ok=True)
                shutil.copy2(claude_log, out_dir / "claude_logs" / f"{task.task_id}.attempt{attempt}.claude.json")
            if getattr(outcome, "cancelled", False):
                entry["status"] = "cancelled"
                self.audit["tasks"].append(entry)
                if (outcome.meta or {}).get("cli_started") is not False and not (outcome.meta or {}).get("usage"):
                    self.token_usage["usage_unknown_calls"] = self.token_usage.get("usage_unknown_calls", 0) + 1
                raise RunCancelled("사용자 중단")
            self._check_cancel()
            if not outcome.ok and outcome.limit is not None and not self.dry_run:
                limit = outcome.limit
                entry["limit"] = limit.as_dict()
                break
            if not outcome.ok and self.dry_run:
                break
            try:
                checked = parse_result(result_path, task.skill, task.task_id)
                break
            except ResultFileError as exc:
                entry[f"attempt{attempt}"]["result_error"] = str(exc)
        if limit is not None:
            self._hit_limit(limit)
            entry["status"] = "limit"
            self.audit["tasks"].append(entry)
            return _TaskOutcome(task, False, error=limit.describe(), limit=limit)
        if checked is None:
            entry["status"] = "failed"
            self.audit["tasks"].append(entry)
            return _TaskOutcome(task, False, error=_failure_reason(entry))
        shutil.copy2(result_path, out_dir / result_path.name)
        saved: dict[str, list[int]] = {}
        rejected = list(checked.rejected)
        not_significant = 0
        targets = {item.get("target") for item in task.payload.get("items") or []}
        for finding in checked.accepted:
            data = finding.model_dump()
            if task.skill in ANALYSIS_SKILL_NAMES and kind:
                validated, reason = validate_finding(data, kind, known, targets, tuple(self.profile.regression_axes),
                                                     tc_mode=self._tc_mode)
                if validated is None:
                    if reason == "not_significant":
                        not_significant += 1
                    else:
                        rejected.append({"subject": data.get("subject"), "verdict": data.get("verdict"), "reason": reason})
                    continue
                data = validated
                data["analysis_type"] = ON_DEMAND_STORED_KIND.get(self.on_demand, kind)
                if self.source_finding is not None:
                    data["sections"]["source_finding"] = self.source_finding["id"]
                data["event_ids"] = next((item.get("event_ids") or [] for item in task.payload["items"]
                                          if item.get("target") == data["subject"]), [])
                if cache_source is not None:
                    data["sections"]["result_cache"] = cache_source
                if self.cfg.savings_enabled:
                    data['sections']['analysis_provenance'] = {'model': model, 'effort': effort,
                        'verification_sheet': self.verification_sheet, 'rule_files': self.audit.get('rule_files', {})}
            dedupe = task.skill in (SKILL_COVERAGE, SKILL_TC_DRAFT) or task.skill not in ANALYSIS_SKILL_NAMES
            finding_id = self.findings_box.save(self.run_id, task.skill, task.task_id, data, dedupe=dedupe)
            if finding_id:
                saved.setdefault(data["subject"], []).append(finding_id)
                self.all_findings.append({"skill": task.skill, "verdict": data["verdict"], "analysis_type": data.get("analysis_type", "")})
        for question in checked.result.open_questions:
            if not self.dry_run:
                self.store.add_question(self.run_id, task.skill, question.subject, question.question, question.why, self.cfg.slug)
            self.question_count += 1
        entry.update({"status": "ok", "accepted": sum(len(ids) for ids in saved.values()), "rejected": rejected,
                      "not_significant": not_significant, "gate_status": checked.result.gate_status})
        from app.modules.daily_qa.completion import missing_reviews
        missing = missing_reviews(checked, kind, tuple(self.profile.regression_axes)) if self.cfg.savings_enabled and not self.on_demand else []
        if cache_source is not None:
            entry["result_cache"] = cache_source
            self.result_cache["hits"] += 1
            self.result_cache["reused_findings"] += sum(len(ids) for ids in saved.values())
            if cache_source not in self.result_cache["sources"]:
                self.result_cache["sources"].append(cache_source)
        elif cache_key and outcome.ok and not rejected and not missing and saved and result_cache.eligible(
                checked, task, kind, known, tuple(self.profile.regression_axes), self._tc_mode):
            source = {"run_id": self.run_id, "task_id": task.task_id,
                      "finding_ids": [value for ids in saved.values() for value in ids]}
            result_cache.save(self.store.storage, cache_key, checked, source, entry)
        self.audit["tasks"].append(entry)
        outcome = _TaskOutcome(task, True, finding_ids=saved)
        if self.cfg.savings_enabled and not self.on_demand:
            complete = not missing and result_cache.eligible(checked, task, kind, known, tuple(self.profile.regression_axes), self._tc_mode)
            entry['missing_reviews'] = missing
            outcome.completed_targets = set(saved) if complete else set()
            outcome.ok = complete
            if not complete:
                outcome.error = '필수 검토·근거·출력 확인이 남아 있습니다. 결과는 보존하고 완료로 처리하지 않습니다.' + (' ' + ', '.join(missing[:5]) if missing else '')
            if complete and not self.audit.get('result_cache_unreadable'):
                from app.modules.daily_qa import target_reuse
                for subject, ids in saved.items():
                    fingerprint = self.target_keys.get((kind, subject))
                    if fingerprint:
                        target_reuse.save(self.store.storage, fingerprint, ids, model)
        outcome.cache_hit = cache_source is not None  # type: ignore[attr-defined]
        outcome.rejected = len(rejected)  # type: ignore[attr-defined]
        return outcome

    def _stored_results(self, category: str) -> list[dict]:
        """이번 실행에 연결된 결과 목록(메일의 확인할 이슈·사양). 화면 검색과 같은 저장소 조회를 쓴다."""
        results, page = [], 1
        while True:
            found = self.store.storage.qa_search_findings(self.cfg.slug, category=category, run_id=self.run_id, page=page)
            results.extend({key: row.get(key) for key in ('id', 'subject', 'subject_title', 'reporter_id', 'reporter_name',
                'issue_updated_at', 'verdict', 'analysis_type')} for row in found['items'])
            if not found['items'] or len(results) >= found['total']:
                return results
            page += 1

    def _add_usage(self, meta: dict | None) -> None:
        """작업 한 번의 Claude 사용량을 더한다. 실패한 시도도 이미 쓴 토큰은 센다."""
        usage = (meta or {}).get("usage") or {}
        if not isinstance(usage, dict):
            return
        total = 0
        for key in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            value = int(usage.get(key) or 0)
            self.token_usage[key] += value
            total += value
        self.token_usage["total_tokens"] += total
        self.token_usage["cost_usd"] = round(self.token_usage["cost_usd"] + float((meta or {}).get("total_cost_usd") or 0), 6)

    def _hit_limit(self, limit: claude_limits.LimitInfo) -> None:
        """한도를 기록하고, 초기화 시각을 알면 그 뒤 이어 하도록 적는다 (REQ-QAINTEL-025·049)."""
        self.limit = limit
        limit.run_id = self.run_id
        self.store.set_state(self.cfg.state_key(STATE_CLAUDE_LIMIT), claude_limits.dump(limit))
        logger.warning("qa_agent_claude_limit product=%s kind=%s reset=%s", self.cfg.slug, limit.kind, limit.reset_at or "-")
        if not self.dry_run:
            self.evidence_files = list(capture_limit_evidence(limit, self.cfg) or [])
        if limit.reset_at:
            self._schedule_catchup(datetime.fromisoformat(limit.reset_at))

    def _schedule_catchup(self, reset: datetime) -> None:
        """한도가 풀린 뒤 대기분을 이어 하도록 시각(초기화 + 지연 분)을 적는다. 모든 멈춤에 적고 기간 제한은 없다(REQ-QAINTEL-049).

        이어 하기 실행이 돌 대기분이 없으면 AI 호출은 0회다.
        """
        if self.trigger == "deferred":
            return   # [밀린 변경 분석]은 한도에 걸려도 자동으로 이어 하지 않는다 (REQ-ALMCHG-005 6번)
        if reset.tzinfo is None:
            reset = reset.replace(tzinfo=timezone.utc)
        after = reset + timedelta(minutes=self.cfg.intelligence.catchup_delay_minutes)
        self.store.set_state(self.cfg.state_key(STATE_CATCHUP_AFTER), after.isoformat(timespec="seconds"))

    def _usage_now(self) -> dict:
        """호출 직전의 최신 사용률. 이번 실행의 마지막 호출이 돌려준 값을 먼저 쓰고, 없으면 실행 전 저장값을 쓴다."""
        try:
            reading = claude_usage.reading_for_run(self.run_id, self.store.storage, before=self.usage_before)
        except Exception as exc:  # noqa: BLE001 - 사용률을 못 읽어도 호출은 막지 않는다
            logger.warning("daily_qa_usage_unreadable run=%s error_type=%s", self.run_id, type(exc).__name__)
            return {}
        now: dict = {}
        for window in claude_usage.WINDOWS:
            source = reading["after"] if reading["after"].get(window) is not None else reading["before"]
            now[window] = source.get(window)
            now[f"{window}_resets_kst"] = source.get(f"{window}_resets_kst") or ""
            # 이번 실행이 돌려받은 값(after)에는 측정 시각이 없다. 저장값(before)만 나이를 판단한다.
            now[f"{window}_measured_at"] = source.get("measured_at") or "" if source is reading["before"] else ""
        return now

    def _alert_stop(self) -> None:
        """한도나 사용률 기준으로 멈췄으면 관리자에게 한 통 알린다. 같은 한도 묶음에는 다시 보내지 않는다 (REQ-QAINTEL-049).

        메일 설정이 없거나 발송이 실패해도 점검은 그대로 끝난다.
        """
        if self.dry_run:
            return
        limit, guard = self.limit, self.guard_stop
        if limit is not None and limit.kind in (claude_limits.KIND_AUTH, claude_limits.KIND_CLI_MISSING):
            limit = None
        if limit is None and guard is None:
            return
        try:
            from app.core import notifier
            from app.core.config import get_settings

            recipients = notifier.admin_recipients(get_settings())
            if not recipients:
                logger.info("daily_qa_limit_alert_skipped run=%s reason=관리자_주소_없음", self.run_id)
                return
            day = self.today.astimezone(claude_limits.KST).strftime("%Y%m%d")
            if limit is not None:
                title, reset = limit.label, limit.reset_kst()
                episode = limit_evidence.episode_key(limit) + ("" if limit.reset_at else f":{day}")
                detail = limit.describe()
            else:
                title, reset = f"Claude {guard['reason']}", guard["reset_kst"]
                episode = f"USAGE:{guard['window']}:{reset or '-'}" + ("" if reset else f":{day}")
                detail = f"{guard['reason']}로 새 호출을 멈췄습니다. 남은 대상은 대기로 남고 한도가 풀리면 자동으로 이어서 분석합니다."
            reading = claude_usage.reading_for_run(self.run_id, self.store.storage, before=self.usage_before)
            pending = len(self.store.list_events(product=self.cfg.slug, statuses=("pending", "failed", "limit")))
            context = {"제품": self.cfg.product, "실행 번호": self.run_id, "남은 대기 건수": f"{pending}건",
                       "증거 파일": ", ".join(self.evidence_files) or "없음",
                       "이번 실행 호출": f"{reading['calls']}회", **_usage_lines(reading)}
            notifier.notify(notifier.KIND_CLAUDE_USAGE_LIMIT, detail, context=context, storage=self.store.storage,
                            recipients=recipients,
                            subject=notifier.mail_subject(self.cfg.product, f"{title} · 초기화 {reset or '시각 미확인'}"),
                            dedupe_key=episode)
        except Exception as exc:  # noqa: BLE001 - 알림 실패가 점검을 멈추면 안 된다
            logger.warning("daily_qa_limit_alert_failed run=%s error_type=%s", self.run_id, type(exc).__name__)

    def _stop_for_usage(self, reason: str, reading_now: dict) -> None:
        """사용률 기준에 닿아 새 호출을 멈춘다. 남은 대상은 대기로 남고, 초기화 뒤 이어 한다 (REQ-QAINTEL-043·049)."""
        if self.guard_stop is not None:
            return
        window = "seven_day" if reason.startswith("주간") else "five_hour"
        reset_kst = str(reading_now.get(f"{window}_resets_kst") or "")
        self.guard_stop = {"reason": reason, "window": window, "five_hour": reading_now.get("five_hour"),
                           "seven_day": reading_now.get("seven_day"), "reset_kst": reset_kst}
        logger.warning("qa_agent_usage_guard product=%s reason=%s reset=%s", self.cfg.slug, reason, reset_kst or "-")
        moment = report._kst_time(reset_kst)
        if moment is not None:
            self._schedule_catchup(moment.astimezone(timezone.utc))

    def _record_events(self, kind: str, outcomes: list[_TaskOutcome], item_events: dict[str, list[int]]) -> None:
        """분석 하나의 결과를 이벤트에 적는다. 한 이벤트의 분석이 여럿이면 분석마다 따로 끝난다 (REQ-QAINTEL-006).

        버튼 요청은 이미 끝난 분석을 한 번 더 보는 것이라 이벤트 상태를 바꾸지 않는다.
        """
        if self.dry_run or self.on_demand:
            return
        max_attempts = self.cfg.intelligence.event_max_attempts
        for outcome in outcomes:
            for item in outcome.task.payload.get("items") or []:
                target = item.get("target")
                ids = item_events.get(target) or []
                # 합친 새 댓글 분석은 수정 완료 이슈 분석 결과를 함께 받는다 (REQ-QAINTEL-006 4번).
                analyses = [(kind, ids)]
                if kind == FIXED_ISSUE and self.merged_comments.get(target):
                    analyses.append((COMMENT, self.merged_comments[target]))
                for analysis, event_ids in analyses:
                    if outcome.ok and kind == FIXED_ISSUE and target in self.merged_comments and not outcome.finding_ids.get(target):
                        self.store.mark_analysis(event_ids, analysis, "failed", self.run_id,
                                                 error="합친 분석에서 이 이슈의 유효한 결과가 저장되지 않았습니다.", max_attempts=max_attempts)
                    elif outcome.ok:
                        self.store.mark_analysis(event_ids, analysis, "done", self.run_id, finding_ids=outcome.finding_ids.get(target, []))
                    elif outcome.limit is not None or (self.cfg.savings_enabled and outcome.finding_ids):
                        # 한도는 이벤트 탓이 아니다. 실패 횟수를 올리지 않고 대기로 남긴다.
                        self.store.mark_analysis(event_ids, analysis, "limit", error=outcome.error)
                    else:
                        self.store.mark_analysis(event_ids, analysis, "failed", self.run_id, error=outcome.error, max_attempts=max_attempts)

    def _stage_result(self, kind: str, selected: list, outcomes: list[_TaskOutcome], overflow: int) -> dict:
        done = sum(outcome.ok for outcome in outcomes)
        failed = sum(not outcome.ok and outcome.limit is None for outcome in outcomes)
        limited = sum(outcome.limit is not None for outcome in outcomes)
        not_run = len(selected) - len(outcomes)
        accepted = sum(len(ids) for outcome in outcomes for ids in outcome.finding_ids.values())
        rejected = sum(getattr(outcome, "rejected", 0) for outcome in outcomes)
        if self.dry_run:
            status, note = "skipped", "dry-run: 입력 묶음만 만들고 AI 는 부르지 않았습니다"
        elif limited or not_run:
            status, note = "limit", (self.limit.describe() if self.limit else "") + " 남은 분석은 대기로 남깁니다."
        elif failed and not done:
            status, note = "failed", f"{failed}개 작업 모두 실패 (audit.json 참고)"
        elif failed:
            status, note = "partial", f"{failed}개 작업 실패"
        else:
            status, note = "ok", ""
        first = next((outcome.error for outcome in outcomes if not outcome.ok and outcome.limit is None and outcome.error), "")
        if failed and first and not self.dry_run:
            note += f" · 첫 실패 이유: {first}"
        if overflow:
            note = (note + f" · 상한 초과로 {overflow}개 묶음 다음 실행으로 미룸").strip(" ·")
            if self.cfg.savings_enabled and status == 'ok':
                status = 'partial'
        if rejected:
            note = (note + f" · 규칙 위반으로 버린 Finding {rejected}건").strip(" ·")
        return _stage(status, note.strip(), tasks=len(selected), done=done, failed=failed, accepted=accepted, rejected=rejected,
                      cache_hits=sum(bool(getattr(outcome, "cache_hit", False)) for outcome in outcomes))

    # -- 매뉴얼 누락 후보 점검 (REQ-DAILY-006, REQ-QAINTEL-034) --------------------------
    def _manual_check(self, srs_items) -> None:
        """사람이 [매뉴얼 점검]을 눌렀을 때만 돈다. 매뉴얼은 사람이 넣는 자료라 자동으로 돌리지 않는다."""
        cfg = self.cfg
        manuals = self.inputs.manuals
        if not srs_items:
            self.stages["F"] = _stage("skipped", "SRS 스냅샷이 없습니다.")
            return
        week_ago = self.snapshots.previous(snapshots.KIND_SRS, (self.today - timedelta(days=6)).strftime("%Y-%m-%d"))             or self.snapshots.oldest_before(snapshots.KIND_SRS, self.run_date)
        weekly_diff = diff_snapshots(self.snapshots.load(week_ago), srs_items)
        by_id = {item["id"]: item for item in srs_items}
        changed = [
            {"id": item["id"], "old_id": item.get("old_id", ""), "title": item.get("title", ""),
             "text": by_id.get(item["id"], {}).get("text", ""), "fields": item.get("fields", ["added"])}
            for item in (*weekly_diff.modified, *weekly_diff.added)
        ]
        tasks = packages.build_f_tasks(changed, sorted(manuals), cfg.batch_size, self._answers(SKILL_F))
        if not tasks:
            self.stages["F"] = _stage("skipped", "입력이 없습니다 (최근 7일 변경 SRS 또는 매뉴얼 없음).")
            return
        if self.ai_block or self.limit is not None:
            self._blocked_stage("F", len(tasks))
            return
        selected = tasks[: max(self.budget, 0)]
        self.budget -= len(selected)
        self._write_context(srs_items, [], manuals)
        self.ai_total = len(selected)
        outcomes = self._run_tasks(selected, None, None)
        self.stages["F"] = self._stage_result("F", selected, outcomes, max(len(tasks) - len(selected), 0))

    # -- 사람이 버튼으로 요청한 실행 (REQ-QAINTEL-016·032·034) ---------------------------
    def _execute_on_demand(self) -> dict:
        """저장 스냅샷으로 한 가지만 돈다. 이벤트 상태·스냅샷은 바꾸지 않고 메일도 보내지 않는다."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._preflight()
        note = "요청 실행: 저장된 최신 스냅샷을 씁니다(Polarion 을 새로 읽지 않음)"
        self.stages["collect_srs"] = _stage("ok", note)
        self.stages["collect_issues"] = _stage("ok", note)
        srs_items, issue_items = self._saved_srs(), self._saved_issues()
        if self.on_demand == ON_DEMAND_MANUAL:
            self._manual_check(srs_items)
            return self._finish()
        tc_rows = self._tc_index()
        source = self.store.get_finding(self.finding_id) if self.finding_id else None
        wanted = {ON_DEMAND_TC_CHECK: SPEC_COVERAGE, ON_DEMAND_TC_DRAFT: FIXED_ISSUE}.get(self.on_demand)
        refusal = ON_DEMAND_REFUSALS.get(self.on_demand, "알 수 없는 요청입니다.")
        if source is None or wanted is None or source.get("analysis_type") != wanted:
            self.stages["on_demand"] = _stage("failed", refusal)
            return self._finish()
        events = self.store.list_events(ids=source.get("event_ids") or []) if source.get("event_ids") else []
        if not events:
            self.stages["on_demand"] = _stage("failed", "이 분석을 만든 변경 기록이 없어 다시 돌릴 수 없습니다.")
            return self._finish()
        self.source_finding = source
        self.only_kind = wanted
        # 이미 끝난 분석이라도 다시 고르도록 남은 분석을 이 한 가지로 정한다.
        self.on_demand_events = [{**event, "analysis_required": True, "analyses": [wanted], "remaining_analyses": [wanted]}
                                 for event in events]
        self._analyses(None, srs_items, issue_items, tc_rows)
        self.stages["on_demand"] = _stage(self.stages.get(wanted, {}).get("status", "skipped"),
                                          f"{source['subject']} 의 {ON_DEMAND_LABELS[self.on_demand]}")
        self._draft_excel()
        return self._finish()

    # -- 초안 Excel (REQ-QAINTEL-018) ---------------------------------------------
    def _draft_excel(self) -> None:
        self._progress("results", "결과 저장")
        if self.dry_run:
            return
        findings = list(reversed(self.store.list_findings(run_id=self.run_id, limit=10_000)))
        checklist = self.profile.checklist or {}
        rows, coverage_rows, review_rows = [], [], []
        for item in findings:
            # TC 비교 결과는 [TC 점검] 요청(또는 개편 전 Coverage 분석)에만 있다 (REQ-QAINTEL-016·031).
            coverage = item.get("analysis_type") == TC_CHECK or item.get("skill") == SKILL_COVERAGE
            if item["draft_tcs"]:
                rows.extend(draft_rows_from_finding(item, checklist=checklist))
            if coverage:
                coverage_rows.extend(coverage_rows_from_finding(item))
            if item["draft_tcs"] or coverage:
                review_rows.append({
                    "대상": item["subject"], "대상 제목": item["subject_title"], "분석": item.get("analysis_type", ""),
                    "판정": item["verdict"], "요약": item["summary"],
                    "근거 위치": "\n".join(evidence.get("location", "") for evidence in item["evidence"]),
                    "신뢰도": item["confidence"], "Finding 번호": item["id"],
                })
        if rows or coverage_rows:
            self.audit["checklist_draft"] = write_draft(self.out_dir / "impact_checklist_draft.xlsx", rows, review_rows,
                                                        self.inputs.checklist_template, coverage_rows, checklist)

    # -- 마무리 -------------------------------------------------------------------
    def _cancelled_outcome(self) -> dict:
        row = self.store.get_run(self.run_id) or {}
        reason = row.get("cancel_reason") or "사용자가 실행 중단을 요청했습니다."
        cancellation = {"requested_at": row.get("cancel_requested_at", ""), "reason": reason,
                        "done": self.ai_done, "total": self.ai_total}
        self.stages["cancel"] = _stage("cancelled", reason, done=self.ai_done, total=self.ai_total)
        if not self.dry_run and not self.on_demand and self._active_event_ids:
            pending = [event["id"] for event in self.store.list_events(ids=self._active_event_ids)
                       if event["analysis_status"] in ("pending", "failed")]
            self.store.update_events(pending, "pending", error="사용자 중단으로 대기")
        self.restore_deferred()   # 위에서 pending 으로 쓴 밀린 변경을 다시 밀린 변경으로 (순서에 기대지 않는다)
        summary = report.summarize(self.all_findings, self.question_count)
        summary.update({"product": self.cfg.slug, "trigger": self.trigger, "events": self.audit.get("events", {}),
                        "ai_settings": self.audit["ai_settings"], "claude_calls": self.claude_calls,
                        "token_usage": self.token_usage, "cancelled": cancellation,
                        "result_cache_hits": self.result_cache["hits"], "result_cache": self.result_cache})
        summary["collection_only"] = self.collection_only
        summary["run_kind"] = {"collect": "collect", "deferred": "deferred"}.get(self.trigger, "analysis")
        summary["collect_reason"] = self.collect_reason
        summary["deferred_events"] = self.deferred_events
        if self.change_mail is not None:
            summary["change_mail"] = self.change_mail
        summary["call_budget_exhausted"] = self.call_budget_exhausted
        summary['plan_id'] = self.plan_id
        summary['prepared_targets'] = self.targets_found if self.collection_only else None
        summary['verification_sheet'] = self.verification_sheet
        if self.rules_state is not None:
            summary["rules"] = self.rules_state.as_dict()
        self.audit["cancelled"] = cancellation
        self.store.update_progress(self.run_id, {**(row.get("progress") or {}), "phase": "cancelled", "label": "사용자 중단",
                                   "done": self.ai_done, "total": self.ai_total, "updated_at": now_iso()}, self.stages)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / "audit.json").write_text(json.dumps(self.audit, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        return {"stages": self.stages, "status": "CANCELLED", "summary": summary, "rules_warning": ""}

    def _collected(self) -> bool:
        """이번 실행에 필요한 수집이 모두 성공했는가."""
        required = ("collect_srs",) if self.srs_only else ("collect_srs", "collect_issues")
        return all(self.stages.get(key, {}).get("status") == "ok" for key in required)

    def _remaining_audit(self, refresh: bool = False) -> list[dict]:
        """아직 끝나지 않은 점검 대상 (REQ-QAINTEL-030 순서 5)."""
        if self.dry_run:
            return []
        if refresh or self._audit_left is None:
            self._audit_left = self.store.list_events(product=self.cfg.slug, statuses=("pending", "failed"),
                                                      event_types=(ISSUE_AUDIT_TARGET,))
        return self._audit_left

    # -- 현재 상태 기준 이슈 점검 (REQ-QAINTEL-030) ------------------------------------
    def _execute_audit(self) -> dict:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._preflight()
        client = self._client() if self.until is None else self._stored_only()
        srs = self._collect_srs(client)
        issues = self._collect_issues(client)
        tc_rows = self._tc_index()
        collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if not self.dry_run and self.until is None:
            for kind, result in ((snapshots.KIND_SRS, srs), (snapshots.KIND_ISSUES, issues)):
                if result is not None:
                    self.snapshots.save(kind, self.run_date, result.items, collected_at)
        srs_items = srs.items if srs else self._saved_srs()
        issue_items = issues.items if issues else self._saved_issues()
        if not issue_items:
            self.stages["events"] = _stage("failed", "점검할 이슈 스냅샷이 없습니다.")
            return self._finish()
        base_path = self._baseline(snapshots.KIND_SRS)
        diff = srs.diff if srs is not None else diff_snapshots(self.snapshots.load(base_path), srs_items)
        self._progress("events", "이벤트")
        local_today = self.today.astimezone(claude_limits.KST).date() if self.today.tzinfo else self.today.date()
        start = self.since or local_today
        end = self.until or local_today
        plan = issue_audit.classify(issue_items, srs_items, diff, start, end)
        self.audit_summary = plan.summary(start, end)
        rows = [event.as_dict() for event in plan.events]
        if not self.dry_run:
            self.stored_event_ids = self.store.add_events(self.cfg.slug, self.run_id, rows)
        self.new_events = [event for event, row in zip(plan.events, rows) if row.get("id") or self.dry_run]
        self.detected_events = list(plan.events)
        (self.out_dir / "change_events.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        known = len(plan.events) - len(self.new_events)
        note = plan.note() + (f" 이미 점검한 상태 {known}건은 다시 넣지 않았습니다." if known else "")
        self.stages["events"] = _stage("ok", note, total=len(self.new_events), analysis_required=len(self.new_events),
                                       detected=len(plan.events), **{f"type_{ISSUE_AUDIT_TARGET}": len(self.new_events)})
        self.audit["events"] = {ISSUE_AUDIT_TARGET: len(self.new_events)}
        self._analyses(client, srs_items, issue_items, tc_rows)
        self._draft_excel()
        return self._finish()

    def _finish(self) -> dict:
        statuses = [stage["status"] for stage in self.stages.values()]
        counted = [status for status in statuses if status not in ("not_due", "skipped")]
        if (self.stages.get("on_demand") or {}).get("status") == "failed" or (counted and all(status == "failed" for status in counted)):
            status = "FAILED"
        elif any(status in ("failed", "partial", "rules", "limit") for status in statuses) or not self._collected():
            status = "PARTIAL"
        elif not self.new_events and not self.targets_found:
            status = "BASELINE" if self.baseline_created else "NO_CHANGE"
        else:
            status = "SUCCESS"
        summary = report.summarize(self.all_findings, self.question_count)
        summary["collection_only"] = self.collection_only
        summary["run_kind"] = {"collect": "collect", "deferred": "deferred"}.get(self.trigger, "analysis")
        summary["collect_reason"] = self.collect_reason
        summary["deferred_events"] = self.deferred_events
        if self.change_mail is not None:
            summary["change_mail"] = self.change_mail
        summary["call_budget_exhausted"] = self.call_budget_exhausted
        summary["rules"] = self.rules_state.as_dict()
        summary["product"] = self.cfg.slug
        summary['plan_id'] = self.plan_id
        summary['verification_sheet'] = self.verification_sheet
        summary['analysis_scope'] = self.analysis_scope
        summary['savings_enabled'] = self.cfg.savings_enabled
        summary['target_reused'] = self.target_reused
        summary['scope_targets'] = self.scope_targets
        summary['prepared_targets'] = self.targets_found if self.collection_only else None
        summary['basis'] = self.basis
        summary['period'] = self.audit.get('period', {})
        summary['coverage'] = self.audit.get('coverage', {})
        summary['usage_before'] = self.usage_before
        if self.cfg.savings_enabled and not self.dry_run:
            summary['issue_results'] = self._stored_results('issues')
            summary['spec_results'] = self._stored_results('spec')
        summary["events"] = self.audit.get("events", {})
        summary["ai_settings"] = self.audit["ai_settings"]
        summary["claude_calls"] = self.claude_calls
        summary["result_cache_hits"] = self.result_cache["hits"]
        summary["result_cache"] = self.result_cache
        summary["token_usage"] = self.token_usage
        summary["trigger"] = self.trigger
        if self.limit is not None:
            summary["claude_limit"] = self.limit.as_dict()
        if self.guard_stop is not None:
            summary["usage_guard"] = dict(self.guard_stop)
        self._alert_stop()
        if self.audit_summary is not None:
            summary["issue_audit"] = self.audit_summary
        remaining = self._remaining_audit(refresh=True)
        if self.issue_audit or remaining:
            summary["issue_audit_remaining"] = len(remaining)
        (self.out_dir / "audit.json").write_text(json.dumps(self.audit, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        return {"stages": self.stages, "status": status, "summary": summary,
                "rules_warning": "" if self.rules_state.ok else self.rules_state.reason}
