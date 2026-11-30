"""프로세스 종료 시 OS가 해제하는 파일 잠금. 잠금 파일은 남아도 재실행할 수 있다."""
import errno
import os
import time
from pathlib import Path


class LockHeldError(RuntimeError):
    pass


# 다른 실행이 잠금을 잡고 있을 때 나는 오류만 기다린다. 그 밖의 오류는 바로 알린다.
if os.name == 'nt':
    CONTENTION_ERRORS = frozenset({errno.EACCES, errno.EDEADLK})
else:
    CONTENTION_ERRORS = frozenset({errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES})


class RunLock:
    def __init__(self, path: Path, *, timeout: float = 0.0, message: str = 'SRS 수집이 이미 실행 중입니다.'):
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
                    time.sleep(min(0.1, remaining))
                    # 기한이 지난 뒤에는 잠금이 풀렸어도 잡지 않는다.
                    if time.monotonic() >= deadline:
                        raise LockHeldError(self.message) from exc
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
