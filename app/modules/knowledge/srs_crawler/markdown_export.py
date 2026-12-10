"""수집한 SRS 기록을 Markdown과 내보내기 기록(srs-export.json)으로 만든다 (REQ-SYNC-003).

PDF와 같은 기록에서 만든다. 날짜·실행 번호·이미지 폴더 경로처럼 실행마다 달라지는 값은 넣지 않아
사양이 같으면 바이트도 같다.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.request import url2pathname
from typing import Any
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag

from .render import sort_records

EXPORT_RECORD_NAME = 'srs-export.json'
_SECTION_NO = re.compile(r'(?i)^\s*SRS\s+')
_BLOCKS = {'p', 'div', 'ul', 'ol', 'table', 'pre', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'tr', 'blockquote'}
_STRIKE = re.compile(r'line-through')
_BOLD = re.compile(r'font-weight:\s*(bold|[6-9]00)')


def _squash(text: str) -> str:
    return re.sub(r'[ \t\r\n ]+', ' ', text)


def _inline(node: Any) -> str:
    """한 줄 안에서 읽는 글. 표 칸과 목록 항목에 쓴다."""
    if isinstance(node, NavigableString):
        # 주석·스타일 같은 NavigableString의 하위 종류는 본문이 아니다.
        return _squash(str(node)) if type(node) is NavigableString else ''
    if not isinstance(node, Tag) or node.name in ('style', 'script'):
        return ''
    name = node.name
    if name == 'br':
        return ' '
    if name == 'img':
        return _image(node)
    inner = ''.join(_inline(child) for child in node.children)
    if name in _BLOCKS:
        return ' ' + inner + ' '
    style = node.get('style') or ''
    if not inner.strip():
        return inner
    if name in ('del', 's', 'strike') or _STRIKE.search(style):
        return f'~~{inner.strip()}~~'
    if name in ('b', 'strong') or _BOLD.search(style):
        return f'**{inner.strip()}**'
    if name in ('i', 'em'):
        return f'*{inner.strip()}*'
    if name == 'code':
        return f'`{inner.strip()}`'
    href = (node.get('href') or '').strip()
    if name == 'a' and href and not href.startswith('#'):
        return f'[{inner.strip()}]({href})'
    return inner


def _image(node: Tag) -> str:
    source = unquote(urlparse(node.get('src') or '').path)
    name = source.replace('\\', '/').rsplit('/', 1)[-1] or (node.get('alt') or '이름 없음')
    # 같은 파일 이름으로 그림만 바뀌어도 Markdown이 달라지도록 그림 내용의 짧은 해시를 붙인다.
    mark = ''
    if (node.get('src') or '').startswith('file:'):
        try:
            mark = ' · ' + hashlib.sha256(Path(url2pathname(urlparse(node['src']).path)).read_bytes()).hexdigest()[:8]
        except OSError:
            mark = ''
    return f'[이미지: {name}{mark}]'


def _table(table: Tag) -> list[str]:
    rows = []
    for row in table.find_all('tr'):
        cells = [_squash(_inline(cell)).strip().replace('|', '\\|') for cell in row.find_all(['th', 'td'], recursive=False)]
        if cells:
            rows.append(cells)
    if not rows:
        return []
    width = max(len(row) for row in rows)
    rows = [row + [''] * (width - len(row)) for row in rows]
    lines = ['| ' + ' | '.join(rows[0]) + ' |', '|' + '---|' * width]
    lines += ['| ' + ' | '.join(row) + ' |' for row in rows[1:]]
    return lines


def _blocks(node: Tag, depth: int = 0) -> list[str]:
    """블록 단위로 줄 목록을 만든다. 빈 줄은 블록 사이에만 둔다."""
    out: list[str] = []
    pending = ''

    def flush():
        nonlocal pending
        text = pending.strip()
        if text:
            out.extend([text, ''])
        pending = ''

    for child in node.children:
        if isinstance(child, NavigableString):
            if type(child) is NavigableString:
                pending += _squash(str(child))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name
        if name == 'br':
            flush()
        elif name in ('ul', 'ol'):
            flush()
            out.extend(_list(child, depth))
            if out and out[-1] != '':
                out.append('')
        elif name == 'table':
            flush()
            out.extend(_table(child) + [''])
        elif name == 'pre':
            flush()
            out.extend(['```', child.get_text().strip('\n'), '```', ''])
        elif name in _BLOCKS or child.find(list(_BLOCKS)):
            flush()
            out.extend(_blocks(child, depth))
        else:
            pending += _inline(child)
    flush()
    return out


def _list(node: Tag, depth: int) -> list[str]:
    """목록. Polarion은 하위 목록을 항목 안이 아니라 같은 목록 바로 아래에 두기도 한다."""
    lines = []
    number = 0
    for child in node.children:
        if not isinstance(child, Tag):
            continue
        if child.name in ('ul', 'ol'):
            lines.extend(_list(child, depth + 1))
        elif child.name == 'li':
            number += 1
            marker = f'{number}.' if node.name == 'ol' else '-'
            text = _squash(''.join(_inline(c) for c in child.children if not (isinstance(c, Tag) and c.name in ('ul', 'ol'))))
            lines.append('  ' * depth + f'{marker} {text.strip()}'.rstrip())
            for nested in child.find_all(['ul', 'ol'], recursive=False):
                lines.extend(_list(nested, depth + 1))
    return lines


def html_to_markdown(html: str | None) -> str:
    if not html or not html.strip():
        return ''
    soup = BeautifulSoup(html, 'html.parser')
    lines = _blocks(soup)
    text = '\n'.join(lines)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def _module_of(record: dict[str, Any]) -> str:
    match = re.search(r'\d+', record.get('old_id') or '')
    return match.group(0) if match else ''


def _heading(record: dict[str, Any]) -> str:
    old = (record.get('old_id') or '').strip()
    number = _SECTION_NO.sub('', old)
    level = min(old.count('-'), 2) + 2 if old else 4
    label = f'SRS {number}' if number else record['id']
    return f"{'#' * level} {label} {record.get('title') or ''} ({record['id']})".replace('  ', ' ')


def render_markdown(records: list[dict[str, Any]], *, title: str, scope: str = '') -> str:
    """모듈 제목 SRS가 수집 기록에 없으면 모듈 번호만으로 `## SRS 30` 줄을 만든다."""
    parts = [f'# {title}', '']
    if scope:
        parts += [scope, '']
    module = None
    for record in sort_records(records):
        key = _module_of(record)
        is_module = (record.get('old_id') or '').count('-') == 0 and bool(key)
        if key != module and not is_module:
            parts += [f'## SRS {key}' if key else '## 번호 없음', '']
        module = key
        parts += [_heading(record), '']
        body = html_to_markdown(record.get('content_html'))
        if body:
            parts += [body, '']
    return '\n'.join(parts).rstrip() + '\n'


def validate_markdown(text: str) -> None:
    """`##` 절마다 제목이 아닌 글이 하나라도 있어야 한다. 아니면 ValueError."""
    sections = re.split(r'(?m)^##[ \t]+', text)[1:]
    if not sections:
        raise ValueError('Markdown에 SRS 절이 없습니다.')
    for section in sections:
        heading, _, body = section.partition('\n')
        lines, fenced = [], False
        for line in body.splitlines():
            if line.startswith('```'):
                fenced = not fenced
            elif fenced or (line.strip() and not re.match(r'^#{2,4}\s', line)):
                lines.append(line)
        if not any(line.strip() for line in lines):
            raise ValueError(f'본문 없는 SRS 절이 있습니다: {heading.strip()}')


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_export_record(*, edition: str, md_path: Path, pdf_path: Path, srs_count: int, collected_at: str) -> dict:
    return {'edition': edition, 'sha256': {md_path.name: sha256_of(md_path), pdf_path.name: sha256_of(pdf_path)},
            'collected_at': collected_at, 'srs_count': srs_count}


def write_export_record(path: Path, record: dict) -> None:
    Path(path).write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
