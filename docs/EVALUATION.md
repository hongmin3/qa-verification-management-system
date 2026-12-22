# QA 답변 평가

## 벨라룬·VXvue 공용 스킬 회귀시험

Codex CLI에 로그인하고 `vxvue-ai` MCP와 `bellalun-server-ai`, `vxvue-ai` 스킬을 설치한 PC에서 실행한다. 각 질문은 새 대화에서 실행된다. 실행기는 설치된 스킬 파일을 업무 지침으로 전달하고 해당 제품의 읽기 도구만 연다.

기본 실행은 제품별 6건이다.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\qa_skill_eval.py
```

| 제품 | 채점 사례 |
|---|---|
| 벨라룬 | ID만 있는 TC, Step·Expected가 있는 TC, DICOM 문단 근거, Windows Update 기록과 현재 빌드 판정, XIPL 공용 자료의 적용 범위, Redmine 전문 검색 범위 |
| VXvue | 이미지 전용 사양 페이지, Stitch Image 본문 조건, DICOM 문단 근거, Windows Update 기록과 현재 빌드 판정, Generator 응답의 검토 범위, Polarion parent 관계 |

핵심 사례는 벨라룬 ID 전용 TC와 VXvue 이미지 전용 페이지다. 다음 명령은 각각 세 번씩 새 대화에서 실행한다.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\qa_skill_eval.py --core --repeat 3 --jobs 2
```

`--case`로 한 사례를 고른다. 사례 ID는 `--help`에서 확인한다. `--jobs`의 기본값은 1이다. `--model`을 생략하면 Codex 설정의 모델을 사용한다. `--report`에는 저장할 새 JSON 경로를 지정한다.

| 결과 | 뜻 |
|---|---|
| `PASS` | 최종 답변의 모든 필드와 필수 근거 조회를 확인했다. 선택한 사례의 모든 시도가 동일한 조건에서 통과하면 종료 코드는 0이다. |
| `FAIL` | 답변 필드나 도구 호출 검사가 실패했다. 다른 실행 오류가 없으면 종료 코드는 1이다. |
| `SOURCE_CHANGED` | 고정 자료의 해시가 다르거나 현재 사양서 또는 그 기준 페이지를 확인할 수 없다. 현재 판의 전체 목록과 원문을 확인한다. 종료 코드는 2다. |
| `RUN_ERROR` | CLI 시작·완료 또는 상태 조회에 실패했다. 종료 코드는 2다. |

VXvue의 이미지 페이지와 Stitch Image 사례는 운영 서버의 전체 목록에서 현재 색인된 VXvue 사양서2 PDF를 찾는다. 문서 이름의 날짜와 무관하게 서버가 제공하는 판을 읽는다. 같은 자료 판에 대상 PDF가 없거나 여러 건이면 평가를 보류한다. 82쪽과 87쪽 원본 이미지는 검토한 페이지와 비교한다. 해당 페이지가 바뀌면 원문과 정답을 확인할 때까지 평가를 보류한다. 비교에서 현행과 후보가 같은 사양서 사례의 모든 시도에서 함께 실패해도 게시를 보류한다. 페이지 번호나 내용이 바뀌었는지 새 원문과 채점 기준을 대조한다.

결과는 사례별로 스킬 파일 해시, 문서 판, 검사별 결과, 최종 답변, 실행 시간과 CLI가 보고한 토큰 수를 남긴다. 회귀시험은 정해진 질문과 구조화된 답을 대상으로 한다. 실장비 시험 결과와 자연어 보고서의 문장 품질은 별도 검증 대상이다.

보고서의 `summary`는 시도 수, 통과 수, 일관 통과 여부를 보여 준다. 반복 중 모델·스킬 해시·자료 판 또는 답변이 달라지면 `consistent`는 거짓이며, 모든 시도가 개별 통과했더라도 종료 코드는 1이다. `results`에서 각 시도의 필수 근거와 답변 판정을 확인한다.

모델과 서버를 부르지 않고 채점기만 검증할 수 있다.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_qa_skill_eval.py
```

## 운영 스킬 게시 전 변경 전후 비교

배포 스크립트 `scripts/deploy.ps1`는 운영 서버가 제공하는 두 스킬 ZIP의 `SKILL.md`를 내려받아 이번 배포 사본과 비교한다. 운영 ZIP 해시는 SSH 배포 대상 파일의 해시와 먼저 대조한다. 스킬 내용이 달라지면 각 판에서 전체 12건과 핵심 2건의 3회 반복을 실행한다. 스킬이 같으면 모델 실행을 건너뛴다.

| 비교 결과 | 배포 처리 |
|---|---|
| `PASS` 또는 `UNCHANGED` | 비교한 사본을 파일 전송에 사용한다. |
| `REGRESSION` | 새 실패 또는 통과 횟수가 감소한 사례를 보고하고 전송을 중단한다. |
| `INCOMPARABLE` | 자료 판·Redmine/Polarion 근거·모델 불일치나 실행 오류를 보고하고 전송을 중단한다. |

보고서 기본 위치는 `%LOCALAPPDATA%\QA-Skill-Eval\comparisons`다. 보고서는 해시, 사례별 이전·후보 결과와 차단 이유를 담는다. 재검토 때는 두 스킬의 원본과 자료 판을 확인한 뒤 다시 실행한다.

파일 전송 없이 배포 후보를 사전에 검사할 수 있다. 아래 주소는 이 PC의 `vxvue-ai` MCP가 연결된 운영 QA 서버로 바꾼다. `--force`를 더하면 후보 스킬이 운영본과 같아도 비교를 실행한다.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\qa_skill_compare.py --server http://<QA_HOST>:24357
```

이 배포 게이트의 게시 대상은 서버가 제공하는 두 연결 스킬의 `SKILL.md`다.

## 통합 QA MD 수집 업로드 전 비교

벨라룬과 VXvue의 PC 수집 업로드는 운영 커밋의 지침 해시와 실제 파일을 확인한다. 지침이 바뀌면 첫 파일 전송 전에 각 판에서 그 제품의 사례 전체와 핵심 사례의 3회 반복을 실행한다. 다른 제품의 사례는 바뀐 지침을 읽지 않으므로 실행하지 않는다. 현행 응답은 운영 MCP에서 받고, 후보 응답은 PC의 임시 미리보기 연결에서 같은 방식으로 조합한다. 두 판의 문서·이슈는 운영 MCP의 같은 자료 판에서 읽는다. VXvue 사양서2를 읽는 모든 사례와 반복에서 실제 PDF 문서 ID와 전체 해시도 대조한다.

새 실패, 통과 횟수 감소, 자료 판 불일치, 후보 지침 미조회는 업로드를 차단한다. 통과하면 채점한 원문 바이트를 전송한다. 지침이 같은 정기 수집은 운영 커밋의 지침 해시를 확인한 뒤 모델 평가를 건너뛴다. 보고서는 `%LOCALAPPDATA%\QA-Skill-Eval\comparisons`에 저장된다.

질문에 답할 AI는 `config.yaml`의 `guide_evaluation.cli`에서 `claude` 또는 `codex`로 고른다. Claude는 `guide_evaluation`의 `claude_model`과 `claude_effort`로(비우면 `ai.claude` 값) 두 판을 모두 실행한다. 운영 MCP 주소는 어느 쪽이든 Codex 설정에서 읽는다. 배포 스크립트의 스킬 비교(`qa_skill_compare.py`)는 Codex만 쓴다.

실행 PC에는 기존 Codex 운영 MCP 설정과 `.deploy.env` SSH 설정이 필요하다. 새 VXvue 예약 작업자 사본은 관리자 PowerShell에서 `scripts/install_product_knowledge_schedule.ps1`로 갱신한다. Bellalun 예약과 수동 수집은 프로젝트에서 실행되는 `sync_bellalun_shared.py` 및 `sync_product_knowledge.py` 경로에서 이 게이트를 사용한다.

## 모델별 답변 품질 비교

`qa_quality_eval.py`는 기존 12개 업무 질문을 현행 모델과 후보 모델에 각각 실행한다. 같은 사례, 질문·평가기·스킬·자료 판을 확인한 경우에만 통과 수를 비교한다. 두 제품의 Windows Update 사례는 기존 기록과 현재 빌드의 미확인 상태를 함께 묻는다. 원문 인용 오류, 근거 없는 통과 확정, 과잉 보류와 적정 보류를 별도로 집계한다. 자료를 읽지 못한 경우는 확인 불가다.

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\qa_quality_eval.py --current-model <현행 모델> --candidate-model <후보 모델> --report <새 보고서.json> --jobs 2
```

이전 보고서를 `--history <보고서.json>`으로 여러 개 지정하면 같은 조건의 통과 수 추이를 확인한다. 이 품질 평가는 기존 배포 게이트와 독립적인 경고 보고이며 자동 배포를 차단하지 않는다. 모델 호출 비용과 실행 시간이 발생한다.

기존 스킬과 통합 지침의 배포 비교 보고서에는 이미 수행한 두 Windows Update 사례의 `quality_warning`도 담긴다. 추가 모델 호출은 하지 않는다. 보고서 위치는 기존 비교와 같은 `%LOCALAPPDATA%\QA-Skill-Eval\comparisons`다.

## Regression 추천 평가 종료 안내

2026-10-01에 별도 Regression 영향 분석과 함께 정답 TC 입력 화면·precision/recall/F1 계산·`scripts/evaluate_analysis.py`를 없앴다.

기존 SQLite의 `analyses`·`analysis_evaluations`와 저장된 결과 파일은 보존한다. 새 분석의 검토와 QA 결정 기록은 [QA Agent](modules/qa-agent.md)에서 확인한다. 옛 기능의 요구사항 번호(REQ-CORE-001~006)는 [SPEC](../SPEC.md)의 추적성 표에 `deprecated`로 남긴다.
