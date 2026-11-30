"""상속 권한으로 준비한 PDF를 배포하고 최종 파일을 검사한다."""
from __future__ import annotations

import hashlib
import logging
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Callable

import fitz

logger = logging.getLogger('srs_automation')
# 교체한 이전 사양서는 제품 지식 폴더 안에 둔다. 지식 폴더의 부모(제품 상위 폴더)에는 쓰지 않는다.
PREVIOUS_FOLDER = '_이전판'


@dataclass
class PublishResult:
    published: list[str] = field(default_factory=list)
    retained: list[str] = field(default_factory=list)
    org_folder: str | None = None
    skipped: bool = False


def inspect_pdf(path: Path) -> dict:
    raw = path.read_bytes()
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


def _same_file_bytes(a: Path, b: Path, chunk_size: int = 1024 * 1024) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open('rb') as left, b.open('rb') as right:
        while True:
            chunk = left.read(chunk_size)
            if chunk != right.read(chunk_size):
                return False
            if not chunk:
                return True


def archive_and_publish(*, knowledge_folder: Path | None, generated_pdfs: list[Path],
                        file_date: str,
                        replace_pattern: str = '(사양서)*.pdf',
                        finalize: Callable[[PublishResult], None] | None = None) -> PublishResult:
    if knowledge_folder is None or not generated_pdfs:
        raise ValueError('배포 폴더와 PDF가 필요합니다.')
    if Path(file_date).name != file_date or file_date in {'', '.', '..'}:
        raise ValueError('안전한 배포 날짜가 필요합니다.')
    names = [p.name.casefold() for p in generated_pdfs]
    if len(names) != len(set(names)):
        raise ValueError('PDF 이름이 중복되었습니다.')
    expected = {p.name: inspect_pdf(p) for p in generated_pdfs}
    knowledge_folder.mkdir(parents=True, exist_ok=True)
    archive_root = knowledge_folder / PREVIOUS_FOLDER
    if archive_root.is_symlink() or getattr(archive_root, 'is_junction', lambda: False)():
        raise ValueError(f'이전판 보관 폴더는 링크일 수 없습니다: {archive_root}')
    if archive_root.exists() and not archive_root.is_dir():
        raise ValueError(f'이전판 보관 경로가 폴더가 아닙니다: {archive_root}')
    if archive_root.resolve() != knowledge_folder.resolve() / PREVIOUS_FOLDER:
        raise ValueError(f'이전판 보관 폴더가 지식 폴더 밖을 가리킵니다: {archive_root}')
    # tempfile.mkdtemp(mode=0700)의 Windows ACL을 최종 파일로 옮기지 않는다.
    stage = knowledge_folder.parent / ('.srs-publish-' + uuid.uuid4().hex)
    stage.mkdir()
    incoming, backup = stage / 'incoming', stage / 'originals'
    incoming.mkdir()
    backup.mkdir()
    originals = sorted(set(knowledge_folder.glob(replace_pattern)) |
                       {knowledge_folder / p.name for p in generated_pdfs if (knowledge_folder / p.name).exists()})
    if any(p.is_symlink() for p in originals):
        shutil.rmtree(stage)
        raise ValueError('배포 폴더의 사양서 링크는 교체할 수 없습니다.')
    changed: list[Path] = []
    preserve = False
    archive: Path | None = None
    created_root: Path | None = None
    try:
        for p in generated_pdfs:
            shutil.copy2(p, incoming / p.name)
            if inspect_pdf(incoming / p.name) != expected[p.name]:
                raise RuntimeError('준비한 PDF가 원본과 다릅니다.')
        for p in originals:
            shutil.copy2(p, backup / p.name)
        for p in generated_pdfs:
            dest = knowledge_folder / p.name
            (incoming / p.name).replace(dest)
            changed.append(dest)
            if inspect_pdf(dest) != expected[p.name]:
                raise RuntimeError(f'최종 PDF가 원본과 다릅니다: {p.name}')
        if originals:
            # 보관 위치는 지정할 수 없다. 지식 폴더 밖(예: 부모의 ORG)에 쓰는 경로를 남기지 않는다.
            created_root_candidate = archive_root if not archive_root.exists() else None
            candidate_archive = archive_root / (file_date + '-' + uuid.uuid4().hex[:12])
            if created_root_candidate is not None:
                archive_root.mkdir(parents=True, exist_ok=True)
                created_root = created_root_candidate
            candidate_archive.mkdir(exist_ok=False)
            archive = candidate_archive
            for p in originals:
                shutil.copy2(backup / p.name, archive / p.name)
                if not _same_file_bytes(archive / p.name, backup / p.name):
                    raise RuntimeError(f'이전판 보관본이 원본과 다릅니다: {p.name}')
        for p in originals:
            if p.name not in expected:
                p.unlink()
                changed.append(p)
        result = PublishResult(published=list(expected), retained=[p.name for p in originals],
                               org_folder=str(archive) if archive else None)
        if finalize:
            finalize(result)
        return result
    except BaseException:
        restore_error: BaseException | None = None
        try:
            for dest in reversed(changed):
                saved = backup / dest.name
                if saved.exists():
                    restore = stage / 'restore.pdf'
                    shutil.copy2(saved, restore)
                    restore.replace(dest)
                    if not _same_file_bytes(dest, saved):
                        raise RuntimeError('복구한 파일이 이전 파일과 다릅니다.')
                else:
                    dest.unlink(missing_ok=True)
        except BaseException as exc:
            preserve = True
            restore_error = RuntimeError(f'배포 복구 실패. 복구 사본을 보존했습니다: {stage}')
            restore_error.__cause__ = exc
        # 배포를 되돌렸거나 복구에 실패해도 이번 실행이 만든 보관본은 지운다. 기존 이전판은 건드리지 않는다.
        # 정리에 실패해도 경고만 남기고 원래 실패 원인을 그대로 알린다.
        try:
            if archive is not None and archive.exists():
                shutil.rmtree(archive)
            if created_root is not None and created_root.is_dir() and not any(created_root.iterdir()):
                created_root.rmdir()
        except OSError as cleanup_error:
            logger.warning('되돌린 배포의 이전판 보관 폴더를 지우지 못해 남깁니다: %s', cleanup_error.filename or archive)
        if restore_error is not None:
            raise restore_error
        raise
    finally:
        if not preserve:
            try:
                shutil.rmtree(stage)
            except OSError:
                logger.warning('배포 준비 폴더를 정리하지 못해 보존합니다: %s', stage)
