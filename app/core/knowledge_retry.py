"""Persistent daily knowledge sync catch-up on the PC (REQ-SYNC-002)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import os

KST = timezone(timedelta(hours=9))
#: 매일 업로드 시각(KST). 늦게 출근하는 날도 놓치지 않게 10시로 둔다 (REQ-SYNC-002).
DAILY_HOUR = 10


def _requested(check_request):
    """서버에 남은 화면 수집 요청 시각 (REQ-KNOW-021). 묻지 못하면 요청이 없는 것으로 본다."""
    if check_request is None:
        return ""
    try:
        return str(check_request() or "")
    except Exception:
        return ""


def run_due(product, target_url, *, state_dir, now=None, push=None, check_request=None, daily=True,
            published_srs_record=None):
    """`daily=False` 이면 매일 업로드를 하지 않고 화면 수집 요청만 처리한다 (REQ-SYNC-002, REQ-KNOW-024).

    매일 업로드를 다른 예약이 맡는 제품(Bellalun 은 지침 내보내기와 함께 10:10 에 올린다)에 쓴다.
    """
    from app.core.knowledge_push import push_product
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256((product + "\n" + target_url.rstrip("/")).encode()).hexdigest()[:24]
    path, lock = state_dir / f"{key}.json", state_dir / f"{key}.lock"
    # A file lock survives process crashes; ownership is the OS lock, not existence.
    with lock.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"status": "BUSY", "detail": "동기화가 진행 중입니다."}
        try:
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                state = {}
            today = now.astimezone(KST).date()
            due_date = today if now.astimezone(KST).hour >= DAILY_HOUR else today - timedelta(days=1)
            # A screen request the PC has not handled yet runs now, whatever the daily schedule says.
            request = _requested(check_request)
            srs_hash = ""
            if published_srs_record is not None:
                try:
                    srs_hash = hashlib.sha256(published_srs_record.read_bytes()).hexdigest()
                except OSError:
                    pass  # A publish may be swapping the set. The next poll will read it.
            srs_changed = bool(srs_hash and srs_hash != state.get("published_srs_sha256"))
            next_retry = state.get("next_retry_at")
            waiting = bool(next_retry and now < datetime.fromisoformat(next_retry))
            if (request and request != state.get("handled_request")) or srs_changed:
                # 실패 뒤 같은 요청도 15분 재시도 간격을 지킨다. 매분 실패를 되풀이하지 않는다 (REQ-KNOW-021).
                if waiting:
                    return {"status": "NOT_DUE", "detail": "15분 재시도 대기", "next_retry_at": next_retry}
                if request == state.get("handled_request"):
                    request = ""
            else:
                request = ""
                if not daily:
                    return {"status": "NOT_DUE", "detail": "화면 수집 요청 없음"}
                # First installation before the daily hour waits for today's schedule.
                if not state and now.astimezone(KST).hour < DAILY_HOUR:
                    return {"status": "NOT_DUE", "detail": "오전 10시 실행 대기"}
                if state.get("completed_date", "") >= due_date.isoformat():
                    return {"status": "NOT_DUE", "detail": "해당 일정 동기화 완료"}
                if waiting:
                    return {"status": "NOT_DUE", "detail": "15분 재시도 대기", "next_retry_at": next_retry}
            try:
                result = (push or push_product)(product, target_url)
            except Exception as exc:
                result = {"status": "FAILED", "detail": f"동기화 실패: {type(exc).__name__}"}
            state.update(last_attempt_at=now.isoformat(), status=result["status"], detail=result.get("detail", ""))
            # 결과가 서버에 닿았을 때만 요청을 끝낸 것으로 적는다. 닿지 못한 실패는 같은 요청을 다시 처리한다 (REQ-KNOW-021).
            if request and result["status"] != "FAILED":
                state["handled_request"] = request
            if result["status"] == "SUCCESS":
                state.update(completed_date=due_date.isoformat(), last_success_at=now.isoformat(), next_retry_at=None)
                if srs_hash:
                    state["published_srs_sha256"] = srs_hash
            else:
                state["next_retry_at"] = (now + timedelta(minutes=15)).isoformat()
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            temporary.replace(path)
            return {**result, "next_retry_at": state["next_retry_at"], "last_success_at": state.get("last_success_at")}
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)
