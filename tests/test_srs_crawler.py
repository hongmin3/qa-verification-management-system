"""Validates: REQ-SYNC-003. 합성 문서로 배포 실패와 수집 경계를 검증한다."""
import importlib
import json
import os
from pathlib import Path

import fitz
import pytest


def module(name):
    return importlib.import_module('app.modules.knowledge.srs_crawler.' + name)


@pytest.fixture(autouse=True)
def project_lock_dir(tmp_path, monkeypatch):
    """배포 잠금은 프로젝트 한 곳만 쓴다. 테스트는 그 위치를 tmp_path로 바꾸고 원래 계산 함수를 돌려준다."""
    publish = module('publish')
    real = publish._default_lock_dir
    monkeypatch.setattr(publish, '_default_lock_dir', lambda: tmp_path / 'locks')
    return real


def pdf(path, text='synthetic specification'):
    path.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 50), text)
        doc.save(path)
    return path


def test_publish_preserves_other_documents_and_verifies_final_files(tmp_path):
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    manual = pdf(live / '(매뉴얼) Manual.pdf', 'manual')
    before = manual.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf')
    result = publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013')
    assert result.published == [new.name]
    assert (live / new.name).read_bytes() == new.read_bytes()
    assert not old.exists()
    assert manual.read_bytes() == before
    assert list((live / '_이전판').rglob(old.name))
    assert not (tmp_path / 'ORG').exists()


def test_invalid_pdf_never_replaces_previous_specification(tmp_path):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf')
    before = old.read_bytes()
    bad = tmp_path / 'source.pdf'
    bad.write_bytes(b'not a PDF')
    with pytest.raises((ValueError, RuntimeError)):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[bad], file_date='261013')
    assert old.read_bytes() == before


def test_failed_final_readback_rolls_back_same_name_overwrite(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    replace = publish._replace_file
    corrupted = []
    def corrupt_once(path, target, fd):
        replace(path, target, fd)
        if Path(target) == old and not corrupted:
            corrupted.append(True)
            old.write_bytes(b'corrupt final destination')
    monkeypatch.setattr(publish, '_replace_file', corrupt_once)
    with pytest.raises((ValueError, RuntimeError)):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013')
    assert corrupted
    assert old.read_bytes() == before


def test_publish_does_not_use_restricted_tempfile_directory(tmp_path, monkeypatch):
    import tempfile
    publish = module('publish')
    def restricted(*args, **kwargs):
        raise AssertionError('tempfile directory grants only owner access')
    monkeypatch.setattr(tempfile, 'mkdtemp', restricted)
    new = pdf(tmp_path / 'source' / '(사양서) Spec.pdf')
    publish.archive_and_publish(knowledge_folder=tmp_path / 'knowledge', generated_pdfs=[new], file_date='261013')
    assert (tmp_path / 'knowledge' / new.name).read_bytes() == new.read_bytes()


def test_os_lock_rejects_overlap_and_allows_next_run(tmp_path):
    locks = module('run_lock')
    path = tmp_path / 'run.lock'
    with locks.RunLock(path):
        with pytest.raises(locks.LockHeldError):
            with locks.RunLock(path):
                pytest.fail('overlapping run acquired the lock')
    with locks.RunLock(path):
        pass


def test_native_sync_ignores_unfinished_newer_date(tmp_path):
    from app.modules.knowledge import vxvue_spec_sync as sync
    old = tmp_path / '2026-10-12'
    old.mkdir()
    old_pdf = pdf(old / 'pdf' / 'spec.pdf')
    record = module('publish').inspect_pdf(old_pdf)
    (old / 'manifest.json').write_text(json.dumps({'status': 'SUCCESS', 'published': True, 'files': [record]}))
    (tmp_path / '2026-10-13').mkdir()
    assert sync._latest_date_dir(tmp_path, require_complete=True) == old


def test_native_sync_rejects_pdf_that_differs_from_completed_manifest(tmp_path):
    from app.modules.knowledge import vxvue_spec_sync as sync
    folder = tmp_path / '2026-10-13'
    original = pdf(folder / 'pdf' / 'spec.pdf')
    record = module('publish').inspect_pdf(original)
    (folder / 'manifest.json').write_text(json.dumps({'status': 'SUCCESS', 'published': True, 'files': [record]}))
    original.write_bytes(b'incomplete replacement')
    assert sync._latest_date_dir(tmp_path, require_complete=True) is None


def test_publication_failure_restores_knowledge_before_returning(tmp_path):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    def fail_completion(result):
        raise OSError('cannot publish complete output')
    with pytest.raises(OSError):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new],
                                    file_date='261013', finalize=fail_completion)
    assert old.read_bytes() == before


def test_config_uses_current_secrets_and_root_relative_outputs(tmp_path, monkeypatch):
    from types import SimpleNamespace
    cfg = module('config')
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/srs-crawler.yaml').write_text('projects:\n  - id: Demo\npartition:\n  vxvue_project_id: Demo\n  vxvue_groups:\n    - file_key: spec\n      display_name: Spec\n      modules: ["01"]\n')
    settings = SimpleNamespace(root=tmp_path, secrets=SimpleNamespace(polarion_host='https://alm.example', polarion_token='synthetic-token'), get=lambda key, default=None: default)
    monkeypatch.setattr(cfg, 'get_settings', lambda: settings)
    monkeypatch.setattr(cfg, 'load_product_config', lambda slug: SimpleNamespace(knowledge_source=SimpleNamespace(dir=str(tmp_path / 'knowledge'))))
    loaded = cfg.load_config()
    assert loaded.host == 'https://alm.example'
    assert loaded.base_dir == tmp_path / 'output/srs_crawler'
    assert loaded.snapshots_dir == tmp_path / 'data/srs_crawler/snapshots'
    assert loaded.knowledge_folder == tmp_path / 'knowledge'


def test_pdf_worker_executes_native_package(tmp_path):
    pytest.importorskip('playwright', reason='SRS 수집 PC의 선택 라이브러리')
    converter = module('pdf')
    html = tmp_path / 'simple.html'
    html.write_text('<h1>Integrated crawler smoke</h1>', encoding='utf-8')
    result = converter.html_to_pdf(html, tmp_path / 'simple.pdf', timeout_seconds=90)
    assert result.ok, result.error
    with fitz.open(result.path) as doc:
        assert 'Integrated crawler smoke' in doc[0].get_text()


def pipeline_fixture(tmp_path, monkeypatch, fail_second=False):
    pytest.importorskip('bs4', reason='SRS 수집 PC의 선택 라이브러리')
    from types import SimpleNamespace
    engine = module('pipeline')
    cfg = SimpleNamespace(base_dir=tmp_path/'output', snapshots_dir=tmp_path/'snapshots',
        logs_dir=tmp_path/'logs', archive_dir=tmp_path/'archive', knowledge_folder=tmp_path/'knowledge',
        filename_date_format='%y%m%d', filename_prefix='(사양서) ', host='https://alm.example', token='synthetic',
        verify_ssl=True, timeout_seconds=10, request_interval_seconds=0, page_size=100,
        projects=[SimpleNamespace(id='Demo'), SimpleNamespace(id='Other')],
        known_problem_srs=[], pdf_timeout_seconds=10, min_expected_srs_ratio=.95, require_all_pdfs=True,
        vxvue_project_id='Demo', vxvue_groups=[SimpleNamespace(file_key='spec', display_name='Spec', modules=['01'])],
        single_file_projects=[SimpleNamespace(project_id='Other', file_key='other', display_name='Other')],
        publish_pattern='(사양서)*.pdf')
    class Client:
        def __init__(self, *args): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def ping(self, project):
            if fail_second and project == 'Other': raise RuntimeError('synthetic network failure')
    roots = []
    def collect(client, project, config, image_root, stats):
        roots.append(image_root)
        stats.total_items = stats.expected_total = 1
        return [{'uid':project.id+'/D-1', 'id':'D-1', 'project_id':project.id, 'module_key':'01', 'title':'synthetic', 'content_html':'<p>synthetic</p>'}]
    def render(group, **kwargs):
        path = pdf(kwargs['pdf_path'])
        return module('pdf').PdfResult(path=path,size_bytes=path.stat().st_size,page_count=1,ok=True), []
    monkeypatch.setattr(engine, 'PolarionClient', Client)
    monkeypatch.setattr(engine, 'collect_project', collect)
    monkeypatch.setattr(engine, 'render_group_pdf_with_recovery', render)
    return engine, cfg, roots


def test_failed_second_project_keeps_first_collected_snapshot_for_diagnosis(tmp_path, monkeypatch):
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch, fail_second=True)
    with pytest.raises(RuntimeError): engine.run(cfg)
    partial = list((cfg.snapshots_dir / '.runs').rglob('D-1.json'))
    assert len(partial) == 1
    assert json.loads(partial[0].read_text(encoding='utf-8'))['project_id'] == 'Demo'
    failed = json.loads(next((cfg.base_dir/'.runs').rglob('manifest.json')).read_text(encoding='utf-8'))
    assert failed['stats'][0]['total_items'] == 1
    assert not list(cfg.base_dir.glob('????-??-??/manifest.json'))


def test_forced_recollection_gets_new_image_cache(tmp_path, monkeypatch):
    engine, cfg, roots = pipeline_fixture(tmp_path, monkeypatch)
    assert engine.run(cfg)['status'] == 'SUCCESS'
    assert engine.run(cfg, force=True)['status'] == 'SUCCESS'
    assert roots[0] != roots[2]


def test_no_publish_never_reuses_published_success(tmp_path, monkeypatch):
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    prior = engine.run(cfg)
    before = {p.name:p.read_bytes() for p in cfg.knowledge_folder.iterdir()}
    preview = engine.run(cfg, publish=False)
    assert preview['status'] == 'PREVIEW'
    assert preview['published'] is False and preview['reused'] is False
    assert before == {p.name:p.read_bytes() for p in cfg.knowledge_folder.iterdir()}
    assert json.loads((cfg.base_dir/prior['date']/'manifest.json').read_text(encoding='utf-8'))['run_id'] == prior['run_id']


def test_completion_manifest_write_failure_is_recorded_failed(tmp_path, monkeypatch):
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    prior = engine.run(cfg)
    write_json = engine._json
    def fail_public(path, value):
        if path.parent.name == 'public': raise OSError('synthetic completion write failure')
        return write_json(path, value)
    monkeypatch.setattr(engine, '_json', fail_public)
    with pytest.raises(OSError): engine.run(cfg, force=True)
    failed = [json.loads(p.read_text(encoding='utf-8')) for p in (cfg.base_dir/'.runs').glob('*/manifest.json')]
    assert sorted(r['status'] for r in failed) == ['FAILED', 'SUCCESS']
    assert all(not r['published'] for r in failed if r['status'] == 'FAILED')
    assert json.loads((cfg.base_dir/prior['date']/'manifest.json').read_text(encoding='utf-8'))['run_id'] == prior['run_id']


def test_failure_records_the_error_message_for_diagnosis(tmp_path, monkeypatch, caplog):
    """Validates: REQ-SYNC-003. 2026-10-21 실패는 'OSError' 만 남아 원인을 알 수 없었다."""
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    engine.run(cfg)
    write_json = engine._json
    def fail_public(path, value):
        if path.parent.name == 'public': raise PermissionError(13, '다른 프로세스가 파일을 사용 중', str(path))
        return write_json(path, value)
    monkeypatch.setattr(engine, '_json', fail_public)
    with caplog.at_level('ERROR', logger='srs_automation'), pytest.raises(OSError):
        engine.run(cfg, force=True)
    failed = [json.loads(p.read_text(encoding='utf-8')) for p in (cfg.base_dir/'.runs').glob('*/manifest.json')]
    [record] = [r for r in failed if r['status'] == 'FAILED']
    assert record['error'] == 'PermissionError'
    assert '다른 프로세스가 파일을 사용 중' in record['error_detail'] and 'manifest.json' in record['error_detail']
    assert any('다른 프로세스가 파일을 사용 중' in r.getMessage() for r in caplog.records)


def test_failure_detail_hides_secret_looking_text(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 비밀 값이 들어 있을 수 있는 문구는 가린다."""
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    engine.run(cfg)
    write_json = engine._json
    def fail_public(path, value):
        if path.parent.name == 'public': raise OSError('Authorization: Bearer abc123')
        return write_json(path, value)
    monkeypatch.setattr(engine, '_json', fail_public)
    with pytest.raises(OSError):
        engine.run(cfg, force=True)
    failed = [json.loads(p.read_text(encoding='utf-8')) for p in (cfg.base_dir/'.runs').glob('*/manifest.json')]
    [record] = [r for r in failed if r['status'] == 'FAILED']
    assert 'abc123' not in json.dumps(record, ensure_ascii=False)
    assert record['error_detail'].startswith('[가림')


def test_crawler_does_not_retry_invalid_comment_request(tmp_path, monkeypatch):
    import httpx
    import time
    transport = module('polarion_client')
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(400)
    factory = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: factory(transport=httpx.MockTransport(handler), **kwargs))
    def single_get(url, **kwargs):
        kwargs.pop('verify', None)
        with factory(transport=httpx.MockTransport(handler)) as temporary:
            return temporary.get(url, **kwargs)
    monkeypatch.setattr(httpx, 'get', single_get)
    monkeypatch.setattr(time, 'sleep', lambda seconds: None)
    client = transport.PolarionClient('https://alm.example', 'synthetic', request_interval_seconds=0)
    with pytest.raises(transport.PolarionApiError): client.get_comments('Demo', 'D-1')
    assert len(calls) == 1


def test_staging_cleanup_failure_does_not_turn_completed_deployment_into_failure(tmp_path, monkeypatch):
    publish = module('publish')
    def locked(path): raise PermissionError('synthetic antivirus lock')
    monkeypatch.setattr(publish.shutil, 'rmtree', locked)
    new = pdf(tmp_path / 'source' / '(사양서) Spec.pdf')
    result = publish.archive_and_publish(knowledge_folder=tmp_path/'knowledge', generated_pdfs=[new], file_date='261013')
    assert result.published == [new.name]
    assert (tmp_path/'knowledge'/new.name).read_bytes() == new.read_bytes()


def test_failed_public_readback_restores_both_deployment_locations(tmp_path, monkeypatch):
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    prior = engine.run(cfg)
    before = {p.name:p.read_bytes() for p in cfg.knowledge_folder.iterdir()}
    inspect = engine.inspect_pdf
    failed = []
    def unreadable(path):
        if path.parent.parent == cfg.base_dir/prior['date'] and not failed:
            failed.append(True)
            raise ValueError('synthetic final public readback failure')
        return inspect(path)
    monkeypatch.setattr(engine, 'inspect_pdf', unreadable)
    with pytest.raises(ValueError): engine.run(cfg, force=True)
    assert failed
    assert before == {p.name:p.read_bytes() for p in cfg.knowledge_folder.iterdir()}
    assert json.loads((cfg.base_dir/prior['date']/'manifest.json').read_text(encoding='utf-8'))['run_id'] == prior['run_id']


def test_collect_schedule_retries_a_failed_start():
    """Validates: REQ-SYNC-003. 2026-10-23 09:00 은 PC 재시작 중이라 시작하지 못했고 다음 실행이 사흘 뒤였다."""
    from pathlib import Path
    script = (Path(__file__).resolve().parents[1] / 'scripts' / 'install_srs_schedule.ps1').read_text(encoding='utf-8-sig')
    settings = next(line for line in script.splitlines() if line.strip().startswith('$settings = New-ScheduledTaskSettingsSet'))
    assert '-RestartCount 3' in settings
    assert '-RestartInterval (New-TimeSpan -Minutes 10)' in settings
    assert '-StartWhenAvailable' in settings and '-MultipleInstances IgnoreNew' in settings


def test_collect_schedule_runs_after_10am_and_syncs_right_after():
    """Validates: REQ-SYNC-003, REQ-SYNC-001. 담당자 PC 는 평일 10:00 에 켜진다(2026-10-26 사용자 결정).
    03:30·09:00 예약은 PC 가 꺼져 있어 늘 만회 실행에 기대었고, 10-26 에는 그 만회가 부팅 직후 로그온 실패로 빠졌다."""
    from pathlib import Path
    script = (Path(__file__).resolve().parents[1] / 'scripts' / 'install_srs_schedule.ps1').read_text(encoding='utf-8-sig')
    assert "-At '10:20'" in script and "-At '09:00'" not in script
    assert '-AtLogOn' in script and "Delay = 'PT15M'" in script
    assert '-Action @($collectAction, $syncAction)' in script
    assert 'Disable-ScheduledTask -TaskName $oldSync.TaskName' in script
    assert "-At '11:00'" in script and '-Trigger $almTrigger' in script


def test_vxportview_schedule_is_separate_from_vxvue_collect():
    """Validates: REQ-SYNC-003. VXPortView 수집은 별도 예약으로 매일 돌고 VXvue 예약(QA_SRS_Collect)을 바꾸지 않는다."""
    from pathlib import Path
    script = (Path(__file__).resolve().parents[1] / 'scripts' / 'install_vxportview_srs_schedule.ps1').read_text(encoding='utf-8-sig')
    assert "$TaskName = 'QA_SRS_Collect_VXPortView'" in script
    assert "QA_SRS_Collect'" not in script.replace("QA_SRS_Collect_VXPortView'", '')
    assert '--profile vxportview' in script and 'sync_vxvue_spec' not in script
    assert "-Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At '04:00'" in script and "Delay = 'PT5M'" in script
    settings = next(line for line in script.splitlines() if line.strip().startswith('$settings = New-ScheduledTaskSettingsSet'))
    assert '-RestartCount 3' in settings and '-StartWhenAvailable' in settings and '-MultipleInstances Queue' in settings


def _tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def _junction(link, target):
    import os
    import subprocess
    if os.name != 'nt':
        link.symlink_to(target, target_is_directory=True)
    else:
        subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(link), str(target)],
                       check=True, stdout=subprocess.DEVNULL)


@pytest.mark.parametrize('product, folder, legacy, current_name, previous_name', [
    ('vxvue', 'VXvue 지식파일', 'vxvue', '(사양서) VXvue 사양서1(261201).pdf', '(사양서) VXvue 사양서1(261130).pdf'),
    ('bellalun', 'Bellalun Viewer 지식파일', 'Bellalun Viewer',
     '(사양서) Bellalun Viewer ALM 사양서 1.0.12(261201).pdf', '(사양서) Bellalun Viewer ALM 사양서 1.0.12(261130).pdf'),
])
def test_archive_via_link(
        tmp_path, product, folder, legacy, current_name, previous_name):
    """Validates: REQ-SYNC-003. 이전판은 제품 지식 폴더 안에만 남고 상위 ORG를 만들지 않는다."""
    publish = module('publish')
    integrated = tmp_path / 'new' / product
    physical = integrated / folder
    history = physical / '_이전판' / '2026-11-12'
    pdf(history / '(사양서) 과거.pdf', 'history')
    old = pdf(physical / previous_name, 'previous')
    old_bytes = old.read_bytes()
    manual = pdf(physical / '(매뉴얼) Manual.pdf', 'manual')
    kept = _tree(history)
    legacy_parent = tmp_path / legacy
    legacy_parent.mkdir()
    _junction(legacy_parent / folder, physical)
    # 구 경로(정션)로 한 번, 통합 실물 경로로 한 번 게시한다. 두 번째는 같은 이름의 재게시다.
    published = {}
    for label, knowledge in (('legacy', legacy_parent / folder), ('physical', physical)):
        new = pdf(tmp_path / 'source' / label / current_name, 'current ' + label)
        published[label] = new.read_bytes()
        result = publish.archive_and_publish(knowledge_folder=knowledge, generated_pdfs=[new], file_date='261201',
                                             replace_pattern='(사양서)*.pdf')
        assert result.published == [current_name]
        assert Path(result.org_folder).resolve().parent == (physical / '_이전판').resolve()
        assert (physical / current_name).read_bytes() == new.read_bytes()
    archives = sorted(p for p in (physical / '_이전판').iterdir() if p.name.startswith('261201-'))
    assert len(archives) == 2
    assert [(a / previous_name).read_bytes() for a in archives if (a / previous_name).is_file()] == [old_bytes]
    # 두 번째 게시가 첫 게시본을 보관하고 실물 경로에는 두 번째 게시본이 남는다.
    assert [(a / current_name).read_bytes() for a in archives if (a / current_name).is_file()] == [published['legacy']]
    assert (physical / current_name).read_bytes() == published['physical'] != published['legacy']
    assert _tree(history) == kept
    assert manual.is_file() and not old.exists()
    for parent in (legacy_parent, integrated, tmp_path, integrated.parent):
        assert not (parent / 'ORG').exists()
        assert not list(parent.glob('.srs-publish-*'))


def test_bellalun_profiles_share_previous_folder_without_touching_each_other(tmp_path):
    """Validates: REQ-SYNC-003. 두 Bellalun 프로필은 자기 판만 교체하고 같은 _이전판에 보관한다."""
    publish = module('publish')
    live = tmp_path / 'Bellalun Viewer 지식파일'
    stable = pdf(live / '(사양서) Bellalun Viewer ALM 사양서 1.0.12(261130).pdf', 'stable old')
    target = pdf(live / '(사양서) Bellalun Viewer ALM 사양서 2.0.0 (목표 버전)(261130).pdf', 'target old')
    target_bytes = target.read_bytes()
    new = pdf(tmp_path / 'src' / '(사양서) Bellalun Viewer ALM 사양서 1.0.12(261201).pdf', 'stable new')
    publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201',
                                replace_pattern='(사양서) Bellalun Viewer ALM 사양서 1.0.12(*).pdf')
    assert target.read_bytes() == target_bytes and not stable.exists()
    newer = pdf(tmp_path / 'src2' / '(사양서) Bellalun Viewer ALM 사양서 2.0.0 (목표 버전)(261201).pdf', 'target new')
    publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[newer], file_date='261201',
                                replace_pattern='(사양서) Bellalun Viewer ALM 사양서 2.0.0 (목표 버전)(*).pdf')
    archived = sorted(p.name for p in (live / '_이전판').rglob('*.pdf'))
    assert archived == sorted([stable.name, target.name])
    assert (live / new.name).is_file() and (live / newer.name).is_file()
    assert not (tmp_path / 'ORG').exists()


def test_archive_location_cannot_be_redirected_outside_product_folder(tmp_path):
    """Validates: REQ-SYNC-003. 보관 위치를 따로 지정하는 인자가 없어 부모의 ORG로 보낼 수 없다."""
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf', 'new')
    with pytest.raises(TypeError):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013',
                                    org_folder=tmp_path / 'ORG')
    assert old.read_bytes() == before and not (live / new.name).exists()
    assert not (tmp_path / 'ORG').exists() and not list(tmp_path.glob('.srs-publish-*'))


def test_first_publish_creates_no_empty_previous_folder(tmp_path):
    publish = module('publish')
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf')
    result = publish.archive_and_publish(knowledge_folder=tmp_path / 'knowledge', generated_pdfs=[new], file_date='261013')
    assert result.org_folder is None
    assert not (tmp_path / 'knowledge' / '_이전판').exists()
    assert not (tmp_path / 'ORG').exists()


def test_failed_publication_removes_only_its_own_archive(tmp_path):
    publish = module('publish')
    live = tmp_path / 'knowledge'
    history = pdf(live / '_이전판' / '2026-11-12' / '(사양서) 과거.pdf', 'history')
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf', 'new')
    def fail_completion(result):
        assert Path(result.org_folder).is_dir()
        raise OSError('cannot publish complete output')
    with pytest.raises(OSError):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_completion)
    assert old.read_bytes() == before and not (live / new.name).exists()
    assert [p.name for p in (live / '_이전판').iterdir()] == ['2026-11-12']
    assert history.is_file()
    fresh = tmp_path / 'fresh'
    pdf(fresh / old.name, 'old')
    with pytest.raises(OSError):
        publish.archive_and_publish(knowledge_folder=fresh, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_completion)
    assert not (fresh / '_이전판').exists()


def test_archive_cleanup_failure_keeps_original_error(tmp_path, monkeypatch, caplog):
    """Validates: REQ-SYNC-003. 보관 폴더 정리 실패가 원래 실패 원인을 가리지 않는다."""
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf', 'new')
    rmtree = publish.shutil.rmtree
    def locked(path, *args, **kwargs):
        if Path(path).name == 'discarded-archive':
            raise PermissionError('synthetic indexer lock')
        return rmtree(path, *args, **kwargs)
    monkeypatch.setattr(publish.shutil, 'rmtree', locked)
    def fail_completion(result):
        raise OSError('cannot publish complete output')
    with caplog.at_level('WARNING', logger='srs_automation'), pytest.raises(OSError, match='cannot publish'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_completion)
    assert old.read_bytes() == before and not (live / new.name).exists()
    assert any('보관 폴더' in r.getMessage() for r in caplog.records)
    assert not (live / '_이전판').exists()
    assert not list(tmp_path.glob('.srs-publish-*'))


def test_pipeline_rerun_keeps_previous_versions_inside_product_folder(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 수집·재사용·강제 재수집 동안 이전판을 제품 폴더 안에 쌓는다."""
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    history = pdf(cfg.knowledge_folder / '_이전판' / '2026-11-12' / '(사양서) 과거.pdf', 'history')
    kept = history.read_bytes()
    first = engine.run(cfg)
    assert first['status'] == 'SUCCESS'
    assert engine.run(cfg)['reused'] is True
    forced = engine.run(cfg, force=True)
    archive = Path(forced['deployment']['org_folder'])
    assert archive.parent == cfg.knowledge_folder / '_이전판'
    assert sorted(p.name for p in archive.iterdir()) == sorted(f['name'] for f in first['files'])
    assert history.read_bytes() == kept
    assert not (tmp_path / 'ORG').exists()


def test_archive_collision_preserves_existing_archive(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 보관 폴더 이름이 겹쳐 실패해도 기존 보관 폴더를 지우지 않는다."""
    import uuid
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    existing_dir = live / '_이전판' / '261013-000000000000'
    existing_file = pdf(existing_dir / '(사양서) Kept(261011).pdf', 'kept')
    kept_bytes = existing_file.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf', 'new')
    fixed_uuid = uuid.UUID('00000000-0000-0000-0000-000000000000')
    monkeypatch.setattr(publish.uuid, 'uuid4', lambda: fixed_uuid)
    with pytest.raises(FileExistsError):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013')
    assert old.read_bytes() == before
    assert not (live / new.name).exists()
    assert existing_file.read_bytes() == kept_bytes
    assert not list(tmp_path.glob('.srs-publish-*'))


def test_previous_folder_external_junction_is_rejected(tmp_path):
    """Validates: REQ-SYNC-003. _이전판이 외부 경로 정션이면 파일 교체 전에 배포를 중단한다."""
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    outside = tmp_path / 'outside'
    outside.mkdir()
    _junction(live / '_이전판', outside)
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf', 'new')
    with pytest.raises(ValueError, match='이전판 보관 폴더 위치가 유효하지 않습니다'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013')
    assert old.read_bytes() == before
    assert not (live / new.name).exists()
    assert not list(outside.iterdir())
    assert not list(tmp_path.glob('.srs-publish-*'))


def test_restore_failure_still_cleans_incomplete_archive_and_preserves_stage(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 배포 복구가 실패해도 이번 실행이 만든 보관 폴더는 정리하고 원본 사본이 든 준비 폴더를 보존한다."""
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    history = pdf(live / '_이전판' / '2026-11-12' / '(사양서) 과거.pdf', 'history')
    kept_history = history.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    real_copy2 = publish.shutil.copy2
    def fail_restore(src, dst, *args, **kwargs):
        if Path(dst).name == 'restore.pdf':
            raise OSError('restore copy failed')
        return real_copy2(src, dst, *args, **kwargs)
    monkeypatch.setattr(publish.shutil, 'copy2', fail_restore)
    def fail_finalize(result):
        assert Path(result.org_folder).is_dir()
        raise OSError('finalize failed')
    with pytest.raises(RuntimeError, match='배포 복구 실패'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_finalize)
    preserved = list(tmp_path.glob('.srs-publish-*'))
    assert len(preserved) == 1
    assert (preserved[0] / 'originals' / old.name).read_bytes() == before
    assert [p.name for p in (live / '_이전판').iterdir()] == ['2026-11-12']
    assert history.read_bytes() == kept_history


def test_rollback_skips_archive_cleanup_when_directory_identity_changes(tmp_path, caplog):
    """Validates: REQ-SYNC-003. 롤백 시 보관 폴더가 다른 디렉터리로 바뀌었으면 삭제하지 않고 경고만 남긴다."""
    import shutil
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261012).pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261013).pdf', 'new')
    foreign = tmp_path / 'foreign'
    foreign_file = pdf(foreign / 'keep.pdf', 'foreign')
    foreign_bytes = foreign_file.read_bytes()
    def swap_archive_and_fail(result):
        archive = Path(result.org_folder)
        shutil.rmtree(archive)
        _junction(archive, foreign)
        raise OSError('finalize failed after swap')
    with caplog.at_level('WARNING', logger='srs_automation'), pytest.raises(OSError, match='finalize failed'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013',
                                    finalize=swap_archive_and_fail)
    assert old.read_bytes() == before
    assert foreign_file.read_bytes() == foreign_bytes
    assert any('소유권' in r.getMessage() for r in caplog.records)


def test_same_file_bytes_compares_in_chunks(tmp_path):
    """Validates: REQ-SYNC-003. 청크 단위 바이트 비교가 크기·내용 차이를 정확히 구분한다."""
    publish = module('publish')
    a = tmp_path / 'a.bin'
    b = tmp_path / 'b.bin'
    c = tmp_path / 'c.bin'
    d = tmp_path / 'd.bin'
    payload = b'0123456789' * 25
    a.write_bytes(payload)
    b.write_bytes(payload)
    c.write_bytes(payload[:-1] + b'X')
    d.write_bytes(payload + b'!')
    for chunk_size in (1, 7, 64, 1024):
        assert publish._same_file_bytes(a, b, chunk_size=chunk_size) is True
        assert publish._same_file_bytes(a, c, chunk_size=chunk_size) is False
        assert publish._same_file_bytes(a, d, chunk_size=chunk_size) is False


def test_rollback_restores_physical_knowledge_after_legacy_junction_changes(tmp_path):
    publish = module('publish')
    old = pdf(tmp_path / 'physical' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    other = pdf(tmp_path / 'other' / old.name, 'unrelated data')
    other_before = other.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    legacy = tmp_path / 'legacy'
    _junction(legacy, old.parent)

    def fail_after_retarget(result):
        if hasattr(legacy, 'is_junction') and legacy.is_junction():
            legacy.rmdir()
        else:
            legacy.unlink()
        _junction(legacy, other.parent)
        raise OSError('finalize failed')

    with pytest.raises(OSError, match='finalize failed'):
        publish.archive_and_publish(knowledge_folder=legacy, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_after_retarget)
    assert old.read_bytes() == before
    assert other.read_bytes() == other_before
    assert not (old.parent / '_이전판').exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows 배포 이름 바꾸기 경합')
def test_archive_swapped_right_after_publication_is_never_owned(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    root = old.parent / '_이전판'
    root.mkdir()
    foreign = pdf(tmp_path / 'foreign' / 'keep.pdf', 'foreign')
    kept = foreign.read_bytes()
    rename = Path.rename

    def swap_after_rename(path, destination):
        result = rename(path, destination)
        if path.name == 'archive' and destination.parent == root:
            rename(destination, tmp_path / 'displaced')
            rename(foreign.parent, destination)
        return result

    monkeypatch.setattr(Path, 'rename', swap_after_rename)

    def cannot_finalize(result):
        raise OSError('finalize failed')

    with pytest.raises((OSError, RuntimeError)):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013',
                                    finalize=cannot_finalize)
    assert old.read_bytes() == before
    assert any(p.read_bytes() == kept for p in root.rglob('keep.pdf'))


@pytest.mark.skipif(os.name != 'nt', reason='Windows 정션 경합')
def test_archive_parent_cannot_be_retargeted_during_windows_publication(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    new = pdf(tmp_path / 'source' / old.name, 'new')
    root = old.parent / '_이전판'
    root.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    rename = Path.rename
    attempted = []

    def retarget_before_rename(path, destination):
        if path.name == 'archive' and destination.parent == root:
            attempted.append(True)
            try:
                rename(root, tmp_path / 'displaced')
            except PermissionError:
                pass
            else:
                _junction(root, outside)
        return rename(path, destination)

    monkeypatch.setattr(Path, 'rename', retarget_before_rename)
    result = publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013')
    assert attempted
    assert not list(outside.iterdir())
    assert Path(result.org_folder).parent.resolve() == root


def test_rollback_preserves_archive_swapped_immediately_before_cleanup(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    foreign = pdf(tmp_path / 'foreign' / 'keep.pdf', 'foreign')
    kept = foreign.read_bytes()
    archive = None
    attempted = []
    matches = publish._directory_matches

    def swap_after_identity_read(path, expected, **kwargs):
        owned = matches(path, expected, **kwargs)
        if path == archive and owned and not attempted:
            attempted.append(True)
            archive.rename(tmp_path / 'displaced')
            foreign.parent.rename(archive)
        return owned

    monkeypatch.setattr(publish, '_directory_matches', swap_after_identity_read)

    def fail_completion(result):
        nonlocal archive
        archive = Path(result.org_folder)
        raise OSError('finalize failed')

    with pytest.raises(OSError, match='finalize failed'):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_completion)
    assert attempted
    assert old.read_bytes() == before
    # 바꿔치기된 다른 폴더는 준비 폴더가 아니라 원래 공개 이름으로 돌아온다.
    assert (archive / 'keep.pdf').read_bytes() == kept
    assert [p.read_bytes() for p in tmp_path.rglob('keep.pdf')] == [kept]


def test_atomic_archive_move_preserves_late_empty_name_collision(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    collision = {}
    move = publish._publish_directory

    def create_collision(source, destination, parent_fd):
        if source.name == 'archive':
            destination.mkdir()
            collision[destination] = publish._path_identity(destination)
        return move(source, destination, parent_fd)

    monkeypatch.setattr(publish, '_publish_directory', create_collision)

    with pytest.raises(FileExistsError):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013')
    assert old.read_bytes() == before
    assert len(collision) == 1
    existing, identity = collision.popitem()
    assert publish._path_identity(existing) == identity
    assert not list(existing.iterdir())


def test_cleanup_guard_mismatch_preserves_original_failure(tmp_path, monkeypatch, caplog):
    from contextlib import contextmanager

    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    guard = publish._guard_directory
    rollback = False

    @contextmanager
    def guard_after_root_change(path, *args, **kwargs):
        if rollback and path.name == '_이전판' and not (tmp_path / 'original-archive').exists():
            path.rename(tmp_path / 'original-archive')
            pdf(path / 'replacement' / 'keep.pdf', 'foreign')
        with guard(path, *args, **kwargs) as fd:
            yield fd

    monkeypatch.setattr(publish, '_guard_directory', guard_after_root_change)

    def fail_completion(result):
        nonlocal rollback
        rollback = True
        raise OSError('original failure')

    with pytest.raises(OSError, match='original failure'):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_completion)
    assert old.read_bytes() == before
    assert (old.parent / '_이전판' / 'replacement' / 'keep.pdf').exists()
    assert '보관 폴더' in caplog.text


@pytest.mark.parametrize('stamp', ['../../ORG/261201', r'..\..\ORG\261201', '2026/12/01', '2026-12-01'])
def test_archive_stamp_is_a_six_digit_filename_component(tmp_path, stamp):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    with pytest.raises(ValueError, match='배포 날짜'):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date=stamp)
    assert old.read_bytes() == before
    assert not (old.parent / '_이전판').exists() and not (tmp_path / 'ORG').exists()


def test_unavailable_file_identity_is_not_evidence_for_removal(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import stat

    publish = module('publish')
    pretend = SimpleNamespace(st_ino=0, st_dev=1, st_mode=stat.S_IFDIR)
    monkeypatch.setattr(Path, 'lstat', lambda self: pretend)
    assert not publish._directory_matches(tmp_path, (1, 0))


def test_windows_name_surrogate_is_distinct_from_cloud_placeholder():
    from types import SimpleNamespace
    import stat

    publish = module('publish')
    assert publish._is_redirect(SimpleNamespace(st_mode=stat.S_IFDIR, st_reparse_tag=0xA0000003))
    assert not publish._is_redirect(SimpleNamespace(st_mode=stat.S_IFDIR, st_reparse_tag=0x9000001A))


@pytest.mark.skipif(os.name == 'nt', reason='POSIX의 디렉터리 이동 중 상대 FD 동작')
def test_posix_folder_swap_does_not_write_to_replacement(tmp_path, monkeypatch):
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    foreign = pdf(tmp_path / 'foreign' / old.name, 'unrelated')
    foreign_before = foreign.read_bytes()
    moved = tmp_path / 'original'
    replace = publish._replace_file

    def swap_at_publish(source, dest, fd):
        if source.parent.name == 'incoming':
            live.rename(moved)
            foreign.parent.rename(live)
        replace(source, dest, fd)

    monkeypatch.setattr(publish, '_replace_file', swap_at_publish)
    with pytest.raises((RuntimeError, OSError), match='폴더가 바뀌었습니다'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013')
    assert (moved / old.name).read_bytes() == before
    assert (live / old.name).read_bytes() == foreign_before
    assert not (moved / '_이전판').exists() and not (live / '_이전판').exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows 파일명 대소문자 경합')
@pytest.mark.parametrize('abort', [False, True])
def test_case_only_publish_and_restore(tmp_path, abort):
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) Spec.pdf', 'new')

    def fail(_):
        raise OSError('synthetic finalize failure')

    if abort:
        with pytest.raises(OSError, match='synthetic finalize failure'):
            publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013', finalize=fail)
        assert [p.name for p in live.iterdir()] == [old.name]
        assert old.read_bytes() == before
    else:
        result = publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013')
        assert (live / new.name).read_bytes() == new.read_bytes()
        assert (Path(result.org_folder) / old.name).read_bytes() == before
        assert [p.name for p in live.glob('*.pdf')] == [new.name]
        assert [p.name for p in Path(result.org_folder).iterdir()] == [old.name]


def test_broken_link_at_generated_name_is_rejected(tmp_path):
    publish = module('publish')
    live = tmp_path / 'knowledge'
    target = tmp_path / 'former-target'
    live.mkdir()
    target.mkdir()
    new = pdf(tmp_path / 'source' / 'other.pdf', 'new')
    link = live / new.name
    _junction(link, target)
    target.rmdir()
    with pytest.raises(ValueError, match='사양서 링크'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013')
    assert os.path.lexists(link) and not target.exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows 읽기 전용 파일 속성')
def test_readonly_input_does_not_block_rollback(tmp_path):
    import stat

    publish = module('publish')
    live = tmp_path / 'knowledge'
    new = pdf(tmp_path / 'source' / '(사양서) Spec.pdf', 'new')

    def fail(_):
        raise OSError('synthetic finalize failure')

    new.chmod(stat.S_IREAD)
    try:
        with pytest.raises(OSError, match='synthetic finalize failure'):
            publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261013', finalize=fail)
        assert not list(live.iterdir())
        assert not list(tmp_path.glob('.srs-publish-*'))
        assert not new.stat().st_mode & stat.S_IWRITE
    finally:
        new.chmod(stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.skipif(os.name != 'nt', reason='Windows 원본 핸들의 리파스 태그 검사')
def test_original_replaced_with_junction_before_copy_is_rejected(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    outside = pdf(tmp_path / 'outside' / 'keep.pdf', 'outside')
    displaced = tmp_path / 'displaced.pdf'
    open_handle = publish._windows_handle

    def swap_at_open(path, access, share):
        if path == old and access == 0x80000000:
            old.rename(displaced)
            _junction(old, outside.parent)
        return open_handle(path, access, share)

    monkeypatch.setattr(publish, '_windows_handle', swap_at_open)
    with pytest.raises(ValueError, match='사양서 링크'):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013')
    assert displaced.read_bytes() == before and outside.is_file()
    assert not (old.parent / '_이전판').exists() and not list(tmp_path.glob('.srs-publish-*'))


@pytest.mark.skipif(os.name != 'nt', reason='Windows 핸들로 소유한 디렉터리만 삭제')
def test_created_root_replaced_before_delete_is_preserved(tmp_path, monkeypatch):
    publish = module('publish')
    root = tmp_path / '_이전판'
    root.mkdir()
    identity = publish._path_identity(root)
    outside = pdf(tmp_path / 'outside' / 'keep.pdf', 'outside')
    open_handle = publish._windows_handle

    def swap_at_open(path, access, share):
        if path == root:
            root.rename(tmp_path / 'displaced')
            _junction(root, outside.parent)
        return open_handle(path, access, share)

    monkeypatch.setattr(publish, '_windows_handle', swap_at_open)
    with pytest.raises(OSError, match='폴더가 바뀌었습니다'):
        publish._remove_created_root(root, identity, tmp_path / 'stage', None)
    assert os.path.lexists(root) and outside.is_file()


@pytest.mark.skipif(os.name != 'nt', reason='Windows 보관 경로 MAX_PATH 경계')
@pytest.mark.parametrize('parent_segment', [False, True])
def test_long_path_archive_keeps_external_path_format(tmp_path, parent_segment):
    publish = module('publish')
    live = tmp_path / ('k' * (236 - len(str(tmp_path)) - 1))
    old = pdf(live / '(사양서) a.pdf', 'old')
    new = pdf(tmp_path / 'source' / '(사양서) b.pdf', 'new')
    before = old.read_bytes()
    directory, source = live, new
    if parent_segment:
        directory = live.parent / ('x' * 190) / '..' / live.name
        source = new.parent / ('x' * 190) / '..' / new.name
    result = publish.archive_and_publish(knowledge_folder=directory, generated_pdfs=[source], file_date='261013')
    archive = Path(result.org_folder)
    assert len(str(archive)) > 260 and archive.parent == live / '_이전판'
    assert not str(archive).startswith('\\\\?\\')
    assert Path('\\\\?\\' + str(archive), old.name).read_bytes() == before
    assert (live / new.name).read_bytes() == new.read_bytes()


@pytest.mark.skipif(os.name != 'nt', reason='Windows 파일 정보 핸들')
def test_windows_filter_tag_reopens_the_same_regular_file(tmp_path, monkeypatch):
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) a.pdf', 'old')
    expected = old.read_bytes()
    new = pdf(tmp_path / 'source' / '(사양서) b.pdf', 'new')
    native_handle = publish._windows_handle
    native_info = publish._windows_file_info
    opened = []

    def capture(path, access, share, *, follow_reparse=False):
        if path == old:
            opened.append(follow_reparse)
        return native_handle(path, access, share, follow_reparse=follow_reparse)

    def tagged(kernel, handle, kind, value):
        result = native_info(kernel, handle, kind, value)
        if kind == 9:
            result.tag = 0x80000017  # Model a non-redirecting WOF tag.
        return result

    monkeypatch.setattr(publish, '_windows_handle', capture)
    monkeypatch.setattr(publish, '_windows_file_info', tagged)
    result = publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013')
    assert opened == [False, True]
    assert (Path(result.org_folder) / old.name).read_bytes() == expected


@pytest.mark.parametrize('profile', ['', 'bellalun-1.0.12', 'bellalun-2.0.0'])
def test_profile_archive_boundary(tmp_path, monkeypatch, profile):
    from types import SimpleNamespace

    engine, _, collected = pipeline_fixture(tmp_path, monkeypatch)
    config = module('config')
    filename = f'srs-crawler-{profile}.yaml' if profile else 'srs-crawler.yaml'
    profile_file = Path(__file__).resolve().parents[1] / 'config' / filename
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config' / filename).write_bytes(profile_file.read_bytes())
    physical = tmp_path / 'integrated' / 'knowledge'
    physical.mkdir(parents=True)
    legacy = tmp_path / 'legacy' / 'knowledge'
    legacy.parent.mkdir()
    _junction(legacy, physical)
    settings = SimpleNamespace(root=tmp_path, get=lambda key, default: default,
                               secrets=SimpleNamespace(polarion_host='https://alm.example', polarion_token='synthetic'))
    monkeypatch.setattr(config, 'get_settings', lambda: settings)
    monkeypatch.setattr(config, 'load_product_config', lambda slug: SimpleNamespace(
        knowledge_source=SimpleNamespace(dir=str(legacy))))
    cfg = config.load_config(profile=profile)
    expected_output = tmp_path / 'output' / 'srs_crawler'
    assert cfg.base_dir == (expected_output / profile if profile else expected_output)
    # pytest's worktree path is longer than the fixed production root. Keep the PDF fixture below MAX_PATH.
    cfg.base_dir = tmp_path / 'out'

    first = engine.run(cfg)
    assert first['status'] == 'SUCCESS' and first['published']
    assert len(first['files']) == (1 if profile else 2)
    assert not (physical / '_이전판').exists()
    first_pdfs = {f['name']: (physical / f['name']).read_bytes() for f in first['files']}
    history = pdf(physical / '_이전판' / 'existing' / 'previous.pdf', 'kept')
    history_before = history.read_bytes()

    assert engine.run(cfg)['reused']
    assert len(collected) == len(cfg.projects)
    repeated = engine.run(cfg, force=True)
    assert repeated['status'] == 'SUCCESS' and repeated['published'] and not repeated['reused']
    assert len(collected) == 2 * len(cfg.projects)
    archive = Path(repeated['deployment']['org_folder'])
    assert archive.parent == physical / '_이전판'
    assert _tree(archive) == first_pdfs
    assert history.read_bytes() == history_before
    assert not (legacy.parent / 'ORG').exists() and not (physical.parent / 'ORG').exists()


def test_concurrent_publication_waits_until_previous_rollback_finishes(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 같은 지식 폴더의 다른 실행은 앞 실행의 완료·복구가 끝난 뒤 배포한다."""
    import threading
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261130).pdf', 'old')
    old_bytes = old.read_bytes()
    first = pdf(tmp_path / 'a' / '(사양서) Spec(261201).pdf', 'first run')
    second = pdf(tmp_path / 'b' / '(사양서) Spec(261201).pdf', 'second run')
    second_bytes = second.read_bytes()
    locks = tmp_path / 'locks'
    outcome = {}
    contended = threading.Event()
    try_lock = module('run_lock').RunLock._try_lock

    def observe_contention(lock):
        try:
            return try_lock(lock)
        except OSError:
            if threading.current_thread() is worker:
                contended.set()
            raise

    monkeypatch.setattr(module('run_lock').RunLock, '_try_lock', observe_contention)

    def other_run():
        try:
            outcome['result'] = publish.archive_and_publish(
                knowledge_folder=live, generated_pdfs=[second], file_date='261201',
                lock_timeout=30)
        except BaseException as exc:
            outcome['error'] = exc

    worker = threading.Thread(target=other_run)

    def fail_after_other_run_starts(result):
        worker.start()
        # 뒤 실행이 실제로 잠금에 막힌 것을 확인한 뒤에 복구를 시작한다.
        if not contended.wait(20):
            outcome['no_contention'] = True
        raise OSError('finalize failed')

    with pytest.raises(OSError, match='finalize failed'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[first], file_date='261201',
                                    finalize=fail_after_other_run_starts, lock_timeout=30)
    worker.join(60)
    assert 'no_contention' not in outcome
    assert 'error' not in outcome, outcome.get('error')
    assert outcome['result'].published == [second.name]
    assert (live / second.name).read_bytes() == second_bytes
    assert [p.read_bytes() for p in (live / '_이전판').rglob('*.pdf')] == [old_bytes]
    assert not old.exists()
    assert not any(p.name.startswith('.srs-publish-') for p in tmp_path.iterdir())


def test_publication_lock_timeout_leaves_knowledge_folder_untouched(tmp_path):
    """Validates: REQ-SYNC-003. 잠금을 기다리다 시간이 지나면 지식 폴더를 건드리지 않고 실패한다."""
    publish = module('publish')
    live = tmp_path / 'Knowledge'
    old = pdf(live / '(사양서) Spec(261130).pdf', 'old')
    first = pdf(tmp_path / 'a' / '(사양서) Spec(261201).pdf', 'first run')
    second = pdf(tmp_path / 'b' / '(사양서) Spec(261202).pdf', 'second run')
    locks = tmp_path / 'locks'
    seen = {}

    def nested_run(result):
        seen['tree'] = _tree(live)
        # Windows는 대소문자만 다른 경로도 같은 폴더이므로 같은 잠금을 쓴다.
        other_name = live.parent / ('knowledge' if os.name == 'nt' else 'Knowledge')
        with pytest.raises(publish.PublishLockTimeout, match='배포'):
            publish.archive_and_publish(knowledge_folder=other_name, generated_pdfs=[second], file_date='261202',
                                        lock_timeout=0.3)
        seen['after'] = _tree(live)

    publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[first], file_date='261201',
                                finalize=nested_run, lock_timeout=5)
    assert seen['after'] == seen['tree']
    assert not (live / second.name).exists() and not old.exists()
    # 잠금 파일은 지식 폴더와 그 부모에 남지 않는다.
    assert sorted(p.name for p in tmp_path.iterdir()) == ['Knowledge', 'a', 'b', 'locks']
    assert sorted(p.name for p in live.iterdir()) == ['(사양서) Spec(261201).pdf', '_이전판']


@pytest.mark.parametrize('pattern', ['../(사양서)*.pdf', r'..\(사양서)*.pdf', '_이전판/*.pdf',
                                     r'_이전판\*.pdf', '**/*.pdf', '**', 'C:*.pdf', '..', '.', ''])
def test_replace_pattern_must_name_files_directly_inside_knowledge_folder(tmp_path, pattern):
    """Validates: REQ-SYNC-003. 경로 구분자나 하위 폴더를 고르는 교체 패턴은 파일을 바꾸기 전에 거부한다."""
    publish = module('publish')
    live = tmp_path / 'knowledge'
    old = pdf(live / '(사양서) Spec(261130).pdf', 'old')
    history = pdf(live / '_이전판' / '(사양서) Kept.pdf', 'kept')
    outside = pdf(tmp_path / '(사양서) Outside.pdf', 'outside')
    before = _tree(tmp_path)
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    with pytest.raises(ValueError, match='교체 패턴'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201',
                                    replace_pattern=pattern)
    after = _tree(tmp_path)
    after.pop('source/' + new.name)
    assert after == before
    assert old.is_file() and history.is_file() and outside.is_file()
    assert not (tmp_path / 'locks').exists()


@pytest.mark.parametrize('filename', ['srs-crawler.yaml', 'srs-crawler-bellalun-1.0.12.yaml',
                                      'srs-crawler-bellalun-2.0.0.yaml', 'srs-crawler-vxportview.yaml'])
def test_configured_replace_patterns_are_valid(filename):
    import yaml
    publish = module('publish')
    raw = yaml.safe_load((Path(__file__).resolve().parents[1] / 'config' / filename).read_text(encoding='utf-8'))
    publish.validate_replace_pattern(raw.get('publish_pattern', '(사양서)*.pdf'))


def _profile_settings(tmp_path, monkeypatch, files):
    from types import SimpleNamespace
    config = module('config')
    (tmp_path / 'config').mkdir()
    for name, text in files.items():
        (tmp_path / 'config' / name).write_text(text, encoding='utf-8')
    settings = SimpleNamespace(root=tmp_path, get=lambda key, default: default,
                               secrets=SimpleNamespace(polarion_host='https://alm.example', polarion_token='synthetic'))
    monkeypatch.setattr(config, 'get_settings', lambda: settings)
    monkeypatch.setattr(config, 'load_product_config', lambda slug: SimpleNamespace(
        knowledge_source=SimpleNamespace(dir=str(tmp_path / 'knowledge'))))
    return config


def test_config_rejects_nested_replace_pattern(tmp_path, monkeypatch):
    config = _profile_settings(tmp_path, monkeypatch, {
        'srs-crawler-bad.yaml': 'projects:\n  - id: Demo\npublish_pattern: "_이전판/*.pdf"\n'})
    with pytest.raises(config.ConfigError, match='publish_pattern'):
        config.load_config(profile='bad')
    assert not (tmp_path / 'knowledge').exists()


def test_extended_path_threshold_counts_utf16_units(tmp_path):
    """Validates: REQ-SYNC-003. 보조 평면 문자는 Windows 경로 길이에서 두 칸으로 센다."""
    publish = module('publish')
    assert publish._windows_path_length('a' * 246 + '\U0001F600') == 248
    assert publish._windows_path_length('가' * 10) == 10
    # 'C:\\' 3칸 + 일반 문자 + 보조 평면 문자(UTF-16 2칸)로 정확히 247칸과 248칸을 만든다.
    below = 'C:\\' + 'k' * 240 + '\U0001F600' * 2
    at = 'C:\\' + 'k' * 239 + '\U0001F600' * 3
    assert publish._windows_path_length(below) == 247 and publish._windows_path_length(at) == 248
    assert len(at) == 245  # 코드 포인트로 세면 경계 아래다.
    if os.name != 'nt':
        return
    assert str(publish._filesystem_path(Path(at))).startswith('\\\\?\\')
    assert not str(publish._filesystem_path(Path(below))).startswith('\\\\?\\')


@pytest.mark.parametrize('occupant', ['file', 'empty'])
def test_rollback_preserves_swapped_archive_when_public_name_is_taken_again(tmp_path, monkeypatch, caplog, occupant):
    """Validates: REQ-SYNC-003. 바뀐 보관 폴더를 되돌릴 이름이 이미 차 있으면 덮어쓰지 않고 준비 폴더에 남긴다."""
    publish = module('publish')
    old = pdf(tmp_path / 'knowledge' / '(사양서) Spec.pdf', 'old')
    before = old.read_bytes()
    new = pdf(tmp_path / 'source' / old.name, 'new')
    foreign = pdf(tmp_path / 'foreign' / 'keep.pdf', 'foreign')
    kept = foreign.read_bytes()
    archive = None
    matches = publish._directory_matches
    move = publish._publish_directory

    def swap_after_identity_read(path, expected, **kwargs):
        owned = matches(path, expected, **kwargs)
        if path == archive and owned and not (tmp_path / 'displaced').exists():
            archive.rename(tmp_path / 'displaced')
            foreign.parent.rename(archive)
        return owned

    late = {}

    def occupy_before_restore(source, destination, parent_fd):
        if source.name == 'discarded-archive':
            if occupant == 'file':
                pdf(destination / 'late.pdf', 'late')
            else:
                destination.mkdir()
            late['id'] = publish._path_identity(destination)
        return move(source, destination, parent_fd)

    monkeypatch.setattr(publish, '_directory_matches', swap_after_identity_read)
    monkeypatch.setattr(publish, '_publish_directory', occupy_before_restore)

    def fail_completion(result):
        nonlocal archive
        archive = Path(result.org_folder)
        raise OSError('finalize failed')

    with caplog.at_level('WARNING', logger='srs_automation'), pytest.raises(OSError, match='finalize failed'):
        publish.archive_and_publish(knowledge_folder=old.parent, generated_pdfs=[new], file_date='261013',
                                    finalize=fail_completion)
    assert old.read_bytes() == before
    # 나중에 생긴 폴더는 비어 있어도 덮어쓰지 않고 그대로 둔다.
    assert publish._path_identity(archive) == late['id']
    assert [p.name for p in archive.iterdir()] == (['late.pdf'] if occupant == 'file' else [])
    preserved = list(tmp_path.glob('.srs-publish-*/discarded-archive/keep.pdf'))
    assert [p.read_bytes() for p in preserved] == [kept]
    assert '보존' in caplog.text


def test_publish_lock_key_does_not_fold_distinct_names(tmp_path):
    """Validates: REQ-SYNC-003. 잠금 기준은 Windows 대소문자만 무시하고 ß와 ss 같은 다른 이름은 구분한다."""
    publish = module('publish')
    locks = tmp_path / 'locks'
    sharp = publish._publish_lock_path(Path('C:/QA/Straße'), locks)
    double = publish._publish_lock_path(Path('C:/QA/Strasse'), locks)
    assert sharp != double
    upper = publish._publish_lock_path(Path('C:/QA/STRASSE'), locks)
    assert (upper == double) is (os.name == 'nt')


def test_run_lock_fails_fast_on_non_contention_error(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 잠금 경합이 아닌 오류는 기다리지 않고 원래 오류로 실패한다."""
    import errno
    import time
    locks = module('run_lock')
    if os.name == 'nt':
        import msvcrt as native
        name = 'locking'
    else:
        import fcntl as native
        name = 'flock'

    def broken(*args):
        raise OSError(errno.EIO, 'synthetic device error')

    monkeypatch.setattr(native, name, broken)
    lock = locks.RunLock(tmp_path / 'run.lock', timeout=5)
    started = time.monotonic()
    with pytest.raises(OSError) as info:
        lock.__enter__()
    assert info.value.errno == errno.EIO
    assert time.monotonic() - started < 1
    assert lock.handle is None


def test_run_lock_waits_on_contention_then_reports_lock_held(tmp_path):
    """Validates: REQ-SYNC-003. 다른 실행이 잡은 잠금은 정한 시간만 기다린 뒤 잠금 오류로 끝낸다."""
    import time
    locks = module('run_lock')
    path = tmp_path / 'run.lock'
    with locks.RunLock(path):
        started = time.monotonic()
        with pytest.raises(locks.LockHeldError):
            locks.RunLock(path, timeout=0.3).__enter__()
        assert time.monotonic() - started >= 0.25


def test_default_profile_uses_configured_publish_pattern(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 기본 프로필도 설정한 교체 패턴으로만 이전 사양서를 고른다."""
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    keep = pdf(cfg.knowledge_folder / '(사양서) Manual Keep(261130).pdf', 'keep')
    kept = keep.read_bytes()
    replaced = pdf(cfg.knowledge_folder / '(사양서) Spec(261130).pdf', 'old spec')
    cfg.publish_pattern = '(사양서) Spec(*).pdf'
    result = engine.run(cfg)
    assert result['status'] == 'SUCCESS'
    assert keep.read_bytes() == kept
    assert not replaced.exists()
    assert result['deployment']['retained'] == [replaced.name]


def test_default_profile_pattern_is_unchanged(tmp_path, monkeypatch):
    config = _profile_settings(tmp_path, monkeypatch, {
        'srs-crawler.yaml': (Path(__file__).resolve().parents[1] / 'config' / 'srs-crawler.yaml').read_text(
            encoding='utf-8')})
    assert config.load_config().publish_pattern == '(사양서)*.pdf'


class _FakeClock:
    def __init__(self, step):
        self.now = 100.0
        self.step = step

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += self.step if self.step is not None else seconds


def test_run_lock_does_not_acquire_after_deadline(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 마지막 대기 중에 기한이 지나면 잠금이 풀려도 잡지 않는다."""
    import errno
    from types import SimpleNamespace
    locks = module('run_lock')
    clock = _FakeClock(step=5.0)
    monkeypatch.setattr(locks, 'time', SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    attempts = []

    def freed_after_first(lock):
        attempts.append(clock.now)
        if len(attempts) == 1:
            raise OSError(errno.EAGAIN if os.name != 'nt' else errno.EACCES, 'held by another run')

    monkeypatch.setattr(locks.RunLock, '_try_lock', freed_after_first)
    lock = locks.RunLock(tmp_path / 'run.lock', timeout=1.0)
    with pytest.raises(locks.LockHeldError):
        lock.__enter__()
    assert attempts == [100.0]
    assert lock.handle is None


def test_run_lock_first_attempt_is_immediate(tmp_path, monkeypatch):
    from types import SimpleNamespace
    locks = module('run_lock')
    clock = _FakeClock(step=5.0)
    monkeypatch.setattr(locks, 'time', SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    lock = locks.RunLock(tmp_path / 'run.lock', timeout=0)
    with lock:
        assert lock.handle is not None
    assert clock.now == 100.0


def test_run_lock_closes_handle_on_interrupt(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 잠금을 기다리다 중단돼도 잠금 파일 핸들을 닫는다."""
    import errno
    from types import SimpleNamespace
    locks = module('run_lock')

    def interrupted(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(locks, 'time', SimpleNamespace(monotonic=lambda: 0.0, sleep=interrupted))

    def held(lock):
        raise OSError(errno.EAGAIN if os.name != 'nt' else errno.EACCES, 'held by another run')

    monkeypatch.setattr(locks.RunLock, '_try_lock', held)
    lock = locks.RunLock(tmp_path / 'run.lock', timeout=10)
    with pytest.raises(KeyboardInterrupt):
        lock.__enter__()
    assert lock.handle is None
    (tmp_path / 'run.lock').unlink()


def test_posix_lock_contention_excludes_eacces():
    """Validates: REQ-SYNC-003. POSIX flock은 EAGAIN만 경합으로 보고 EACCES는 바로 실패한다."""
    import errno
    locks = module('run_lock')
    posix = locks.contention_errors('posix')
    assert errno.EAGAIN in posix and errno.EWOULDBLOCK in posix and errno.EACCES not in posix
    assert locks.contention_errors('nt') == {errno.EACCES, errno.EDEADLK}


@pytest.mark.parametrize('timeout', [float('nan'), float('inf'), -1, True, False])
def test_run_lock_rejects_invalid_timeout(tmp_path, timeout):
    locks = module('run_lock')
    with pytest.raises(ValueError):
        locks.RunLock(tmp_path / 'run.lock', timeout=timeout).__enter__()
    assert not (tmp_path / 'run.lock').exists()

def _use_project_root(monkeypatch, project_lock_dir, root):
    from types import SimpleNamespace
    import app.core.config as core_config
    publish = module('publish')
    monkeypatch.setattr(publish, '_default_lock_dir', project_lock_dir)
    monkeypatch.setattr(core_config, 'get_settings', lambda: SimpleNamespace(root=root))
    return publish


def test_direct_and_pipeline_publication_use_the_same_lock_file(tmp_path, monkeypatch, project_lock_dir):
    """Validates: REQ-SYNC-003. 직접 호출과 수집 파이프라인이 프로젝트의 같은 잠금 파일을 쓴다."""
    publish = _use_project_root(monkeypatch, project_lock_dir, tmp_path / 'project')
    seen = []

    class Recording(publish.RunLock):
        def __init__(self, path, **kwargs):
            seen.append(path)
            super().__init__(path, **kwargs)

    monkeypatch.setattr(publish, 'RunLock', Recording)
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    first = pdf(tmp_path / 'a' / '(사양서) Spec(261201).pdf', 'first')
    publish.archive_and_publish(knowledge_folder=cfg.knowledge_folder, generated_pdfs=[first], file_date='261201')
    assert engine.run(cfg)['status'] == 'SUCCESS'
    assert len(seen) == 2 and seen[0] == seen[1]
    assert seen[0].parent == tmp_path / 'project' / 'output' / 'logs' / 'srs_crawler' / 'publish-locks'


def test_publication_has_no_lock_location_argument(tmp_path):
    publish = module('publish')
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    with pytest.raises(TypeError):
        publish.archive_and_publish(knowledge_folder=tmp_path / 'knowledge', generated_pdfs=[new],
                                    file_date='261201', lock_dir=tmp_path / 'elsewhere')
    assert not (tmp_path / 'knowledge').exists() and not (tmp_path / 'elsewhere').exists()


@pytest.mark.parametrize('place', ['inside', 'parent'])
def test_project_lock_inside_or_at_parent_of_knowledge_folder_is_rejected(tmp_path, monkeypatch,
                                                                          project_lock_dir, place):
    """Validates: REQ-SYNC-003. 프로젝트 잠금 위치가 지식 폴더 안이나 그 부모이면 파일을 만들기 전에 거부한다."""
    if place == 'inside':
        live = tmp_path / 'knowledge'
        root = live
    else:
        root = tmp_path / 'project'
        live = root / 'output' / 'logs' / 'srs_crawler' / 'publish-locks' / 'knowledge'
    publish = _use_project_root(monkeypatch, project_lock_dir, root)
    pdf(live / '(사양서) Spec(261130).pdf', 'old')
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    before = sorted(p.relative_to(tmp_path).as_posix() for p in live.parent.rglob('*'))
    with pytest.raises(ValueError, match='잠금 폴더'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201')
    assert sorted(p.relative_to(tmp_path).as_posix() for p in live.parent.rglob('*')) == before


@pytest.mark.parametrize('timeout', [True, '1', float('nan')])
def test_publication_rejects_invalid_lock_timeout_with_run_lock_error(tmp_path, timeout):
    publish = module('publish')
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    with pytest.raises(ValueError, match='잠금 대기 시간'):
        publish.archive_and_publish(knowledge_folder=tmp_path / 'knowledge', generated_pdfs=[new],
                                    file_date='261201', lock_timeout=timeout)
    assert not (tmp_path / 'locks').exists()


@pytest.mark.parametrize('timeout', [0.005, 0.01, 0.08])
def test_run_lock_retries_before_deadline_when_little_time_remains(tmp_path, monkeypatch, timeout):
    """Validates: REQ-SYNC-003. 남은 시간이 짧아도 기한을 넘겨 자지 않고 기한 전에 다시 시도한다."""
    import errno
    from types import SimpleNamespace
    locks = module('run_lock')
    clock = _FakeClock(step=None)
    monkeypatch.setattr(locks, 'time', SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    attempts = []

    def freed_after_first(lock):
        attempts.append(clock.now)
        if len(attempts) == 1:
            raise OSError(errno.EAGAIN if os.name != 'nt' else errno.EACCES, 'held by another run')

    monkeypatch.setattr(locks.RunLock, '_try_lock', freed_after_first)
    with locks.RunLock(tmp_path / 'run.lock', timeout=timeout):
        pass
    assert len(attempts) == 2 and attempts[1] < 100.0 + timeout


def test_run_lock_never_sleeps_past_deadline(tmp_path, monkeypatch):
    import errno
    from types import SimpleNamespace
    locks = module('run_lock')
    clock = _FakeClock(step=None)
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock.sleep(seconds)

    monkeypatch.setattr(locks, 'time', SimpleNamespace(monotonic=clock.monotonic, sleep=sleep))
    attempts = []

    def always_held(lock):
        attempts.append(clock.now)
        raise OSError(errno.EAGAIN if os.name != 'nt' else errno.EACCES, 'held by another run')

    monkeypatch.setattr(locks.RunLock, '_try_lock', always_held)
    with pytest.raises(locks.LockHeldError):
        locks.RunLock(tmp_path / 'run.lock', timeout=0.005).__enter__()
    assert all(t < 100.005 for t in attempts) and len(attempts) >= 2
    assert sum(slept) < 0.005


@pytest.mark.parametrize('case', ['timeout', 'lock-inside'])
def test_rejected_publication_does_not_create_missing_knowledge_folder(tmp_path, monkeypatch, project_lock_dir, case):
    """Validates: REQ-SYNC-003. 잠금 대기 시간이나 잠금 위치로 거부되면 없던 지식 폴더를 만들지 않는다."""
    live = tmp_path / 'new' / 'knowledge'
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    if case == 'timeout':
        publish = module('publish')
        options = {'lock_timeout': float('nan')}
    else:
        publish = _use_project_root(monkeypatch, project_lock_dir, live)
        options = {}
    with pytest.raises(ValueError):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201', **options)
    assert not (tmp_path / 'new').exists() and not (tmp_path / 'locks').exists()


def test_long_lock_file_path_uses_extended_prefix(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. Windows 긴 경로의 잠금 파일도 긴 경로 접두사로 연다."""
    publish = module('publish')
    lock_dir = tmp_path / ('L' * (250 - len(str(tmp_path))))
    monkeypatch.setattr(publish, '_default_lock_dir', lambda: lock_dir)
    seen = []

    class Recording(publish.RunLock):
        def __init__(self, path, **kwargs):
            seen.append(path)
            super().__init__(path, **kwargs)

    monkeypatch.setattr(publish, 'RunLock', Recording)
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    publish.archive_and_publish(knowledge_folder=tmp_path / 'knowledge', generated_pdfs=[new], file_date='261201')
    assert len(seen) == 1 and seen[0].parent.is_dir()
    if os.name == 'nt':
        assert str(seen[0]).startswith('\\\\?\\')


def test_knowledge_folder_retargeted_while_waiting_for_lock_is_not_published(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 잠금을 기다리는 동안 실물 폴더가 다른 곳을 가리키게 되면 배포하지 않는다."""
    from contextlib import contextmanager
    publish = module('publish')
    physical = tmp_path / 'physical'
    old = pdf(physical / '(사양서) Spec(261130).pdf', 'old')
    other = tmp_path / 'other'
    other.mkdir()
    legacy = tmp_path / 'legacy'
    _junction(legacy, physical)
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    lock = publish._publish_lock

    @contextmanager
    def retarget_after_lock(folder, timeout):
        with lock(folder, timeout):
            physical.rename(tmp_path / 'physical-moved')
            _junction(physical, other)
            yield

    monkeypatch.setattr(publish, '_publish_lock', retarget_after_lock)
    with pytest.raises(OSError, match='바뀌었습니다'):
        publish.archive_and_publish(knowledge_folder=legacy, generated_pdfs=[new], file_date='261201')
    assert not list(other.iterdir())
    assert sorted(p.name for p in (tmp_path / 'physical-moved').iterdir()) == [old.name]


def test_missing_knowledge_folder_is_not_created_when_parent_is_retargeted_while_waiting(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 없던 지식 폴더의 상위가 대기 중 다른 곳을 가리키게 되면 어디에도 폴더를 만들지 않는다."""
    from contextlib import contextmanager
    publish = module('publish')
    parent = tmp_path / 'parent'
    parent.mkdir()
    other = tmp_path / 'other'
    other.mkdir()
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    lock = publish._publish_lock

    @contextmanager
    def retarget_after_lock(folder, timeout):
        with lock(folder, timeout):
            parent.rename(tmp_path / 'parent-moved')
            _junction(parent, other)
            yield

    monkeypatch.setattr(publish, '_publish_lock', retarget_after_lock)
    with pytest.raises(OSError, match='바뀌었습니다'):
        publish.archive_and_publish(knowledge_folder=parent / 'knowledge', generated_pdfs=[new], file_date='261201')
    assert not list(other.iterdir())
    assert not list((tmp_path / 'parent-moved').iterdir())


@pytest.mark.parametrize('timeout, accepted', [(300, True), (300.1, False)])
def test_publication_wait_is_capped_at_five_minutes(tmp_path, timeout, accepted):
    publish = module('publish')
    live = tmp_path / 'new' / 'knowledge'
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    if accepted:
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201',
                                    lock_timeout=timeout)
        assert (live / new.name).is_file()
        return
    with pytest.raises(ValueError, match='잠금 대기 시간'):
        publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201',
                                    lock_timeout=timeout)
    assert not (tmp_path / 'new').exists() and not (tmp_path / 'locks').exists()


def test_lock_timeout_for_missing_knowledge_folder_creates_nothing(tmp_path):
    """Validates: REQ-SYNC-003. 없는 지식 폴더의 잠금을 다른 실행이 잡고 있으면 폴더를 만들지 않고 실패한다."""
    publish = module('publish')
    live = tmp_path / 'new' / 'deeper' / 'knowledge'
    new = pdf(tmp_path / 'source' / '(사양서) Spec(261201).pdf', 'new')
    requested = publish._external_path(publish._filesystem_path(live).resolve())
    held = module('run_lock').RunLock(publish._publish_lock_path(requested, tmp_path / 'locks'))
    with held:
        with pytest.raises(publish.PublishLockTimeout):
            publish.archive_and_publish(knowledge_folder=live, generated_pdfs=[new], file_date='261201',
                                        lock_timeout=0.2)
    assert not (tmp_path / 'new').exists()


def test_profile_knowledge_folder_overrides_product_config(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. VXPortView 프로필은 제품 설정 없이 지식 폴더를 직접 정하고 출력 경로를 따로 쓴다."""
    import yaml
    real = (Path(__file__).resolve().parents[1] / 'config' / 'srs-crawler-vxportview.yaml').read_text(encoding='utf-8')
    raw = yaml.safe_load(real)
    assert raw['projects'][0]['query'] == 'type:srs AND NOT HAS_VALUE:resolution'
    folder = tmp_path / 'vxportview-knowledge'
    raw['knowledge_folder'] = str(folder)
    config = _profile_settings(tmp_path, monkeypatch, {
        'srs-crawler-vxportview.yaml': yaml.safe_dump(raw, allow_unicode=True)})
    called = []
    monkeypatch.setattr(config, 'load_product_config', lambda slug: called.append(slug))
    cfg = config.load_config(profile='vxportview')
    assert called == []
    assert cfg.knowledge_folder == folder
    assert cfg.base_dir == tmp_path / 'output' / 'srs_crawler' / 'vxportview'
    assert cfg.snapshots_dir == tmp_path / 'data' / 'srs_crawler' / 'vxportview' / 'snapshots'
    assert [p.id for p in cfg.projects] == ['VXPortView']


def test_profile_knowledge_folder_must_be_absolute(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 상대 경로 지식 폴더는 설정 오류로 끝낸다."""
    config = _profile_settings(tmp_path, monkeypatch, {
        'srs-crawler-rel.yaml': 'projects:\n  - id: Demo\nknowledge_folder: "relative/folder"\n'})
    with pytest.raises(config.ConfigError, match='knowledge_folder'):
        config.load_config(profile='rel')


def test_vxportview_pattern_keeps_onenote_spec(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. VXPortView ALM 판 배포는 이전 ALM 판만 교체하고 OneNote 판은 그대로 둔다."""
    import yaml
    raw = yaml.safe_load((Path(__file__).resolve().parents[1] / 'config' / 'srs-crawler-vxportview.yaml')
                         .read_text(encoding='utf-8'))
    engine, cfg, _ = pipeline_fixture(tmp_path, monkeypatch)
    onenote = pdf(cfg.knowledge_folder / '(사양서) VXPortView SRS(261208).pdf', 'onenote')
    kept = onenote.read_bytes()
    old_alm = pdf(cfg.knowledge_folder / '(사양서) VXPortView ALM 사양서(261208).pdf', 'old alm')
    cfg.publish_pattern = raw['publish_pattern']
    result = engine.run(cfg)
    assert result['status'] == 'SUCCESS'
    assert onenote.read_bytes() == kept
    assert not old_alm.exists()
    assert result['deployment']['retained'] == [old_alm.name]


# ---- VXPortView 사양서 세트: PDF + Markdown + srs-export.json (REQ-SYNC-003, TEST-SYNC-003) ----

def _rec(old_id, title, html, vp):
    return {'uid': 'Other/' + vp, 'id': vp, 'project_id': 'Other', 'module_key': old_id.split()[-1].split('-')[0],
            'old_id': old_id, 'title': title, 'content_html': html}


def test_markdown_uses_srs_headings_and_is_deterministic():
    """Validates: REQ-SYNC-003. 제목 규격·취소선·표·이미지 대체 문구를 쓰고 입력 순서와 상관없이 같은 바이트다."""
    md = module('markdown_export')
    records = [
        _rec('SRS 30-50', '열기', '<b>요약</b><ul><li>A<br/></li><ul><li>하위</li></ul></ul>'
             '<span style="text-decoration: line-through;">삭제됨</span>'
             '<table><tr><th>값</th><th>뜻</th></tr><tr><td>1</td><td>예|아니오</td></tr></table>'
             '<img src="file:///C:/x/.runs/abc/1-20-10_icon.png"/>', 'VP-100'),
        _rec('SRS 10-10', '환경', '<p>본문</p>', 'VP-80'),
    ]
    first = md.render_markdown(records, title='VXPortView ALM 사양서', scope='범위')
    assert first == md.render_markdown(list(reversed(records)), title='VXPortView ALM 사양서', scope='범위')
    assert first.index('## SRS 10') < first.index('### SRS 10-10 환경 (VP-80)') < first.index('## SRS 30')
    assert '### SRS 30-50 열기 (VP-100)' in first
    assert '- A\n  - 하위' in first and '~~삭제됨~~' in first and '| 1 | 예\\|아니오 |' in first
    assert '[이미지: 1-20-10_icon.png]' in first and '.runs' not in first and 'file:' not in first
    md.validate_markdown(first)


def test_markdown_rejects_section_without_text():
    """Validates: REQ-SYNC-003. 본문 글이 하나도 없는 ## 절은 배포하지 않는다."""
    md = module('markdown_export')
    text = md.render_markdown([_rec('SRS 10-10', '빈 절', '', 'VP-80')], title='제목')
    with pytest.raises(ValueError, match='본문 없는'):
        md.validate_markdown(text)


def _export_fixture(tmp_path, monkeypatch, html='<p>본문</p>'):
    engine, cfg, roots = pipeline_fixture(tmp_path, monkeypatch)
    from types import SimpleNamespace
    cfg.projects = [SimpleNamespace(id='Other')]
    cfg.vxvue_groups, cfg.vxvue_project_id = [], ''
    cfg.single_file_projects = [SimpleNamespace(project_id='Other', file_key='other', display_name='VXPortView ALM 사양서')]
    cfg.publish_pattern = '(사양서) VXPortView ALM 사양서(*).pdf'
    cfg.collection_scope = '범위'
    cfg.raw = {'export_markdown': True, 'reuse_after': '04:00'}
    state = {'html': html}

    def collect(client, project, config, image_root, stats):
        stats.total_items = stats.expected_total = 1
        return [_rec('SRS 10-10', '환경', state['html'], 'VP-80')]

    monkeypatch.setattr(engine, 'collect_project', collect)
    return engine, cfg, state


def _at(monkeypatch, engine, stamp):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    monkeypatch.setattr(engine, '_now', lambda: datetime.fromisoformat(stamp).replace(tzinfo=ZoneInfo('Asia/Seoul')))


def _names(folder):
    return sorted(p.name for p in folder.iterdir() if p.is_file())


def test_export_set_is_published_together_and_previous_set_is_archived(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. PDF·Markdown·srs-export.json이 한 번에 놓이고 이전 세트 셋이 함께 보관되며 다른 파일은 그대로다."""
    import hashlib
    engine, cfg, state = _export_fixture(tmp_path, monkeypatch)
    onenote = pdf(cfg.knowledge_folder / '(사양서) VXPortView SRS(261208).pdf', 'onenote')
    kept = onenote.read_bytes()
    _at(monkeypatch, engine, '2026-12-09T05:00:00')
    first = engine.run(cfg)
    assert first['status'] == 'SUCCESS' and not first.get('unchanged')
    stem = '(사양서) VXPortView ALM 사양서(261209)'
    assert _names(cfg.knowledge_folder) == sorted([stem + '.pdf', stem + '.md', 'srs-export.json', onenote.name])
    record = json.loads((cfg.knowledge_folder / 'srs-export.json').read_text(encoding='utf-8'))
    md_file = cfg.knowledge_folder / (stem + '.md')
    assert record['edition'] == '2026-12-09' and record['srs_count'] == 1 and set(record['sha256']) == {stem + '.md', stem + '.pdf'}
    assert record['sha256'][md_file.name] == hashlib.sha256(md_file.read_bytes()).hexdigest()
    state['html'] = '<p>바뀐 본문</p>'
    _at(monkeypatch, engine, '2026-12-10T05:00:00')
    second = engine.run(cfg)
    new = '(사양서) VXPortView ALM 사양서(261210)'
    assert _names(cfg.knowledge_folder) == sorted([new + '.pdf', new + '.md', 'srs-export.json', onenote.name])
    assert onenote.read_bytes() == kept
    archived = list((cfg.knowledge_folder / '_이전판').iterdir())
    assert len(archived) == 1 and _names(archived[0]) == sorted([stem + '.pdf', stem + '.md', 'srs-export.json'])
    assert second['companions'] and {c['name'] for c in second['companions']} == {new + '.md', 'srs-export.json'}


def test_export_set_unchanged_spec_keeps_files_and_archive(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 사양이 같으면 세트와 _이전판을 바꾸지 않고 unchanged로 기록한다."""
    engine, cfg, state = _export_fixture(tmp_path, monkeypatch)
    _at(monkeypatch, engine, '2026-12-09T05:00:00')
    engine.run(cfg)
    before = {p.name: p.read_bytes() for p in cfg.knowledge_folder.iterdir() if p.is_file()}
    _at(monkeypatch, engine, '2026-12-10T05:00:00')
    again = engine.run(cfg)
    assert again['status'] == 'SUCCESS' and again['unchanged'] is True and again['published'] is True
    assert before == {p.name: p.read_bytes() for p in cfg.knowledge_folder.iterdir() if p.is_file()}
    assert not (cfg.knowledge_folder / '_이전판').exists()
    assert json.loads((cfg.base_dir / '2026-12-10' / 'manifest.json').read_text(encoding='utf-8'))['unchanged'] is True


def test_export_set_failure_restores_all_three_files(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 최종 검사가 실패하면 PDF·Markdown·srs-export.json이 모두 이전 세트로 돌아온다."""
    engine, cfg, state = _export_fixture(tmp_path, monkeypatch)
    _at(monkeypatch, engine, '2026-12-09T05:00:00')
    engine.run(cfg)
    before = {p.name: p.read_bytes() for p in cfg.knowledge_folder.iterdir() if p.is_file()}
    state['html'] = '<p>바뀐 본문</p>'
    _at(monkeypatch, engine, '2026-12-10T05:00:00')
    publish = module('publish')
    real = publish._describe
    def broken(path, **kwargs):
        if path.suffix == '.md' and path.parent == cfg.knowledge_folder and '261210' in path.name:
            return {'name': path.name, 'size': 0, 'sha256': 'x'}
        return real(path, **kwargs)
    monkeypatch.setattr(publish, '_describe', broken)
    with pytest.raises(RuntimeError):
        engine.run(cfg)
    assert before == {p.name: p.read_bytes() for p in cfg.knowledge_folder.iterdir() if p.is_file()}
    assert not (cfg.knowledge_folder / '_이전판').exists()


def test_export_completion_is_reused_only_for_complete_fresh_sets(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 04:00 이전 완료본과 Markdown 없는 완료본은 다시 수집하고, 04:00 이후 완전한 완료본은 재사용한다."""
    engine, cfg, state = _export_fixture(tmp_path, monkeypatch)
    _at(monkeypatch, engine, '2026-12-09T03:05:00')
    early = engine.run(cfg)
    _at(monkeypatch, engine, '2026-12-09T03:30:00')
    assert engine.run(cfg)['reused'] is True            # 04:00 전에는 같은 날 완료본을 쓴다
    _at(monkeypatch, engine, '2026-12-09T04:01:00')
    after_slot = engine.run(cfg)
    assert after_slot['reused'] is False and after_slot['run_id'] != early['run_id']   # 03:05 수집본은 04:00 몫이 아니다
    _at(monkeypatch, engine, '2026-12-09T10:05:00')
    assert engine.run(cfg)['reused'] is True            # 04:00 뒤 완료본은 재사용
    manifest = cfg.base_dir / '2026-12-09' / 'manifest.json'
    data = json.loads(manifest.read_text(encoding='utf-8'))
    data.pop('companions')
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    assert engine.run(cfg)['reused'] is False           # Markdown 세트가 기록에 없으면 다시 수집


def test_export_rejects_section_without_text_and_publishes_nothing(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. 본문 없는 절이 있으면 배포하지 않고 실패한다."""
    engine, cfg, _ = _export_fixture(tmp_path, monkeypatch, html='')
    _at(monkeypatch, engine, '2026-12-09T05:00:00')
    with pytest.raises(ValueError, match='본문 없는'):
        engine.run(cfg)
    assert not cfg.knowledge_folder.exists() or not list(cfg.knowledge_folder.iterdir())


def test_vxportview_profile_exports_markdown_set():
    """Validates: REQ-SYNC-003. VXPortView 프로필만 세트를 켜고 04:00 기준을 둔다."""
    import yaml
    config = Path(__file__).resolve().parents[1] / 'config'
    raw = yaml.safe_load((config / 'srs-crawler-vxportview.yaml').read_text(encoding='utf-8'))
    assert raw['export_markdown'] is True and raw['reuse_after'] == '04:00'
    for name in ('srs-crawler.yaml', 'srs-crawler-bellalun-1.0.12.yaml', 'srs-crawler-bellalun-2.0.0.yaml'):
        assert not yaml.safe_load((config / name).read_text(encoding='utf-8')).get('export_markdown')


def test_export_force_and_extra_pdf_and_image_change_rewrite_set(tmp_path, monkeypatch):
    """Validates: REQ-SYNC-003. --force, 같은 이름 규칙의 구판 PDF, 같은 이름으로 바뀐 그림은 사양 동일로 보지 않는다."""
    md = module('markdown_export')
    img = tmp_path / 'a.png'
    img.write_bytes(b'one')
    html = f'<img src="{img.as_uri()}"/>'
    first = md.html_to_markdown(html)
    img.write_bytes(b'two')
    assert first != md.html_to_markdown(html) and '[이미지: a.png · ' in first
    engine, cfg, state = _export_fixture(tmp_path, monkeypatch)
    _at(monkeypatch, engine, '2026-12-09T05:00:00')
    engine.run(cfg)
    _at(monkeypatch, engine, '2026-12-10T05:00:00')
    assert engine.run(cfg, force=True).get('unchanged') is None
    extra = pdf(cfg.knowledge_folder / '(사양서) VXPortView ALM 사양서(261201).pdf', 'stale')
    _at(monkeypatch, engine, '2026-12-11T05:00:00')
    third = engine.run(cfg)
    assert third.get('unchanged') is None and not extra.exists()


def test_markdown_skips_comments_and_separates_blocks_in_cells():
    """Validates: REQ-SYNC-003. 주석은 본문이 아니고 표 칸 안의 문단은 붙지 않으며 링크 주소를 남긴다."""
    md = module('markdown_export')
    text = md.html_to_markdown('<p>앞<!-- 편집 메모 --></p><table><tr><td><p>사용</p><p>금지</p></td></tr></table>'
                               '<p><a href="https://alm.example/x">참조</a></p>')
    assert '편집 메모' not in text and '사용 금지' in text and '[참조](https://alm.example/x)' in text


def test_publish_rejects_non_pdf_in_pdf_list(tmp_path):
    """Validates: REQ-SYNC-003. generated_pdfs에는 PDF만 받고 Markdown은 companions로만 받는다."""
    publish = module('publish')
    note = tmp_path / 'x.md'
    note.write_text('x', encoding='utf-8')
    with pytest.raises(ValueError, match='PDF만'):
        publish.archive_and_publish(knowledge_folder=tmp_path / 'k', generated_pdfs=[note], file_date='261209')
