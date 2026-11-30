"""프로세스 종료 시 OS가 해제하는 파일 잠금. 잠금 파일은 남아도 재실행할 수 있다."""
import os
import time
from pathlib import Path


class LockHeldError(RuntimeError):
    pass


class RunLock:
    def __init__(self, path: Path, *, timeout: float = 0.0, message: str = 'SRS 수집이 이미 실행 중입니다.'):
        self.path = path
        self.timeout = timeout
        self.message = message
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open('a+b')
        self.handle.seek(0, 2)
        if self.handle.tell() == 0:
            self.handle.write(b'0')
            self.handle.flush()
        self.handle.seek(0)
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError as exc:
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(0.1, remaining))
                    continue
                self.handle.close()
                self.handle = None
                raise LockHeldError(self.message) from exc

    def __exit__(self, *args):
        if self.handle:
            self.handle.close()
            self.handle = None
