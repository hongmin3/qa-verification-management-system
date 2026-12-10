"""상속 권한으로 준비한 PDF를 배포하고 최종 파일을 검사한다."""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import stat
import sys
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from collections.abc import Callable

import fitz

from .run_lock import LockHeldError, RunLock, validate_timeout
from .util import publish_lock_dir, validate_replace_pattern

logger = logging.getLogger('srs_automation')
# 교체한 이전 사양서는 제품 지식 폴더 안에 둔다. 지식 폴더의 부모(제품 상위 폴더)에는 쓰지 않는다.
PREVIOUS_FOLDER = '_이전판'
WINDOWS_NAME_SURROGATE = 0x20000000
# 같은 지식 폴더의 배포·완료·복구는 한 번에 하나만 한다. 잠금 파일은 지식 폴더와 그 부모에 두지 않는다.
PUBLISH_LOCK_TIMEOUT_SECONDS = 300.0


class PublishLockTimeout(LockHeldError):
    pass


def _default_lock_dir() -> Path:
    # 모든 배포가 프로젝트 한 곳의 잠금을 쓴다. 호출 시점의 프로젝트 루트로 계산한다.
    from app.core.config import get_settings
    return publish_lock_dir(get_settings().root)


def _publish_lock_path(knowledge_folder: Path, lock_dir: Path) -> Path:
    # Windows는 대소문자만 다른 경로가 같은 폴더다. normcase는 ß와 ss처럼 다른 이름을 합치지 않는다.
    key = os.path.normcase(str(knowledge_folder))
    digest = hashlib.sha256(key.encode('utf-8', 'surrogatepass')).hexdigest()[:32]
    return _filesystem_path(Path(lock_dir) / f'publish-{digest}.lock')


def _external_path(path: Path) -> Path:
    # Windows 긴 경로 접두사(\\?\, \\?\UNC\)를 뗀 일반 경로.
    name = str(path)
    if os.name == 'nt' and name.startswith('\\\\?\\UNC\\'):
        return Path('\\\\' + name[8:])
    if os.name == 'nt' and name.startswith('\\\\?\\'):
        return Path(name[4:])
    return path


def _check_lock_dir(lock_dir: Path, knowledge_folder: Path) -> None:
    # 잠금 파일이 지식 폴더 안이나 그 부모에 생기면 지식 해시·목록에 섞인다.
    lock = Path(os.path.normcase(str(_external_path(_filesystem_path(lock_dir).resolve()))))
    folder = Path(os.path.normcase(str(_external_path(knowledge_folder))))
    if lock == folder or folder in lock.parents or lock == folder.parent:
        raise ValueError(f'배포 잠금 폴더는 지식 폴더 안이나 그 부모에 둘 수 없습니다: {lock_dir}')


@contextmanager
def _publish_lock(knowledge_folder: Path, timeout: float):
    lock_dir = _default_lock_dir()
    _check_lock_dir(lock_dir, knowledge_folder)
    lock = RunLock(_publish_lock_path(knowledge_folder, lock_dir), timeout=timeout)
    # 대기 시간은 RunLock이 먼저 검사한다. 안내 문구는 그 뒤에 만든다.
    lock.message = (f'같은 지식 폴더에 다른 배포가 진행 중이라 {timeout:g}초 기다린 뒤 배포를 중단했습니다: '
                    f'{knowledge_folder}')
    try:
        lock.__enter__()
    except LockHeldError as exc:
        raise PublishLockTimeout(str(exc)) from exc
    try:
        yield
    finally:
        lock.__exit__(None, None, None)


@dataclass
class PublishResult:
    published: list[str] = field(default_factory=list)
    retained: list[str] = field(default_factory=list)
    org_folder: str | None = None
    skipped: bool = False


def _open_pdf(path: Path, parent_fd: int | None = None):
    if parent_fd is None:
        return _filesystem_path(path).open('rb')
    return os.fdopen(os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd), 'rb')


def inspect_pdf(path: Path, *, parent_fd: int | None = None) -> dict:
    with _open_pdf(path, parent_fd) as stream:
        raw = stream.read()
    try:
        with fitz.open(stream=raw, filetype='pdf') as doc:
            pages = doc.page_count
            if pages < 1 or doc.needs_pass:
                raise ValueError('PDF must have readable pages without a password')
            for page in doc:
                page.get_text()
    except Exception as exc:
        raise ValueError(f'PDF 읽기 실패: {path.name}') from exc
    return {'name': path.name, 'size': len(raw), 'pages': pages,
            'sha256': hashlib.sha256(raw).hexdigest()}


def inspect_file(path: Path, *, parent_fd: int | None = None) -> dict:
    """PDF가 아닌 동반 파일(Markdown·내보내기 기록)의 크기와 해시."""
    with _open_pdf(path, parent_fd) as stream:
        raw = stream.read()
    return {'name': path.name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def _describe(path: Path, *, parent_fd: int | None = None) -> dict:
    return (inspect_pdf if path.suffix.lower() == '.pdf' else inspect_file)(path, parent_fd=parent_fd)


def _same_file_bytes(a: Path, b: Path, chunk_size: int = 1024 * 1024, *, parent_fd: int | None = None) -> bool:
    with _open_pdf(a, parent_fd) as left, _open_pdf(b) as right:
        if os.fstat(left.fileno()).st_size != os.fstat(right.fileno()).st_size:
            return False
        while True:
            chunk = left.read(chunk_size)
            if chunk != right.read(chunk_size):
                return False
            if not chunk:
                return True


def _is_redirect(info: os.stat_result) -> bool:
    # The Windows name-surrogate bit identifies links and junctions, not cloud placeholders.
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_reparse_tag', 0) & WINDOWS_NAME_SURROGATE)


def _lstat(path: Path, parent_fd: int | None = None) -> os.stat_result:
    if parent_fd is None:
        return _filesystem_path(path).lstat()
    return os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)


def _path_identity(path: Path, parent_fd: int | None = None) -> tuple[int, int]:
    st = _lstat(path, parent_fd)
    if not st.st_ino:
        raise OSError(f'배포 폴더의 파일 식별자를 읽을 수 없습니다: {path}')
    return (st.st_dev, st.st_ino)


def _staging_path(path: Path) -> Path:
    if os.name != 'nt':
        return path
    # The physical path plus the staging tree and PDF name can exceed MAX_PATH.
    if str(path).startswith('\\\\?\\'):
        return path
    name = os.path.abspath(path)
    if name.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + name[2:])
    return Path('\\\\?\\' + name)


def _windows_path_length(text: str) -> int:
    # Windows path limits count UTF-16 code units; a supplementary-plane character takes two.
    return len(text.encode('utf-16-le', 'surrogatepass')) // 2


def _filesystem_path(path: Path) -> Path:
    if os.name != 'nt' or str(path).startswith('\\\\?\\'):
        return path
    normalized = Path(os.path.abspath(path))
    return _staging_path(normalized) if _windows_path_length(str(normalized)) >= 248 else normalized


def _directory_matches(path: Path, expected: tuple[int, int], *, parent_fd: int | None = None) -> bool:
    try:
        info = _lstat(path, parent_fd)
    except FileNotFoundError:
        return False
    return (bool(info.st_ino) and stat.S_ISDIR(info.st_mode) and not _is_redirect(info)
            and (info.st_dev, info.st_ino) == expected)


def _windows_handle(path: Path, access: int, share: int, *, follow_reparse: bool = False):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    # OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT.
    flags = 0x02000000 if follow_reparse else 0x02200000
    handle = kernel.CreateFileW(str(_staging_path(path)), access, share, None, 3, flags, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return kernel, handle


def _windows_file_info(kernel, handle, kind, info):
    import ctypes
    from ctypes import wintypes

    get_info = kernel.GetFileInformationByHandleEx
    get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    get_info.restype = wintypes.BOOL
    if not get_info(handle, kind, ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    return info


def _open_windows_original(path: Path):
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class AttributeTag(ctypes.Structure):
        _fields_ = [('attributes', wintypes.DWORD), ('tag', wintypes.DWORD)]

    class FileId(ctypes.Structure):
        _fields_ = [('volume', ctypes.c_ulonglong), ('id', ctypes.c_ubyte * 16)]

    kernel, handle = _windows_handle(path, 0x80000000, 1)  # GENERIC_READ, FILE_SHARE_READ
    read_handle = handle
    try:
        info = _windows_file_info(kernel, handle, 9, AttributeTag())  # FileAttributeTagInfo
        if info.tag & WINDOWS_NAME_SURROGATE:
            raise ValueError(f'배포 폴더의 사양서 링크는 교체할 수 없습니다: {path}')
        if info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
            raise ValueError(f'일반 파일만 사양서로 교체할 수 있습니다: {path}')
        if info.tag:
            # Non-redirecting filters (e.g. compression) must see the actual read.
            _, read_handle = _windows_handle(path, 0x80000000, 1, follow_reparse=True)
            original = _windows_file_info(kernel, handle, 18, FileId())  # FileIdInfo
            readable = _windows_file_info(kernel, read_handle, 18, FileId())
            if bytes(original) != bytes(readable) or not any(original.id):
                raise OSError(f'원본 파일의 식별자가 바뀌었습니다: {path}')
        fd = msvcrt.open_osfhandle(read_handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(read_handle)
        raise
    finally:
        if read_handle != handle:
            kernel.CloseHandle(handle)
    return os.fdopen(fd, 'rb')


@contextmanager
def _guard_directory(path: Path, expected: tuple[int, int], *, parent_fd: int | None = None):
    if os.name == 'nt':
        # FILE_LIST_DIRECTORY, FILE_SHARE_READ | FILE_SHARE_WRITE. Deny rename/delete.
        kernel, handle = _windows_handle(path, 1, 3)
        try:
            if not _directory_matches(path, expected):
                raise OSError(f'배포 폴더가 바뀌었습니다: {path}')
            yield None
        finally:
            kernel.CloseHandle(handle)
    else:
        fd = os.open(path if parent_fd is None else path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                     dir_fd=parent_fd)
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != expected:
                raise OSError(f'배포 폴더가 바뀌었습니다: {path}')
            yield fd
        finally:
            os.close(fd)


def _publish_directory(source: Path, destination: Path, parent_fd: int | None) -> None:
    if parent_fd is None:
        # Windows rename fails if the destination exists.
        _filesystem_path(source).rename(_filesystem_path(destination))
        return

    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith('linux'):
        move, no_replace = getattr(libc, 'renameat2', None), 1  # RENAME_NOREPLACE
    elif sys.platform == 'darwin':
        move, no_replace = libc.renameatx_np, 4  # RENAME_EXCL
    else:
        move = None
    if move is None:
        raise OSError('덮어쓰기 없는 보관 폴더 이동을 지원하지 않는 환경입니다.')
    move.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    move.restype = ctypes.c_int
    # An absolute source path ignores its directory descriptor.
    if move(parent_fd, os.fsencode(source), parent_fd, os.fsencode(destination.name), no_replace) != 0:
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno), str(destination))


def _replace_file(source: Path, dest: Path, parent_fd: int | None) -> None:
    if parent_fd is None:
        _filesystem_path(source).replace(_filesystem_path(dest))
    else:
        os.replace(source, dest.name, dst_dir_fd=parent_fd)


def _unlink_file(path: Path, parent_fd: int | None) -> None:
    if parent_fd is None:
        _filesystem_path(path).unlink()
    else:
        os.unlink(path.name, dir_fd=parent_fd)


def _remove_created_root(root: Path, identity: tuple[int, int], stage: Path, parent_fd: int | None) -> bool:
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        # Request DELETE but deny other handles the right to rename/delete the directory.
        kernel, handle = _windows_handle(root, 0x10001, 3)  # DELETE | FILE_LIST_DIRECTORY
        try:
            if not _directory_matches(root, identity):
                raise OSError(f'이전판 폴더가 바뀌었습니다: {root}')
            dispose = kernel.SetFileInformationByHandle
            dispose.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
            dispose.restype = wintypes.BOOL
            delete = ctypes.c_ubyte(1)
            if not dispose(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):  # FileDispositionInfo
                error = ctypes.get_last_error()
                if error != 145:  # ERROR_DIR_NOT_EMPTY: another run has published a batch.
                    raise ctypes.WinError(error)
        finally:
            kernel.CloseHandle(handle)
        return True

    discarded = stage / 'discarded-root'
    with _guard_directory(root, identity, parent_fd=parent_fd) as fd:
        if os.listdir(fd):
            return True
        os.rename(root.name, discarded, src_dir_fd=parent_fd)
    if _directory_matches(discarded, identity):
        try:
            discarded.rmdir()
            return True
        except OSError:
            pass
    # The public name changed or another publisher added a file. Restore without replacing a new root.
    try:
        _publish_directory(discarded, root, parent_fd)
        return True
    except OSError:
        logger.warning('이전판 폴더를 복구 경로에 보존합니다: %s', discarded)
        return False


def _original_paths(folder: Path, expected: dict, pattern, parent_fd: int | None):
    patterns = (pattern,) if isinstance(pattern, str) else tuple(pattern)
    entries = os.listdir(_filesystem_path(folder) if parent_fd is None else parent_fd)
    if os.name == 'nt':
        archives = {p.name for pat in patterns for p in _filesystem_path(folder).glob(pat)}
    else:
        archives = {name for name in entries if any(fnmatchcase(name, pat) for pat in patterns)}
    overwritten = {}
    for name in expected:
        if name in entries:
            overwritten[name] = name
            continue
        try:
            identity = _path_identity(folder / name, parent_fd)
        except FileNotFoundError:
            continue
        # A case-insensitive lookup can reach a file whose actual name differs.
        overwritten[name] = next((entry for entry in entries if entry.casefold() == name.casefold()
                                  and _path_identity(folder / entry, parent_fd) == identity), name)
    return [folder / name for name in sorted(archives | set(overwritten.values()))], overwritten


def _copy_writable(source: Path, destination: Path) -> None:
    shutil.copy2(_filesystem_path(source), _filesystem_path(destination))
    if os.name == 'nt':
        destination.chmod(stat.S_IREAD | stat.S_IWRITE)


def _copy_original(source: Path, backup: Path, parent_fd: int | None) -> None:
    stream = _open_windows_original(source) if os.name == 'nt' else _open_pdf(source, parent_fd)
    with stream as original:
        info = os.fstat(original.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f'일반 파일만 사양서로 교체할 수 있습니다: {source}')
        with backup.open('xb') as out:
            shutil.copyfileobj(original, out)
    backup.chmod(stat.S_IREAD | stat.S_IWRITE if os.name == 'nt' else stat.S_IMODE(info.st_mode))
    os.utime(backup, ns=(info.st_atime_ns, info.st_mtime_ns))


def _validate_archive_root(knowledge_folder: Path, knowledge_fd: int | None = None) -> Path:
    archive_root = knowledge_folder / PREVIOUS_FOLDER
    try:
        info = _lstat(archive_root, knowledge_fd)
    except FileNotFoundError:
        return archive_root
    if _is_redirect(info):
        raise ValueError(f'이전판 보관 폴더 위치가 유효하지 않습니다(링크): {archive_root}')
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f'이전판 보관 경로가 폴더가 아닙니다: {archive_root}')
    if knowledge_fd is None and _staging_path(_filesystem_path(archive_root).resolve()) != _staging_path(archive_root):
        raise ValueError(f'이전판 보관 폴더 위치가 유효하지 않습니다(지식 폴더 밖): {archive_root}')
    return archive_root


def archive_and_publish(*, knowledge_folder: Path | None, generated_pdfs: list[Path],
                        file_date: str,
                        replace_pattern: str = '(사양서)*.pdf',
                        companions: list[Path] | tuple = (),
                        companion_patterns: tuple = (),
                        finalize: Callable[[PublishResult], None] | None = None,
                        lock_timeout: float = PUBLISH_LOCK_TIMEOUT_SECONDS) -> PublishResult:
    if knowledge_folder is None or not generated_pdfs:
        raise ValueError('배포 폴더와 PDF가 필요합니다.')
    validate_replace_pattern(replace_pattern)
    for pattern in companion_patterns:
        validate_replace_pattern(pattern)
    if validate_timeout(lock_timeout) > PUBLISH_LOCK_TIMEOUT_SECONDS:
        raise ValueError(f'잠금 대기 시간은 {PUBLISH_LOCK_TIMEOUT_SECONDS:g}초를 넘을 수 없습니다: {lock_timeout!r}')
    if len(file_date) != 6 or not file_date.isascii() or not file_date.isdecimal():
        raise ValueError('안전한 배포 날짜가 필요합니다.')
    if any(p.suffix.lower() != '.pdf' for p in generated_pdfs):
        raise ValueError('generated_pdfs에는 PDF만 넣을 수 있습니다. 다른 파일은 companions로 넘기세요.')
    generated_pdfs = [*generated_pdfs, *companions]
    names = [p.name.casefold() for p in generated_pdfs]
    if len(names) != len(set(names)):
        raise ValueError('PDF 이름이 중복되었습니다.')
    expected = {p.name: _describe(p) for p in generated_pdfs}
    # 잠금 위치 검사와 잠금을 마친 뒤에만 없던 지식 폴더를 만든다.
    requested = _external_path(_filesystem_path(knowledge_folder).resolve())
    with _publish_lock(requested, lock_timeout):
        # 잠근 실물 경로만 쓴다. 기다리는 동안 그 경로가 다른 폴더를 가리키게 됐으면 배포하지 않는다.
        # 폴더를 만들기 전에도 확인해 바뀐 위치에 빈 폴더를 남기지 않는다.
        current = _external_path(_filesystem_path(requested).resolve())
        if os.path.normcase(str(current)) != os.path.normcase(str(requested)):
            raise OSError(f'잠금을 기다리는 동안 배포 폴더 위치가 바뀌었습니다: {requested} -> {current}')
        _filesystem_path(requested).mkdir(parents=True, exist_ok=True)
        knowledge_folder = _external_path(_filesystem_path(requested).resolve(strict=True))
        if os.path.normcase(str(knowledge_folder)) != os.path.normcase(str(requested)):
            raise OSError(f'잠금을 기다리는 동안 배포 폴더 위치가 바뀌었습니다: {requested} -> {knowledge_folder}')
        knowledge_id = _path_identity(knowledge_folder)
        with _guard_directory(knowledge_folder, knowledge_id) as knowledge_fd:
            return _publish(knowledge_folder, knowledge_id, knowledge_fd, generated_pdfs, expected,
                            file_date, (replace_pattern, *companion_patterns), finalize)


def _publish(knowledge_folder, knowledge_id, knowledge_fd, generated_pdfs, expected,
             file_date, replace_pattern, finalize):
    _validate_archive_root(knowledge_folder, knowledge_fd)
    # tempfile.mkdtemp(mode=0700)의 Windows ACL을 최종 파일로 옮기지 않는다.
    stage = _staging_path(knowledge_folder.parent / ('.srs-publish-' + uuid.uuid4().hex))
    stage.mkdir()
    incoming, backup = stage / 'incoming', stage / 'originals'
    incoming.mkdir()
    backup.mkdir()
    changed: list[tuple[Path, str | None]] = []
    preserve = False
    archive: Path | None = None
    archive_id: tuple[int, int] | None = None
    created_root_id: tuple[int, int] | None = None
    archive_root = knowledge_folder / PREVIOUS_FOLDER
    archive_root_id: tuple[int, int] | None = None
    try:
        originals, overwritten = _original_paths(knowledge_folder, expected, replace_pattern, knowledge_fd)
        if any(_is_redirect(_lstat(p, knowledge_fd)) for p in originals):
            raise ValueError('배포 폴더의 사양서 링크는 교체할 수 없습니다.')
        for p in generated_pdfs:
            _copy_writable(p, incoming / p.name)
            if _describe(incoming / p.name) != expected[p.name]:
                raise RuntimeError('준비한 파일이 원본과 다릅니다.')
        for p in originals:
            _copy_original(p, backup / p.name, knowledge_fd)
        if not _directory_matches(knowledge_folder, knowledge_id):
            raise OSError(f'배포 폴더가 바뀌었습니다: {knowledge_folder}')
        for p in generated_pdfs:
            dest = knowledge_folder / p.name
            _replace_file(incoming / p.name, dest, knowledge_fd)
            changed.append((dest, overwritten.get(p.name)))
            if _describe(dest, parent_fd=knowledge_fd) != expected[p.name]:
                raise RuntimeError(f'최종 파일이 원본과 다릅니다: {p.name}')
        if originals:
            # 보관 위치는 지정할 수 없다. 지식 폴더 밖(예: 부모의 ORG)에 쓰는 경로를 남기지 않는다.
            staged_archive = stage / 'archive'
            staged_archive.mkdir()
            for p in originals:
                _copy_writable(backup / p.name, staged_archive / p.name)
                if not _same_file_bytes(staged_archive / p.name, backup / p.name):
                    raise RuntimeError(f'이전판 보관본이 원본과 다릅니다: {p.name}')
            try:
                archive_root_id = _path_identity(_validate_archive_root(knowledge_folder, knowledge_fd), knowledge_fd)
            except FileNotFoundError:
                empty_root = stage / 'archive-root'
                empty_root.mkdir()
                empty_root_id = _path_identity(empty_root)
                try:
                    _publish_directory(empty_root, archive_root, knowledge_fd)
                except FileExistsError:
                    archive_root_id = _path_identity(_validate_archive_root(knowledge_folder, knowledge_fd), knowledge_fd)
                else:
                    created_root_id = archive_root_id = empty_root_id
            candidate = archive_root / (file_date + '-' + uuid.uuid4().hex[:12])
            archive_id = _path_identity(staged_archive)
            with _guard_directory(archive_root, archive_root_id, parent_fd=knowledge_fd) as archive_fd:
                _publish_directory(staged_archive, candidate, archive_fd)
                archive = candidate
                if (not _directory_matches(archive_root, archive_root_id)
                        or not _directory_matches(archive, archive_id, parent_fd=archive_fd)):
                    raise RuntimeError(f'공개한 이전판 보관 폴더가 바뀌었습니다: {archive}')
        replaced_names = set(overwritten.values())
        for p in originals:
            if p.name not in replaced_names:
                _unlink_file(p, knowledge_fd)
                changed.append((p, p.name))
        if not _directory_matches(knowledge_folder, knowledge_id):
            raise OSError(f'배포 폴더가 바뀌었습니다: {knowledge_folder}')
        result = PublishResult(published=list(expected), retained=[p.name for p in originals],
                               org_folder=str(archive) if archive else None)
        if finalize:
            finalize(result)
        return result
    except BaseException:
        restore_error: BaseException | None = None
        try:
            if knowledge_fd is None and not _directory_matches(knowledge_folder, knowledge_id):
                raise RuntimeError(f'배포 폴더가 바뀌었습니다: {knowledge_folder}')
            for dest, old_name in reversed(changed):
                if old_name is not None:
                    saved = backup / old_name
                    original = knowledge_folder / old_name
                    restore = stage / 'restore.pdf'
                    _copy_writable(saved, restore)
                    _replace_file(restore, original, knowledge_fd)
                    if not _same_file_bytes(original, saved, parent_fd=knowledge_fd):
                        raise RuntimeError('복구한 파일이 이전 파일과 다릅니다.')
                else:
                    try:
                        _unlink_file(dest, knowledge_fd)
                    except FileNotFoundError:
                        pass
        except BaseException as exc:
            preserve = True
            restore_error = RuntimeError(f'배포 복구 실패. 복구 사본을 보존했습니다: {stage}')
            restore_error.__cause__ = exc
        # 배포를 되돌렸거나 복구에 실패해도 이번 실행이 만든 보관본은 지운다. 기존 이전판은 건드리지 않는다.
        # 정리에 실패해도 경고만 남기고 원래 실패 원인을 그대로 알린다.
        cleanup_target = archive
        try:
            if archive is not None:
                discarded = stage / 'discarded-archive'
                with _guard_directory(archive_root, archive_root_id, parent_fd=knowledge_fd) as archive_fd:
                    if not _directory_matches(archive, archive_id, parent_fd=archive_fd):
                        logger.warning('되돌린 배포의 이전판 보관 폴더 소유권을 확인할 수 없어 남깁니다: %s', archive)
                    else:
                        if archive_fd is None:
                            _filesystem_path(archive).rename(discarded)
                        else:
                            os.rename(archive.name, discarded, src_dir_fd=archive_fd)
                        cleanup_target = discarded
                if cleanup_target == discarded:
                    # The public name was mutable. Only remove the captured directory if it is ours.
                    if not _directory_matches(discarded, archive_id):
                        # 옮겨 온 폴더는 다른 실행의 것이다. 원래 공개 이름이 비어 있을 때만 덮어쓰지 않고 되돌린다.
                        try:
                            with _guard_directory(archive_root, archive_root_id, parent_fd=knowledge_fd) as archive_fd:
                                _publish_directory(discarded, archive, archive_fd)
                            logger.warning('이전판 보관 폴더가 교체되어 옮긴 폴더를 원래 이름으로 되돌렸습니다: %s', archive)
                        except OSError:
                            preserve = True
                            logger.warning('이전판 보관 폴더가 교체되어 이동한 파일을 보존합니다: %s', discarded)
                    else:
                        shutil.rmtree(discarded)
        except OSError as cleanup_error:
            logger.warning('되돌린 배포의 이전판 보관 폴더를 정리하지 못했습니다: %s', cleanup_error.filename or cleanup_target)
        if created_root_id is not None:
            try:
                if not _remove_created_root(archive_root, created_root_id, stage, knowledge_fd):
                    preserve = True
            except OSError as cleanup_error:
                logger.warning('이번 실행이 만든 이전판 폴더를 정리하지 못했습니다: %s', cleanup_error.filename or archive_root)
        if restore_error is not None:
            raise restore_error
        raise
    finally:
        if not preserve:
            try:
                shutil.rmtree(stage)
            except OSError:
                logger.warning('배포 준비 폴더를 정리하지 못해 보존합니다: %s', stage)
