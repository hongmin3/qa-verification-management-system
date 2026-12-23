"""기존 Redmine 이슈 수정 도구 시험. 가짜 Redmine만 쓴다. Validates: REQ-VXVUECHATBOT-030"""
import copy
import http.client
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'vxvue_issue_tools'))

import update_redmine_issue as upd  # noqa: E402

NOTE = '차기 버전에서 검토가 필요하여 보류 처리하겠습니다.\n\n1. 로그에서 현상을 확인함'


def issue(number, status=15, **fields):
    values = {4: 'C', 18: '', 22: ''} | {int(k[2:]): v for k, v in fields.items()}
    return {'id': number, 'project': {'id': 61}, 'status': {'id': status, 'name': '수정안함'}, 'subject': '제목', 'description': '본문',
            'updated_on': '2026-12-22T07:00:00Z', 'journals': [{'id': 1, 'notes': ''}],
            'custom_fields': [{'id': k, 'name': f'항목{k}', 'value': v} for k, v in values.items()]}


class FakeRedmine:
    def __init__(self, *issues, ignore_status=False, drop_reply=None, save=True, blind=False, reject=(), touch=None, late=0, status=204, spoil=None):
        self.issues = {i['id']: i for i in issues}
        self.ignore_status, self.drop_reply, self.reject, self.touch = ignore_status, drop_reply, reject, touch
        self.save, self.blind, self.late, self.status, self.spoil = save, blind, late, status, spoil
        self.old = None
        self.puts, self.writes = [], 0

    def call(self, method, path, body=None, params=None):
        number = int(path.split('/')[2].split('.')[0])
        if method == 'GET':
            if self.blind and self.puts:
                raise http.client.IncompleteRead(b'')
            if self.puts and self.late:  # 늦은 저장: 처음 몇 번은 쓰기 전 내용이 보인다.
                self.late -= 1
                return 200, {'issue': copy.deepcopy(self.old)}
            return (200, {'issue': copy.deepcopy(self.issues[number])}) if number in self.issues else (404, {})
        self.writes += 1
        self.puts.append(number)
        if number in self.reject:
            return 422, {'error': '거부'}
        self.old = copy.deepcopy(self.issues[number])
        if not self.save:
            if self.drop_reply:
                raise self.drop_reply
            return self.status, {'error': '시간 초과'}
        target, new = self.issues[number], body['issue']
        if 'status_id' in new and not self.ignore_status:
            target['status'] = {'id': new['status_id'], 'name': '-'}
        for f in new.get('custom_fields', []):
            next(x for x in target['custom_fields'] if x['id'] == f['id'])['value'] = f['value']
        target['journals'].append({'id': len(target['journals']) + 1, 'notes': new.get('notes', '').replace('\n', '\r\n')})
        target['updated_on'] = '2026-12-23T01:00:00Z'
        if self.touch:  # 앞 이슈를 처리하는 사이 다른 사람이 고친 이슈
            self.issues[self.touch]['updated_on'] = '2026-12-23T02:00:00Z'
        if self.spoil:
            self.spoil(target)
        if self.drop_reply:
            raise self.drop_reply
        return self.status, {}


HOLD = {'status_id': 6, 'custom_fields': [{'id': 4, 'value': 'D'}], 'notes': NOTE}


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(upd, 'api_key', lambda: 'test-key')
    waits = []
    monkeypatch.setattr(upd.time, 'sleep', waits.append)

    def go(server, items, *extra):
        monkeypatch.setattr(upd, 'Redmine', lambda *a: server)
        plan = tmp_path / 'plan.json'
        plan.write_text(json.dumps({'issues': items}, ensure_ascii=False), encoding='utf-8')
        code = upd.main([str(plan), '--out', str(tmp_path / 'o'), *extra])
        return code, json.loads((tmp_path / 'o' / 'result.json').read_text(encoding='utf-8'))
    go.waits = waits
    return go


def approved(run, server, items):
    code, report = run(server, items)
    assert code == 0, report
    return run(server, items, '--execute', '--approved-sha', report['plan_sha256'])


def test_dry_run_shows_changes_and_never_writes(run, tmp_path):
    server = FakeRedmine(issue(10))
    code, report = run(server, [{'issue_id': 10, **HOLD}])
    assert (code, server.puts, report['writes']) == (0, [], 0)
    assert report['issues'][0]['changes'] == ['상태: 수정안함(15) → 보류(6)', '항목4(cf 4): C → D']
    shown = (tmp_path / 'o' / 'result.md').read_text(encoding='utf-8')
    assert NOTE in shown and report['plan_sha256'] in shown and 'test-key' not in shown


def test_execute_writes_once_and_verifies(run):
    server = FakeRedmine(issue(10), issue(11))
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])
    assert (code, server.puts) == (0, [10, 11])
    assert all(all(row['verify'].values()) for row in report['issues'])


def test_execute_refuses_unapproved_or_changed_issue(run):
    server = FakeRedmine(issue(10))
    items = [{'issue_id': 10, **HOLD}]
    assert run(server, items, '--execute')[0] == 3
    sha = run(server, items)[1]['plan_sha256']
    server.issues[10]['updated_on'] = '2026-12-22T08:00:00Z'
    assert run(server, items, '--execute', '--approved-sha', sha)[0] == 3
    sha = run(server, items)[1]['plan_sha256']
    assert run(server, [{'issue_id': 10, **HOLD, 'notes': NOTE + ' 추가'}], '--execute', '--approved-sha', sha)[0] == 3
    assert server.puts == []


@pytest.mark.parametrize('item, current, message', [
    ({'status_id': 5, 'notes': NOTE}, {}, 'Close 사유·Close Version 값이 필요'),
    ({'status_id': 5, 'custom_fields': [{'id': 18, 'value': 'Fixed'}]}, {}, 'Close Version 값이 필요'),
    ({'status_id': 5, 'custom_fields': [{'id': 18, 'value': 'Fixed'}, {'id': 22, 'value': '  '}]}, {}, 'Close Version 값이 필요'),
    ({'status_id': 6, 'notes': NOTE}, {'cf18': 'Fixed'}, '비워야'),
    ({'status_id': 6, 'notes': NOTE}, {'cf22': '2806'}, '비워야'),
    ({'custom_fields': [{'id': 4, 'value': 0}]}, {}, '문자열'),
    ({'custom_fields': [{'id': 99, 'value': 'x'}]}, {}, '없는 항목'),
    ({'custom_fields': [{'id': 4, 'value': 'C'}]}, {}, '바뀌는 값과 댓글이 없습니다'),
    ({'notes': 'token: abcdefgh1234'}, {}, '민감정보'),
    ({'subject': '새 제목'}, {}, '바꿀 수 없는 항목: subject'),
])
def test_invalid_plans_are_refused(run, item, current, message):
    server = FakeRedmine(issue(10, **current))
    code, report = run(server, [{'issue_id': 10, **item}])
    assert code == 1 and message in ' '.join(report['errors']) and server.puts == []


def test_closing_an_issue_without_close_fields_is_refused(run):
    server = FakeRedmine(issue(10))
    server.issues[10]['custom_fields'] = []
    assert run(server, [{'issue_id': 10, 'status_id': 5, 'notes': NOTE}])[0] == 1


def test_inquiry_project_closes_with_version_only(run):
    server = FakeRedmine(issue(10))
    server.issues[10]['project'] = {'id': 107}
    server.issues[10]['custom_fields'] = [{'id': 22, 'name': 'Close Version', 'value': ''}]
    assert run(server, [{'issue_id': 10, 'status_id': 5, 'notes': NOTE}])[0] == 1
    assert run(server, [{'issue_id': 10, 'status_id': 5, 'custom_fields': [{'id': 22, 'value': '2639'}]}])[0] == 0


def test_refused_secret_is_not_saved_and_gets_no_hash(run, tmp_path):
    code, report = run(FakeRedmine(issue(10)), [{'issue_id': 10, 'notes': 'token: abcdefgh1234'}])
    assert code == 1 and report['plan_sha256'] is None
    assert not any('abcdefgh1234' in p.read_text(encoding='utf-8') for p in (tmp_path / 'o').iterdir())


def test_one_refused_issue_clears_the_whole_plan(run, tmp_path):
    items = [{'issue_id': 10, **HOLD}, {'issue_id': 11, 'custom_fields': [{'id': 4, 'value': '첫 줄\ntoken: abcdefgh1234'}]}]
    assert run(FakeRedmine(issue(10), issue(11)), items)[0] == 1
    saved = ''.join(p.read_text(encoding='utf-8') for p in (tmp_path / 'o').iterdir())
    assert 'abcdefgh1234' not in saved and '차기 버전에서' not in saved
    assert run(FakeRedmine(issue(10)), items[:1] + [{'issue_id': 404, **HOLD}])[1]['issues'][0]['notes'] == ''


def test_closing_needs_version_everywhere_and_reason_except_inquiries(run):
    for project, fields in ((61, [18]), (61, [22]), (107, [18])):
        server = FakeRedmine(issue(10))
        server.issues[10].update(project={'id': project}, custom_fields=[{'id': k, 'name': str(k), 'value': 'x'} for k in fields])
        assert run(server, [{'issue_id': 10, 'status_id': 5}])[0] == 1, (project, fields)


def test_note_on_an_already_closed_issue_is_allowed(run):
    assert run(FakeRedmine(issue(10, status=5)), [{'issue_id': 10, 'notes': NOTE}])[0] == 0


def test_blank_and_list_values_are_sent_as_checked(run):
    assert upd.payload_of({'custom_fields': [{'id': 18, 'value': '  '}]})['custom_fields'] == [{'id': 18, 'value': ''}]
    assert upd.same([''], []) and upd.same(['b', 'a'], ['a', 'b'])
    code, report = run(FakeRedmine(issue(10)), [{'issue_id': 10, 'custom_fields': [{'id': 4, 'value': ['D']}]}])
    assert code == 1 and '값 형식' in report['errors'][0]


@pytest.mark.parametrize('spoil', [
    lambda i: i['custom_fields'].pop(),  # 빈 항목이 사라짐
    lambda i: i['custom_fields'].append({'id': 99, 'value': 'x'}),
    lambda i: i['custom_fields'][1].update(value='Fixed'),
    lambda i: i.update(description='다른 본문'),
])
def test_unplanned_change_after_write_stops_the_batch(run, spoil):
    server = FakeRedmine(issue(10), issue(11), spoil=spoil)
    assert approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])[0] == 7
    assert server.puts == [10]


@pytest.mark.parametrize('reply', [{'drop_reply': TimeoutError()}, {'status': 504}])
def test_late_save_is_found_by_rereading(run, reply):
    server = FakeRedmine(issue(10), late=2, **reply)
    code, _ = approved(run, server, [{'issue_id': 10, **HOLD}])
    assert (code, server.puts, run.waits) == (0, [10], [2, 5])


def test_hash_is_bound_to_the_server(run):
    server, items = FakeRedmine(issue(10)), [{'issue_id': 10, **HOLD}]
    sha = run(server, items, '--base-url', 'http://test.invalid')[1]['plan_sha256']
    assert run(server, items, '--execute', '--approved-sha', sha)[0] == 3


def test_multiline_field_saved_with_crlf_is_the_same_value():
    assert upd.same('a\nb', 'a\r\nb') and not upd.same('a', 'b')


def test_same_note_and_other_project_are_refused(run):
    server = FakeRedmine(issue(10))
    server.issues[10]['journals'].append({'id': 2, 'notes': NOTE.replace('\n', '\r\n')})
    assert '같은 댓글' in run(server, [{'issue_id': 10, 'notes': NOTE}])[1]['errors'][0]
    server.issues[10].update(project={'id': 9999}, journals=[])
    assert '허용 프로젝트' in run(server, [{'issue_id': 10, 'notes': NOTE}])[1]['errors'][0]


def test_ignored_status_change_is_reported_and_stops(run):
    server = FakeRedmine(issue(10), issue(11), ignore_status=True)
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])
    assert (code, server.puts, report['issues'][0]['verify']['상태']) == (7, [10], False)


@pytest.mark.parametrize('error', [TimeoutError(), http.client.IncompleteRead(b''), ValueError()])
def test_lost_reply_is_checked_by_reading_not_resending(run, error):
    server = FakeRedmine(issue(10), drop_reply=error)
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}])
    assert (code, server.puts) == (0, [10]) and '응답 없음' in report['issues'][0]['result']


@pytest.mark.parametrize('reply', [{'drop_reply': TimeoutError()}, {'status': 502}])
def test_unsaved_write_without_reply_is_reported_as_unknown(run, reply):
    server = FakeRedmine(issue(10), issue(11), save=False, **reply)
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])
    assert (code, server.puts, report['issues'][1]['result']) == (6, [10], '수정하지 않음')
    assert '늦게 저장될 수 있으니' in report['errors'][0] and run.waits == [2, 5, 10]


def test_failed_reread_after_write_stops_the_batch(run):
    server = FakeRedmine(issue(10), issue(11), blind=True)
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])
    assert (code, server.puts, report['writes']) == (6, [10], 1) and '확인 못 함' in report['issues'][0]['result']


def test_rejected_write_leaves_the_rest_untouched(run):
    server = FakeRedmine(issue(10), issue(11), reject=(10,))
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])
    assert (code, server.puts) == (7, [10]) and 'HTTP 422' in report['issues'][0]['result']


def test_issue_changed_during_the_batch_is_not_written(run):
    server = FakeRedmine(issue(10), issue(11), touch=11)
    code, report = approved(run, server, [{'issue_id': 10, **HOLD}, {'issue_id': 11, **HOLD}])
    assert (code, server.puts, report['issues'][1]['result']) == (5, [10], '수정하지 않음')


def test_no_key_means_no_network(run, monkeypatch):
    monkeypatch.setattr(upd, 'api_key', lambda: '')
    server = FakeRedmine()
    assert run(server, [{'issue_id': 10, **HOLD}])[0] == 4
