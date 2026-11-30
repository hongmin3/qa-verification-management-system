"""운영 알림 테스트.

실제 SMTP 로 보내지 않는다 — 발송 함수를 가로채 무엇을 보내려 했는지만 확인한다.
가장 중요한 성질 세 가지:

1. **알림 실패가 원래 작업을 실패시키지 않는다.**
2. **같은 문제로 반복해서 보내지 않는다** (크레딧 소진은 실행마다 같은 오류가 난다).
3. **본문에 비밀정보·개인정보가 남지 않는다.**
"""

from __future__ import annotations

import smtplib
import sqlite3
from pathlib import Path

import pytest

from app.core import notifier
from app.core.notifier import (
    KIND_MODEL_UNAVAILABLE,
    KIND_QUOTA_EXHAUSTED,
    EmailSettings,
    classify_error,
    notify,
    notify_for_error,
)
from app.core.storage import Storage


_REAL_SEND = notifier._send


@pytest.fixture
def storage(tmp_path: Path) -> Storage:
    return Storage(db_path=tmp_path / "notify.db")


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> list:
    """SMTP 설정을 갖춘 상태로 만들고 발송을 가로챈다."""
    sent: list = []
    monkeypatch.setattr(
        notifier,
        "load_email_settings",
        lambda: EmailSettings(
            host="smtp.example.com", port=587, use_tls=True, sender="bot@example.com",
            recipients=("qa@example.com",), username="bot@example.com", password="app-password",
            cooldown_minutes=180, enabled=True,
        ),
    )
    monkeypatch.setattr(notifier, "_send", lambda config, message: sent.append(message))
    return sent


# --- 오류 분류 ----------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "429 RESOURCE_EXHAUSTED. Your prepayment credits are depleted.",
        "429 Quota exceeded for quota metric",
        "Please go to AI Studio to manage your project and billing",
        "rate limit exceeded",
    ],
)
def test_quota_errors_are_detected(message: str) -> None:
    assert classify_error(message) == KIND_QUOTA_EXHAUSTED


def test_model_unavailable_is_detected() -> None:
    message = "404 NOT_FOUND. This model models/gemini-2.5-pro is no longer available to new users."
    assert classify_error(message) == KIND_MODEL_UNAVAILABLE


@pytest.mark.parametrize(
    "message",
    [
        "Gemini 응답이 완전한 JSON이 아닙니다",
        "GEMINI_API_KEY가 설정되지 않았습니다.",
        "",
    ],
)
def test_unrelated_errors_are_not_notified(message: str) -> None:
    """앱이 알려줄 필요가 없거나 사람이 조치할 대상이 아닌 오류는 메일을 보내지 않는다."""
    assert classify_error(message) is None


def test_notify_for_error_does_nothing_for_unrelated_errors(configured, storage) -> None:
    assert notify_for_error("파싱 실패", storage=storage) is None
    assert configured == []


# --- 발송 ---------------------------------------------------------------------


def test_quota_error_sends_one_mail(configured, storage) -> None:
    result = notify_for_error("429 RESOURCE_EXHAUSTED. credits are depleted", storage=storage)

    assert result is not None and result["status"] == "sent"
    assert len(configured) == 1
    assert "할당량" in configured[0]["Subject"]


def test_mail_explains_what_to_do(configured, storage) -> None:
    notify(KIND_QUOTA_EXHAUSTED, "429 RESOURCE_EXHAUSTED", storage=storage)
    body = configured[0].get_content()
    assert "ai.studio" in body
    assert "daily_token_limit" in body


def test_mail_includes_context(configured, storage) -> None:
    notify(KIND_QUOTA_EXHAUSTED, "429", context={"모델": "gemini-2.5-flash"}, storage=storage)
    assert "gemini-2.5-flash" in configured[0].get_content()


def test_error_detail_is_masked_in_the_body(configured, storage) -> None:
    """오류 메시지에 경로·계정이 섞여 나오는 경우가 있다."""
    notify(KIND_QUOTA_EXHAUSTED, r"429 at C:\Users\2024980\Documents\secret\key.txt for user@example.com", storage=storage)
    body = configured[0].get_content()
    assert "[LOCAL_PATH]" in body and "[EMAIL]" in body
    assert "2024980" not in body


# --- 쿨다운 -------------------------------------------------------------------


def test_second_identical_error_is_suppressed(configured, storage) -> None:
    """크레딧이 소진되면 실행마다 같은 오류가 난다 — 쿨다운이 없으면 메일이 폭주한다."""
    first = notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)
    second = notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)

    assert first["status"] == "sent"
    assert second["status"] == "skipped_cooldown"
    assert len(configured) == 1


def test_different_kinds_have_separate_cooldowns(configured, storage) -> None:
    notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)
    result = notify(KIND_MODEL_UNAVAILABLE, "404 no longer available", storage=storage)

    assert result["status"] == "sent"
    assert len(configured) == 2


def test_cooldown_expires(configured, storage, monkeypatch: pytest.MonkeyPatch) -> None:
    notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)
    monkeypatch.setattr(
        notifier,
        "load_email_settings",
        lambda: EmailSettings(
            host="smtp.example.com", port=587, use_tls=True, sender="bot@example.com",
            recipients=("qa@example.com",), username="", password="",
            cooldown_minutes=0, enabled=True,
        ),
    )
    assert notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)["status"] == "sent"
    assert len(configured) == 2


def test_send_failure_still_starts_the_cooldown(monkeypatch: pytest.MonkeyPatch, storage) -> None:
    """메일 서버가 죽어 있을 때 매 실행마다 SMTP 접속을 시도하지 않게 한다."""
    monkeypatch.setattr(
        notifier,
        "load_email_settings",
        lambda: EmailSettings(
            host="smtp.example.com", port=587, use_tls=True, sender="bot@example.com",
            recipients=("qa@example.com",), username="", password="",
            cooldown_minutes=180, enabled=True,
        ),
    )

    def boom(config, message):
        raise OSError("SMTP 접속 실패")

    monkeypatch.setattr(notifier, "_send", boom)

    first = notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)
    second = notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)

    assert first["status"] == "failed"
    assert second["status"] == "skipped_cooldown"


# --- 설정이 없을 때 -----------------------------------------------------------


def test_without_recipients_nothing_is_sent(monkeypatch: pytest.MonkeyPatch, storage) -> None:
    """개발 환경에서 메일이 나가지 않게 한다."""
    monkeypatch.setattr(
        notifier,
        "load_email_settings",
        lambda: EmailSettings(
            host="smtp.example.com", port=587, use_tls=True, sender="bot@example.com",
            recipients=(), username="", password="", cooldown_minutes=180, enabled=True,
        ),
    )
    assert notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)["status"] == "not_configured"


def test_disabled_by_config(monkeypatch: pytest.MonkeyPatch, storage) -> None:
    monkeypatch.setattr(
        notifier,
        "load_email_settings",
        lambda: EmailSettings(
            host="smtp.example.com", port=587, use_tls=True, sender="bot@example.com",
            recipients=("qa@example.com",), username="", password="", cooldown_minutes=180, enabled=False,
        ),
    )
    assert notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)["status"] == "not_configured"


def test_status_does_not_expose_values() -> None:
    """수신자 주소와 비밀번호가 노출되면 안 된다."""
    payload = notifier.status()
    assert set(payload) == {
        "enabled", "configured", "host_set", "sender_set", "recipient_count",
        "credentials_set", "cooldown_minutes", "warnings",
    }
    assert "@example" not in str(payload)
    assert "gmail.com" not in str(payload.get("recipient_count", ""))


def test_status_warns_when_credentials_are_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """발송이 실패할 때까지 기다리게 하지 않는다 — 빠진 것을 미리 알린다."""
    monkeypatch.setattr(
        notifier,
        "load_email_settings",
        lambda: EmailSettings(
            host="smtp.gmail.com", port=587, use_tls=True, sender="qa@example.com",
            recipients=("qa@example.com",), username="", password="", cooldown_minutes=180, enabled=True,
        ),
    )
    payload = notifier.status()
    assert payload["configured"] is True
    assert payload["credentials_set"] is False
    assert any("SMTP_USER" in warning for warning in payload["warnings"])


def test_status_has_no_warnings_when_fully_configured(configured) -> None:
    assert notifier.status()["warnings"] == []


def test_report_failure_records_smtp_response_without_credentials(monkeypatch):
    import smtplib
    config = EmailSettings(host="smtp.example.com", port=587, use_tls=True, sender="bot@example.com",
                           recipients=("qa@example.com",), username="bot@example.com", password="test-private-password",
                           cooldown_minutes=180, enabled=True)
    monkeypatch.setattr(notifier, "load_email_settings", lambda: config)
    def fail(*_):
        raise smtplib.SMTPSenderRefused(530, b"Authentication Required bot@example.com test-private-password", config.sender)
    monkeypatch.setattr(notifier, "_send", fail)
    result = notifier.send_report("test", "test")
    assert "530" in result["error"] and "Authentication Required" in result["error"]
    assert config.sender not in result["error"] and config.password not in result["error"]


# --- Gemini 호출 실패과의 연결 -------------------------------------------------


def test_gemini_failure_triggers_notification(configured, storage, monkeypatch: pytest.MonkeyPatch) -> None:
    """할당량 오류가 실제 호출 경로에서 알림으로 이어지는지."""
    from pydantic import BaseModel

    from app.core.gemini_client import GeminiClient

    class Response(BaseModel):
        ok: bool = True

    def boom(prompt: str) -> dict:
        raise RuntimeError("429 RESOURCE_EXHAUSTED. Your prepayment credits are depleted.")

    client = GeminiClient(storage=storage, responder=boom)
    with pytest.raises(RuntimeError):
        client.generate_structured("{}", prompt_name="manual_revision_quick", response_schema=Response)

    assert len(configured) == 1
    assert "할당량" in configured[0]["Subject"]


def test_notification_log_records_what_was_sent(configured, storage) -> None:
    notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)
    rows = storage.notification_log()
    assert [row["kind"] for row in rows] == [KIND_QUOTA_EXHAUSTED]
    assert rows[0]["sent_count"] == 1
    assert rows[0]["last_sent_at"]


# --- 제목·고유 번호·시험 발송 (REQ-MAIL-001·002·003) ------------------------------


def test_every_subject_starts_with_qa_agent(configured, storage) -> None:
    notify(KIND_QUOTA_EXHAUSTED, "429", storage=storage)
    notify(notifier.KIND_CLAUDE_USAGE_LIMIT, "Claude CLI session limit", storage=storage)
    assert [message["Subject"] for message in configured] == [
        "[QA Agent] Gemini API 할당량·크레딧 소진", "[QA Agent] Claude 사용량 한도 도달"]


def test_mail_subject_is_the_single_builder() -> None:
    assert notifier.mail_subject("VXvue", "10/15 점검") == "[QA Agent] VXvue 10/15 점검"
    assert notifier.mail_subject("", "알림") == "[QA Agent] 알림"
    assert notifier.mail_subject("  ", " 알림 ") == "[QA Agent] 알림"


def test_send_report_returns_message_id_and_masks(configured) -> None:
    result = notifier.send_report("s", "t", recipients=("qa.person@example.test", "ab@example.test"))
    assert result["status"] == "sent" and result["recipients"] == 2
    assert result["message_id"] == configured[0]["Message-ID"]
    assert result["message_id"].startswith("<") and result["message_id"].endswith("@example.com>")   # 발신 도메인
    assert result["recipient_masks"] == ["qa.***@example.test", "a***@example.test"]
    assert "qa.person" not in str(result)


def test_message_ids_are_unique(configured) -> None:
    first = notifier.send_report("s", "t")
    second = notifier.send_report("s", "t")
    assert first["message_id"] != second["message_id"]


def test_not_configured_report_has_no_message_id(monkeypatch) -> None:
    monkeypatch.setattr(notifier, "load_email_settings", lambda: EmailSettings(
        host="", port=587, use_tls=True, sender="", recipients=(), username="", password="", cooldown_minutes=180, enabled=True))
    assert notifier.send_report("s", "t") == {"status": "not_configured"}


def test_mask_address_keeps_three_letters() -> None:
    assert notifier.mask_address("hongmin@vieworks.com") == "hon***@vieworks.com"
    assert notifier.mask_address("ab@vieworks.com") == "a***@vieworks.com"
    assert notifier.mask_address("not-an-address") == "***"


def test_send_test_goes_only_to_given_recipients_and_keeps_cooldown(configured, storage) -> None:
    before = storage.notification_log()
    result = notifier.send_test(notifier.KIND_CLAUDE_USAGE_LIMIT, ("qa.person@example.test",))
    assert result["status"] == "sent" and result["recipient_masks"] == ["qa.***@example.test"]
    message = configured[0]
    assert message["To"] == "qa.person@example.test"
    assert message["Subject"] == "[QA Agent] [시험] Claude 사용량 한도 도달"
    assert "시험 발송입니다. 실제 오류가 아닙니다." in message.get_content()
    assert storage.notification_log() == before


def test_send_test_report_kind_and_unknown_kind(configured) -> None:
    assert notifier.send_test("report", ("qa.person@example.test",))["status"] == "sent"
    assert configured[0]["Subject"].startswith("[QA Agent] [시험] ")
    unknown = notifier.send_test("nope", ("qa.person@example.test",))
    assert unknown["status"] == "failed" and len(configured) == 1


def test_send_test_report_uses_the_real_summary_layout(configured) -> None:
    """Validates: REQ-MAIL-003 — 예약 점검 요약 시험 메일은 실제 요약 메일과 같은 구성이다."""
    result = notifier.send_test("report", ("qa.person@example.test",))
    assert result["status"] == "sent"
    message = configured[0]
    assert message["Subject"].startswith("[QA Agent] [시험] ")
    text = message.get_body(("plain",)).get_content()
    assert "시험 발송입니다. 실제 오류가 아닙니다." in text and "예시" in text
    for section in ("[확인할 이슈]", "[확인할 사양]", "[남은 일]", "[이번 예약 실행의 Claude 사용량]", "[점검 정보]"):
        assert section in text, section
    assert message.get_body(("html",)) is not None
    assert "qa.person" not in text


# --- 한 번만 보내는 알림의 끊긴 선점 (REQ-QAINTEL-049) ------------------------------


def _age_claim(storage: Storage, kind: str, minutes: int) -> None:
    from datetime import datetime, timedelta, timezone

    old = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    with storage.connect() as db:
        db.execute("UPDATE notifications SET last_claimed_at=? WHERE kind=?", (old, kind))


@pytest.mark.parametrize("use_tls", [True, False])
@pytest.mark.parametrize(
    "phase, expected, retry",
    [
        ("before_data", "failed", True),
        ("rejected", "failed", True),
        ("after_data", "ambiguous", False),
        ("interrupted", None, False),
        ("quit", "sent", False),
    ],
)
def test_dedupe_uses_smtp_delivery_phase(configured, storage, monkeypatch, use_tls, phase, expected, retry):
    # Validates: REQ-QAINTEL-049
    from dataclasses import replace

    settings = replace(notifier.load_email_settings(), use_tls=use_tls)
    monkeypatch.setattr(notifier, "load_email_settings", lambda: settings)
    monkeypatch.setattr(notifier, "_send", _REAL_SEND)
    sends = []
    attempts = []

    class SyntheticSMTP(smtplib.SMTP):
        def __init__(self, *args, **kwargs):
            attempts.append(self)
            self.awaiting_data_payload = False

        def __exit__(self, *exc):
            if phase == "quit" and len(attempts) == 1:
                raise smtplib.SMTPResponseException(421, b"quit failed")

        def starttls(self):
            pass

        def ehlo_or_helo_if_needed(self):
            pass

        def has_extn(self, name):
            return False

        def login(self, *args):
            pass

        def mail(self, *args):
            return 250, b"ok"

        def rcpt(self, *args):
            return 250, b"ok"

        def putcmd(self, command, args=""):
            assert command == "data"

        def getreply(self):
            if not self.awaiting_data_payload:
                if phase == "before_data" and len(attempts) == 1:
                    raise smtplib.SMTPServerDisconnected("disconnected before DATA response")
                self.awaiting_data_payload = True
                return 354, b"send payload"
            if len(attempts) == 1:
                if phase == "after_data":
                    raise smtplib.SMTPServerDisconnected("disconnected after DATA payload")
                if phase == "interrupted":
                    raise KeyboardInterrupt
                if phase == "rejected":
                    return 451, b"rejected"
            return 250, b"accepted"

        def send(self, payload):
            sends.append(payload)

        def _rset(self):
            pass

    monkeypatch.setattr(notifier.smtplib, "SMTP", SyntheticSMTP)
    monkeypatch.setattr(notifier.smtplib, "SMTP_SSL", SyntheticSMTP)
    episode = "SESSION:example"

    def attempt():
        return notify(KIND_QUOTA_EXHAUSTED, "synthetic", storage=storage, dedupe_key=episode)

    if expected is None:
        with pytest.raises(KeyboardInterrupt):
            attempt()
    else:
        assert attempt()["status"] == expected
    assert len(sends) == (0 if phase == "before_data" else 1)
    _age_claim(storage, f"{KIND_QUOTA_EXHAUSTED}:{episode}", 600)

    assert attempt()["status"] == ("sent" if retry else "skipped_cooldown")
    assert len(attempts) == (2 if retry else 1)
    [record] = storage.notification_log()
    assert record["sent_count"] == int(retry or expected == "sent")


def test_dedupe_claim_left_unsent_by_a_killed_process_is_reclaimed_after_30_minutes(storage: Storage) -> None:
    kind = "claude_usage_limit:WEEKLY:2026-10-17T16:00:00+00:00"
    assert storage.claim_notification(kind, "")          # 선점한 뒤 보내기 전에 프로세스가 죽었다
    assert not storage.claim_notification(kind, "")      # 아직 다른 발송이 진행 중일 수 있다
    _age_claim(storage, kind, 29)
    assert not storage.claim_notification(kind, "")
    _age_claim(storage, kind, 31)
    assert storage.claim_notification(kind, "")          # 30분이 지나 보낸 기록이 없으면 다시 잡는다


def test_sent_dedupe_notification_is_never_reclaimed(storage: Storage) -> None:
    kind = "claude_usage_limit:USAGE:7d:2026-10-17T16:00:00+00:00"
    assert storage.claim_notification(kind, "")
    storage.mark_notification_sent(kind)
    _age_claim(storage, kind, 600)
    assert not storage.claim_notification(kind, "")


def test_old_notification_records_keep_their_dedupe_on_schema_upgrade(tmp_path: Path) -> None:
    # Validates: REQ-QAINTEL-049
    db_path = tmp_path / "old.db"
    timestamp = "2026-10-17T16:00:00+00:00"
    with sqlite3.connect(db_path) as db:
        db.execute(
            "CREATE TABLE notifications (kind TEXT PRIMARY KEY, last_sent_at TEXT, "
            "last_claimed_at TEXT NOT NULL, sent_count INTEGER NOT NULL DEFAULT 0)"
        )
        db.execute("INSERT INTO notifications VALUES (?, ?, ?, 1)", ("limit:example", timestamp, timestamp))

    upgraded = Storage(db_path)
    assert not upgraded.claim_notification("limit:example", "")
    [record] = upgraded.notification_log()
    assert record["last_sent_at"] == timestamp
    assert record["sent_count"] == 1
    assert record["data_started"] == 0


def test_cooldown_claim_is_unchanged_by_the_stale_rule(storage: Storage) -> None:
    """쿨다운 알림은 실패해도 쿨다운이 걸린다는 기존 규칙을 지킨다."""
    from datetime import datetime, timedelta, timezone

    kind = "claude_usage_limit"
    assert storage.claim_notification(kind, "")
    _age_claim(storage, kind, 31)
    cooldown_before = (datetime.now(timezone.utc) - timedelta(minutes=60)).isoformat()
    assert not storage.claim_notification(kind, cooldown_before)
