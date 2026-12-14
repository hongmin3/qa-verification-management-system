"""Polarion REST 읽기 전용 클라이언트 (SPEC REQ-DAILY-002).

이 클래스는 GET 요청을 만드는 `_get` 하나만 갖는다. POST/PATCH/DELETE 를 만드는 함수가
없으므로, 일일 점검 코드가 Polarion 을 바꿀 경로가 코드에 존재하지 않는다
(`tests/test_daily_qa_polarion.py` 가 이 사실을 검사한다).

응답을 공통 모델로 바꾸는 일(필드 이름 대응)은 이 파일이 하지 않는다. 제품마다 필드 이름이 달라서
제품 설정과 `product_adapter.py` 가 맡는다 (SPEC REQ-QAINTEL-002).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from app.modules.daily_qa.settings import PolarionSettings


class PolarionError(RuntimeError):
    """Polarion 요청 실패. 메시지에 토큰을 넣지 않는다."""


Transport = Callable[[str, dict[str, Any]], dict[str, Any]]


class ReadOnlyPolarionClient:
    def __init__(self, config: PolarionSettings, transport: Transport | None = None, cancel_check: Callable | None = None) -> None:
        if not config.configured:
            raise PolarionError("POLARION_HOST / POLARION_TOKEN / project_id 가 설정되지 않았습니다.")
        self.config = config
        self._transport = transport or self._http_get
        self._cancel_check = cancel_check
        self.collection_warnings: list[str] = []

    # -- 유일한 요청 경로 ------------------------------------------------------
    def _http_get(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.config.token}", "Accept": "application/json"}
        last_error = ""
        for attempt in range(1, 4):
            if self._cancel_check is not None:
                self._cancel_check()
            try:
                response = httpx.get(
                    url, params=params, headers=headers,
                    timeout=self.config.timeout_seconds, verify=self.config.verify_ssl,
                )
                if response.status_code in (401, 403):
                    raise PolarionError(f"Polarion 인증/권한 오류 HTTP {response.status_code}")
                if response.status_code == 404:
                    raise PolarionError(f"Polarion 경로 없음 HTTP 404: {url.split('/rest/v1')[-1]}")
                response.raise_for_status()
                return response.json()
            except PolarionError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                last_error = type(exc).__name__
                time.sleep(min(2**attempt, 8))
            finally:
                if self.config.request_interval_seconds:
                    time.sleep(self.config.request_interval_seconds)
        raise PolarionError(f"Polarion 요청이 3회 실패했습니다 ({last_error}): {url.split('/rest/v1')[-1]}")

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._cancel_check is not None:
            self._cancel_check()
        url = f"{self.config.host}/polarion/rest/v1{path}"
        result = self._transport(url, dict(params or {}))
        if self._cancel_check is not None:
            self._cancel_check()
        return result

    def get_bytes(self, path: str, max_bytes: int) -> bytes:
        """첨부 원본 같은 이진 응답을 GET 으로 읽는다 (REQ-VXVUECHATBOT-025). 상한을 넘으면 거절한다."""
        if self._cancel_check is not None:
            self._cancel_check()
        url = f"{self.config.host}/polarion/rest/v1{path}"
        headers = {"Authorization": f"Bearer {self.config.token}", "Accept": "*/*"}
        try:
            response = httpx.get(url, headers=headers, timeout=self.config.timeout_seconds, verify=self.config.verify_ssl)
        except httpx.HTTPError as exc:
            raise PolarionError(f"Polarion 첨부 요청 실패 ({type(exc).__name__}): {path}") from None
        if response.status_code in (401, 403):
            raise PolarionError(f"Polarion 인증/권한 오류 HTTP {response.status_code}")
        if response.status_code == 404:
            raise PolarionError(f"Polarion 경로 없음 HTTP 404: {path}")
        response.raise_for_status()
        data = response.content
        if len(data) > max_bytes:
            raise PolarionError(f"첨부가 {max_bytes // (1024 * 1024) or max_bytes} 상한을 넘습니다. 원본을 Polarion에서 직접 확인하세요.")
        return data

    # -- 조회 ----------------------------------------------------------------
    def iter_workitems(self, query: str, fields: str = "@all", sort: str = "id") -> Iterator[dict[str, Any]]:
        path = f"/projects/{self.config.project_id}/workitems"
        page = 1
        seen: set[str] = set()
        self.collection_warnings = []
        totals: set[int] = set()
        stalled = 0  # 새 번호가 없는 쪽이 이어진 횟수
        stopped = False
        duplicates = duplicate_pages = empty_pages = missing_links = bad_totals = 0
        while True:
            data = self._get(
                path,
                {
                    "query": query,
                    "fields[workitems]": fields,
                    "include": "author,assignee",
                    "fields[users]": "name",
                    "sort": sort,
                    "page[size]": self.config.page_size,
                    "page[number]": page,
                },
            )
            items = data.get("data") or []
            links = data.get("links")
            if not isinstance(links, dict):
                missing_links += 1
                links = {}
            next_page = links.get("next")
            meta = data.get("meta")
            if meta is not None and not isinstance(meta, dict):
                bad_totals += 1
                meta = {}
            total = (meta or {}).get("totalCount")
            if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
                totals.add(total)
            elif total is not None:
                bad_totals += 1
            names = {str(user.get('id') or ''): (user.get('attributes') or {}).get('name', '')
                     for user in data.get('included') or [] if user.get('type') == 'users'}
            seen_before, duplicates_before = len(seen), duplicates
            for item in items:
                item_id = str(item.get("id") or "")
                if item_id in seen:
                    duplicates += 1
                    continue
                seen.add(item_id)
                author = (((item.get('relationships') or {}).get('author') or {}).get('data') or {}).get('id', '')
                item['_reporter_name'] = names.get(author, '')
                relationships = item.get('relationships') or {}
                user_ids = {author}
                assigned = (relationships.get('assignee') or {}).get('data') or []
                for entry in [assigned] if isinstance(assigned, dict) else assigned:
                    user_ids.add(str((entry or {}).get('id') or ''))
                item['_user_names'] = {uid: names[uid] for uid in sorted(user_ids) if uid and uid in names}
                yield item
            if duplicates > duplicates_before:
                duplicate_pages += 1
            if not next_page:
                break
            if not items:
                empty_pages += 1
            # 다음 쪽 주소가 쪽마다 달라도 새 번호가 없으면 더 가져올 것이 없다고 본다.
            stalled = 0 if len(seen) > seen_before else stalled + 1
            if stalled >= 3:
                stopped = True
                break
            page += 1
        # 쪽마다 남기면 메일이 길어지므로 종류별로 한 줄씩 남긴다.
        if missing_links:
            self.collection_warnings.append(f"쪽 이동 정보 누락 {missing_links}쪽")
        if bad_totals:
            self.collection_warnings.append(f"전체 수 정보를 읽을 수 없는 쪽 {bad_totals}곳")
        if empty_pages:
            self.collection_warnings.append(f"비었지만 다음 쪽이 있는 쪽 {empty_pages}곳")
        if duplicates:
            self.collection_warnings.append(f"중복 항목 {duplicates}건 ({duplicate_pages}쪽)")
        if stopped:
            self.collection_warnings.append("새 항목이 없는 쪽이 세 번 이어져 이후 수집을 중단했습니다")
        if any(total != len(seen) for total in totals):
            # 쪽마다 전체 수가 달라져도 경고 길이가 늘지 않게 처음과 끝 값만 적는다.
            shown = str(min(totals)) if len(totals) == 1 else f"{min(totals)}~{max(totals)}"
            self.collection_warnings.append(f"전체 수와 고유 수가 다릅니다 (전체 {shown}, 고유 {len(seen)})")

    def get_comments(self, workitem_id: str, strict: bool = False) -> list[dict[str, Any]]:
        """댓글 목록. `strict` 면 실패를 예외로 알린다 (스냅샷이 실패를 '댓글 없음'으로 오해하지 않게)."""
        short = workitem_id.split("/")[-1]
        path = f"/projects/{self.config.project_id}/workitems/{short}/comments"
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            try:
                data = self._get(path, {"fields[workitem_comments]": "@all", "page[size]": self.config.page_size, "page[number]": page})
            except PolarionError:
                if strict:
                    raise
                return items
            batch = data.get("data") or []
            items.extend(batch)
            if not batch or not (data.get("links") or {}).get("next"):
                return items
            page += 1
