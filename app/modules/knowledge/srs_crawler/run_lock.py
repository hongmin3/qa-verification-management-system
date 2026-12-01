"""프로세스 종료 시 OS가 해제하는 파일 잠금. 잠금 파일은 남아도 재실행할 수 있다."""
import errno
import math
import os
import time
from pathlib import Path


class LockHeldError(RuntimeError):
    pass


def contention_errors(os_name: str) -> frozenset:
    """다른 실행이 잠금을 잡고 있을 때 나는 오류. 이 오류만 기다리고 그 밖의 오류는 바로 알린다."""
    if os_name == 'nt':
        return frozenset({errno.EACCES, errno.EDEADLK})  # msvcrt.locking
    return frozenset({errno.EAGAIN, errno.EWOULDBLOCK})  # flock(LOCK_NB)


CONTENTION_ERRORS = contention_errors(os.name)
FINAL_ATTEMPT_SECONDS = 0.001


def validate_timeout(timeout) -> float:
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or timeout < 0):
        raise ValueError(f'잠금 대기 시간은 0 이상의 유한한 값이어야 합니다: {timeout!r}')
    return timeout


class RunLock:
    def __init__(self, path: Path, *, timeout: float = 0.0, message: str = 'SRS 수집이 이미 실행 중입니다.'):
        validate_timeout(timeout)
        self.path = path
        self.timeout = timeout
        self.message = message
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open('a+b')
        try:
            self.handle.seek(0, 2)
            if self.handle.tell() == 0:
                self.handle.write(b'0')
                self.handle.flush()
            self.handle.seek(0)
            deadline = time.monotonic() + self.timeout
            while True:
                try:
                    self._try_lock()
                    return self
                except OSError as exc:
                    if exc.errno not in CONTENTION_ERRORS:
                        raise
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise LockHeldError(self.message) from exc
                    if remaining >= FINAL_ATTEMPT_SECONDS:
                        # 기한을 넘겨 자지 않도록 남은 시간의 절반만 잔다.
                        time.sleep(min(0.1, remaining / 2))
                        # 기한이 지난 뒤에는 잠금이 풀렸어도 잡지 않는다.
                        if time.monotonic() >= deadline:
                            raise LockHeldError(self.message) from exc
                        continue
                    # 기한 직전이면 자지 않고 마지막으로 한 번 더 시도한다.
                    try:
                        self._try_lock()
                        return self
                    except OSError as last:
                        if last.errno not in CONTENTION_ERRORS:
                            raise
                        raise LockHeldError(self.message) from last
        except BaseException:
            # 중단·쓰기 오류 등 어떤 실패에도 잠금 파일 핸들을 남기지 않는다.
            self.handle.close()
            self.handle = None
            raise

    def _try_lock(self):
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def __exit__(self, *args):
        if self.handle:
            self.handle.close()
            self.handle = None
