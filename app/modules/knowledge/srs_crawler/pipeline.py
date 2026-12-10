"""수집·PDF·최종 배포를 모두 확인한 뒤 완료본을 공개한다."""
from __future__ import annotations

import json
import hashlib
import shutil
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .collector import CollectStats, collect_project
from .logging_setup import RedactingFilter, setup_logging
from .partition import assign_file_groups
from .polarion_client import PolarionClient
from .problem_state import ProblemState
from .markdown_export import (EXPORT_RECORD_NAME, build_export_record, render_markdown, validate_markdown,
                              write_export_record)
from .publish import PUBLISH_LOCK_TIMEOUT_SECONDS, PublishResult, _publish_lock, archive_and_publish, inspect_file, inspect_pdf
from .render_recovery import render_group_pdf_with_recovery
from .run_lock import RunLock
from .snapshot_store import load_snapshot, save_manifest, save_snapshot, find_previous_snapshot_date
from .util import build_pdf_filename
from .validate import validate_run


def _now() -> datetime:
    return datetime.now(ZoneInfo('Asia/Seoul'))


def _raw(config) -> dict:
    return getattr(config, 'raw', None) or {}


def _exports(config) -> bool:
    return bool(_raw(config).get('export_markdown'))


def _stale(prior: dict, now: datetime, hhmm: str) -> bool:
    """그날 정해진 시각(KST) 전에 만든 완료본은, 지금이 그 시각 뒤이면 낡은 것으로 본다."""
    if not hhmm:
        return False
    hour, minute = (int(x) for x in hhmm.split(':'))
    slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    try:
        collected = datetime.fromisoformat(prior['collected_at'])
    except (KeyError, ValueError):
        return True
    return collected < slot <= now


def _md_pattern(config) -> str:
    return config.publish_pattern[:-4] + '.md' if config.publish_pattern.endswith('.pdf') else '*.md'


def _existing_set(config, md_bytes: bytes):
    """지식 폴더에 놓인 세트의 새 Markdown과 같으면 (pdf, md, 기록) 경로를, 아니면 None."""
    folder = config.knowledge_folder
    if folder is None or not folder.is_dir():
        return None
    mds = sorted(folder.glob(_md_pattern(config)))
    pdf, record = (mds[0].with_suffix('.pdf') if mds else None), folder / EXPORT_RECORD_NAME
    try:
        # 같은 이름 규칙의 PDF·Markdown이 정확히 한 벌이고 기록의 해시와 같을 때만 같은 세트로 본다.
        if (len(mds) != 1 or len(list(folder.glob(config.publish_pattern))) != 1 or mds[0].read_bytes() != md_bytes):
            return None
        data = json.loads(record.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or data.get('sha256') != {mds[0].name: inspect_file(mds[0])['sha256'],
                                                               pdf.name: inspect_pdf(pdf)['sha256']}:
            return None
    except (OSError, ValueError, AttributeError):
        return None
    return pdf, mds[0], record


def _json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.json.part')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def _error_detail(exc: BaseException) -> str:
    """실패 원인 문구. 토큰·비밀번호로 보이는 말이 있으면 통째로 가린다 (REQ-SYNC-003)."""
    text = str(exc).strip() or type(exc).__name__
    if any(key in text.lower() for key in RedactingFilter.REDACT_KEYS):
        return '[가림 - 민감정보 포함 가능성]'
    return text[:1000]


def run(config, snapshot_date: str | None = None, force: bool = False, publish: bool = True) -> dict:
    now = _now()
    today = now.date()
    exports = _exports(config)
    run_date = snapshot_date or today.isoformat()
    stamp = datetime.fromisoformat(run_date).strftime(config.filename_date_format)
    profile_hash = (hashlib.sha256(json.dumps(config.raw, sort_keys=True).encode()).hexdigest()
                    if getattr(config, 'collection_scope', '') else None)
    with RunLock(config.logs_dir / 'collection.lock'):
        logger = setup_logging(config.logs_dir, today.strftime('%Y%m%d'))
        complete = config.base_dir / run_date / 'manifest.json'
        if publish and snapshot_date is None and not force and complete.is_file():
            prior = json.loads(complete.read_text(encoding='utf-8'))
            if (prior.get('status') == 'SUCCESS' and prior.get('published') is True
                    and (not profile_hash or prior.get('profile_hash') == profile_hash)):
                try:
                    for record in prior['files']:
                        if inspect_pdf(config.base_dir / run_date / 'pdf' / record['name']) != record:
                            raise RuntimeError('완료본 파일이 실행 기록과 다릅니다.')
                        if inspect_pdf(config.knowledge_folder / record['name']) != record:
                            raise RuntimeError('지식 폴더의 완료본이 실행 기록과 다릅니다.')
                    if exports:
                        if not prior.get('companions'):
                            raise RuntimeError('완료본에 Markdown 세트가 없습니다.')
                        if snapshot_date is None and _stale(prior, now, _raw(config).get('reuse_after', '')):
                            raise RuntimeError('정해진 시각 전에 만든 완료본입니다.')
                        for record in prior['companions']:
                            if inspect_file(config.base_dir / run_date / 'export' / record['name']) != record:
                                raise RuntimeError('완료본 Markdown 세트가 실행 기록과 다릅니다.')
                            if inspect_file(config.knowledge_folder / record['name']) != record:
                                raise RuntimeError('지식 폴더의 Markdown 세트가 실행 기록과 다릅니다.')
                except (OSError, RuntimeError, ValueError):
                    if not profile_hash:
                        raise
                    logger.warning('완료본을 확인하지 못해 ALM에서 다시 수집합니다.')
                else:
                    logger.info('오늘 수집·배포 완료본을 다시 확인했습니다.')
                    return dict(prior, reused=True)
        run_id = today.strftime('%Y%m%d') + '-' + uuid.uuid4().hex[:12]
        work = config.base_dir / '.runs' / run_id
        html_dir, pdf_dir = work / 'html', work / 'pdf'
        html_dir.mkdir(parents=True)
        pdf_dir.mkdir()
        records, stats = [], []
        result = {'run_id': run_id, 'date': run_date, 'status': 'FAILED', 'published': False,
                  'reused': False, 'files': [], 'warnings': [], 'collected_at': now.isoformat(timespec='seconds')}
        if profile_hash:
            result['profile_hash'] = profile_hash
        snapshot_stage = config.snapshots_dir / '.runs' / run_id
        try:
            if snapshot_date:
                for project in config.projects:
                    saved = list(load_snapshot(config.snapshots_dir, run_date, project.id).values())
                    if not saved:
                        raise RuntimeError(f'수집 저장본이 없습니다: {project.id} / {run_date}')
                    records.extend(saved)
                    stats.append(CollectStats(project_id=project.id, total_items=len(saved), expected_total=len(saved)))
            else:
                with PolarionClient(config.host, config.token, config.verify_ssl, config.timeout_seconds,
                                        config.request_interval_seconds, config.page_size) as client:
                    for project in config.projects:
                        client.ping(project.id)
                        count = CollectStats(project_id=project.id)
                        saved = collect_project(client, project, config, snapshot_stage / '_images', count)
                        records.extend(saved)
                        stats.append(count)
                        result['stats'] = [asdict(s) for s in stats]
                        save_snapshot(snapshot_stage, run_date, project.id, saved)
                # 예상 건수와 빈 응답을 검사한 뒤에만 스냅샷을 확정한다.
                if any(s.errors or s.total_items == 0 or s.total_items != s.expected_total for s in stats):
                    raise RuntimeError('SRS 수집 건수 또는 상세 수집 검사에 실패했습니다.')
                if profile_hash and any(s.images_failed for s in stats):
                    raise RuntimeError('SRS 이미지 수집을 완료하지 못했습니다. 기존 정상 PDF를 유지합니다.')
                save_manifest(snapshot_stage, run_date, {'stats': [asdict(s) for s in stats]})
                for project in config.projects:
                    destination = config.snapshots_dir / run_date / project.id
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if destination.exists():
                        previous = config.archive_dir / run_id / project.id
                        previous.parent.mkdir(parents=True, exist_ok=True)
                        destination.replace(previous)
                    (snapshot_stage / run_date / project.id).replace(destination)
            groups, warnings = assign_file_groups(records, config)
            result['warnings'].extend(warnings)
            unchanged = None
            md_text = ''
            if exports:
                groups_with_records = [g for g in groups if g.records]
                if len(groups_with_records) != 1:
                    raise RuntimeError('Markdown 세트는 문서가 하나인 프로필에서만 만듭니다.')
                md_text = render_markdown(groups_with_records[0].records, title=groups_with_records[0].display_name,
                                          scope=config.collection_scope)
                validate_markdown(md_text)
                unchanged = None if force else _existing_set(config, md_text.encode('utf-8'))
            if unchanged:
                # 건너뛰어도 수집 건수 검사는 한다. 이전 판보다 크게 줄었으면 배포하지 않는다.
                previous_date = find_previous_snapshot_date(config.snapshots_dir, run_date)
                previous_count = sum(len(load_snapshot(config.snapshots_dir, previous_date, p.id)) for p in config.projects) if previous_date else None
                if previous_count and len(records) < previous_count * config.min_expected_srs_ratio:
                    raise RuntimeError('SRS 수집 건수가 이전보다 크게 줄어 배포하지 않습니다.')
                result['unchanged'] = True
                result['stats'] = [asdict(s) for s in stats]
                result['checks'] = [{'name': 'unchanged_collect_checks', 'ok': True, 'detail': f'records={len(records)}'}]
                pdfs = []
            else:
                state = ProblemState.load(config.snapshots_dir)
                pdfs, isolated = [], []
                for group in groups:
                    if not group.records:
                        continue
                    rendered, fallback = render_group_pdf_with_recovery(
                        group, project_label=group.records[0]['project_id'], html_dir=html_dir,
                        pdf_path=pdf_dir / build_pdf_filename(config.filename_prefix, group.display_name, stamp),
                        timeout_seconds=config.pdf_timeout_seconds, known_problem_srs=set(config.known_problem_srs),
                        problem_state=state)
                    pdfs.append(rendered)
                    isolated.extend(r['uid'] for r in fallback)
                state.save()
                previous_date = find_previous_snapshot_date(config.snapshots_dir, run_date)
                previous_count = sum(len(load_snapshot(config.snapshots_dir, previous_date, p.id)) for p in config.projects) if previous_date else None
                validation = validate_run(collect_stats=stats, all_records=records, pdf_results=pdfs,
                    expected_pdf_count=len([g for g in groups if g.records]), partition_warnings=warnings,
                    assigned_records=[r for g in groups for r in g.records],
                    required_pdf_names=[build_pdf_filename(config.filename_prefix, g.display_name, stamp) for g in groups if g.records],
                    previous_srs_count=previous_count, min_expected_srs_ratio=config.min_expected_srs_ratio,
                    require_all_pdfs=config.require_all_pdfs)
                result['checks'] = validation.checks
                result['stats'] = [asdict(s) for s in stats]
                result['warnings'].extend(f'서식 단순화: {uid}' for uid in isolated)
                result['warnings'].extend(f'이미지 실패: {r["uid"]}' for r in records if any(not i.get('ok') for i in r.get('image_results', [])))
                if not validation.ok:
                    raise RuntimeError('SRS·PDF 검사가 실패해 배포하지 않습니다.')
            companion_paths: list[Path] = []
            if unchanged:
                src_pdfs = [unchanged[0]]
                companion_paths = [unchanged[1], unchanged[2]]
            else:
                src_pdfs = [p.path for p in pdfs]
                if exports:
                    export_dir = work / 'export'
                    export_dir.mkdir()
                    md_path = export_dir / (src_pdfs[0].stem + '.md')
                    md_path.write_bytes(md_text.encode('utf-8'))
                    record_path = export_dir / EXPORT_RECORD_NAME
                    write_export_record(record_path, build_export_record(
                        edition=run_date, md_path=md_path, pdf_path=src_pdfs[0], srs_count=len(records),
                        collected_at=result['collected_at']))
                    companion_paths = [md_path, record_path]
            result['files'] = [inspect_pdf(path) for path in src_pdfs]
            if companion_paths:
                result['companions'] = [inspect_file(path) for path in companion_paths]
            if not publish:
                result['status'] = 'PREVIEW'
                return result
            # 공개 PDF 폴더 자체도 별도 준비하고 최종 파일을 검사한다.
            public = config.base_dir / run_date
            candidate = work / 'public'
            incoming = candidate / 'pdf'
            incoming.mkdir(parents=True)
            for path in src_pdfs:
                shutil.copy2(path, incoming / path.name)
                if inspect_pdf(incoming / path.name) != next(f for f in result['files'] if f['name'] == path.name):
                    raise RuntimeError('공개 준비본 PDF 검사가 실패했습니다.')
            if companion_paths:
                (candidate / 'export').mkdir()
                for path in companion_paths:
                    shutil.copy2(path, candidate / 'export' / path.name)
                    if inspect_file(candidate / 'export' / path.name) != next(f for f in result['companions'] if f['name'] == path.name):
                        raise RuntimeError('공개 준비본 Markdown 세트 검사가 실패했습니다.')
            def finalize(deployment):
                result.update(deployment=asdict(deployment), published=True, status='SUCCESS')
                _json(candidate / 'manifest.json', result)
                previous = work / 'previous-public'
                replaced = False
                try:
                    if public.exists():
                        public.replace(previous)
                    candidate.replace(public)
                    replaced = True
                    for record in result['files']:
                        if inspect_pdf(public / 'pdf' / record['name']) != record:
                            raise RuntimeError('최종 공개 PDF가 원본과 다릅니다.')
                    for record in result.get('companions', []):
                        if inspect_file(public / 'export' / record['name']) != record:
                            raise RuntimeError('최종 공개 Markdown 세트가 원본과 다릅니다.')
                    if json.loads(complete.read_text(encoding='utf-8')) != result:
                        raise RuntimeError('최종 완료 기록을 읽을 수 없습니다.')
                except BaseException:
                    result.update(published=False, status='FAILED')
                    if replaced:
                        public.replace(work / 'failed-public')
                    if previous.exists():
                        previous.replace(public)
                    raise
            if unchanged:
                # 바뀌지 않은 세트도 다른 배포가 교체하지 못하게 배포 잠금 안에서 다시 확인하고 기록한다.
                with _publish_lock(config.knowledge_folder, PUBLISH_LOCK_TIMEOUT_SECONDS):
                    if _existing_set(config, md_text.encode('utf-8')) != unchanged:
                        raise RuntimeError('기다리는 동안 지식 폴더의 세트가 바뀌었습니다.')
                    finalize(PublishResult(retained=[path.name for path in [*src_pdfs, *companion_paths]], skipped=True))
            else:
                archive_and_publish(knowledge_folder=config.knowledge_folder, generated_pdfs=src_pdfs,
                                    file_date=stamp, finalize=finalize, replace_pattern=config.publish_pattern,
                                    companions=companion_paths,
                                    companion_patterns=(_md_pattern(config), EXPORT_RECORD_NAME) if exports else ())
            logger.info('SRS 수집·PDF 배포 완료: %d건 / PDF %d개%s', len(records), len(src_pdfs), ' (사양 변경 없음)' if unchanged else '')
            return result
        except Exception as exc:
            result.update(status='FAILED', published=False)
            result['error'] = type(exc).__name__
            # 종류만 남기면 원인을 알 수 없다(2026-10-21 'OSError'). 문구와 경로를 함께 남기되 비밀로 보이면 가린다.
            result['error_detail'] = _error_detail(exc)
            logger.error('SRS 수집·배포 실패: %s: %s', type(exc).__name__, result['error_detail'])
            raise
        finally:
            _json(work / 'manifest.json', result)
