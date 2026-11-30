# QA 검증 관리 시스템

사내 QA 업무 중 **판단은 사람이 하되, 판단에 필요한 자료를 모으는 일은 기계가 하게 만든**
자동화 플랫폼입니다. SW 변경사항을 제품 사양서·Test Case·매뉴얼과 대조해 Regression 검증
대상과 매뉴얼 개정 누락을 찾아내고, 그 근거를 사후에 그대로 열어볼 수 있게 남깁니다.

사용자는 브라우저에서 제품을 고르고 분석 자료를 올립니다. 자유롭게 질문하려면 허브의 **VXvue AI 챗봇**을 엽니다. 사양·TC·Generator 검토와 Issue·메일 초안을 대화로 요청하고, 한 번에 자료 10개를 첨부할 수 있습니다. 대화 이력은 이 브라우저에서 다시 볼 수 있습니다.

챗봇은 서버 Claude CLI와 VXvue Skill을 사용하며, 동기화한 최신 지침 프롬프트 TXT와 QA 규칙 MD 전문을 적용합니다. 사용법은 앱의 `/vxvue-chatbot/guide`에 있습니다.

Bellalun 담당자도 기존 공용 AI 연결에서 사양·매뉴얼·TC와 최신 통합 QA 지침을 조회할 수 있습니다. 설치·질문 예시는 `/static/skills/bellalun/index.html`, 담당자 동기화 절차는 [Bellalun 공용 서버 운영](docs/BELLALUN_SHARED.md)을 참고하세요.

공용 연결은 `core`의 공통 규칙·목차에서 작업 유형과 선행 규칙을 골라 읽습니다. 기존 전문 조회도 유지하며 검증 메일은 두 제품 모두 `mail`을 사용합니다. 새 PC로 옮길 때는 [클린 PC 재개 절차](docs/CLEAN_PC.md)에 따라 Git 코드와 서버의 비공개 자료 묶음을 복원합니다.

Claude Code·Codex의 VXvue·Bellalun·ALM·PLM Skill은 서버 배포본으로 맞춥니다. "벨라룬"은 서버 조회가 기본입니다. [서버 기준 Skill과 동기화](docs/CLEAN_PC.md#서버-기준-skill과-동기화)에서 수동 갱신과 로그온·매일 09:55 자동 갱신 예약을 설정합니다.

QA 서버가 멈췄을 때는 공통 Skill `qa-server-fallback`이 서버 장애를 확인한 뒤 PC의 지식 폴더와 기존 로컬 경로로 바꿔 작업합니다. 설치와 이용 범위는 [QA 서버 장애 시 로컬 전환](docs/CLEAN_PC.md#qa-서버-장애-시-로컬-전환)과 [사양](specs/qa-client-fallback.md)에 있습니다.

QA 홈의 **스킬 관리**(`/static/skills/index.html`)에서 카드를 누르면 각 스킬의 실제 상세 사용 안내가 바로 열립니다. VXvue·ALM·PLM은 각 상세 안내로, XIPL·Bellalun은 각 하위 가이드로 연결하며 업데이트·개선 문서는 목록에서 별도로 엽니다.

기존 검증 보고서나 기록을 수정할 때는 [QA 문서 변경 검사](docs/qa-legacy-validation.md)에서 기준 파일과 허용 변경 목록을 준비하고, 수정본을 저장하기 전에 전체 내용을 비교합니다.

ALM 스킬은 필수 필드와 Old ID를 확인한 뒤 신규 TC를 Work Items에 저장하고, 발급 ID를 재조회한 뒤 기존 LiveDoc에 한 번 편입하는 절차를 안내합니다. Checklist 전체 등록과 다건 SRS 관계 연결은 첫 쓰기 전에 사용할 경로와 승인 범위를 확인합니다. 중단 후에는 저장된 관계를 다시 읽고 누락분부터 이어 갑니다. 전자서명과 최종 승인은 사용자가 직접 합니다.

ALM의 변경을 VXvue Main TC에 반영할 때는 [Main TC 승인 셀 검사](docs/vxvue-main-tc-merge.md)로 후보를 먼저 대조합니다.

PLM Skill 1.2.0은 Teamcenter의 검증 산출물 등록·승인 준비·DHF 연결·WBS 절차를 원본 슬라이드와 영상 근거로 안내합니다. 스킬 관리의 PLM 카드에서 가이드·Word·PDF·설치 ZIP을 이용합니다. ALM 서명과 PDF Export는 ALM 스킬을 함께 사용하며, 전자서명·자가승인·최종 승인은 사용자가 직접 합니다. WBS의 일반 완료는 요청과 선행 조건을 확인한 범위에서 수행하고 같은 타스크를 재조회합니다. 현재 운영 Teamcenter의 쓰기 시험은 포함하지 않았습니다.

ALM·PLM 안내는 브라우저·Computer Use 실행을 중심으로 작업별 입력·저장 후 확인·결과 보고를 설명합니다. VXvue·Bellalun을 포함한 상세 사례 29개는 과거 요청을 재구성한 예시이며, 각 페이지의 “업무 요청과 결과 예시”에서 확인합니다. 사용법 질문도 계속 지원합니다.

로컬 Skill의 지침·참조 MD도 기존 지식폴더의 자동 생성 문서로 동기화합니다. 업무 규칙은 그 폴더에서 계속 관리하고, 검색 도구 변경은 검증 후 배포합니다. [Skill 동기화 기준](docs/VXVUE_SKILL_SYNC_PLAN.md)을 참고하세요.

VXvue와 Bellalun이 함께 쓰는 XIPL 매뉴얼·개정 이력은 서버의 XIPL 자료함에서 한 번 수집합니다. 기존 AI 연결의 `xipl_` 조회 도구로 같은 문서 판을 읽고, 제품별 적용 사양과 라이선스는 각 제품의 기존 도구로 확인합니다. [XIPL 공용 조회](specs/xipl-shared.md)에 범위와 검증 기준이 있습니다.

Opus medium을 유지하면서 공통 지침 캐시와 묶음 조회로 반복 입력을 줄입니다. [챗봇 사용량 절감 계획](docs/VXVUE_CHATBOT_COST_PLAN.md)에 적용 방법과 측정 기준을 정리했습니다.

제작자는 별도 인증 후 선택한 본인 질문·답변·활용 요약과 팀의 본문 없는 익명 실행 지표를 확인할 수 있습니다. 원문 기능은 HTTPS 또는 본인 PC의 SSH loopback 연결에서 제공하며, 기존 팀 HTTP 연결은 호출 통계만 남깁니다. 수집·권한·보관·CSV 공개 범위는 [VXvue 활용 이력 사양](specs/vxvue-usage.md)을 따릅니다.

---

VXvue의 Redmine 등록 준비에는 필드 조회와 초안 검사 도구를 쓴다. 공용 연결은 등록을 수행하지 않는다. 보호 대상 내용이 포함된 초안의 전송 JSON 반환 제한은 [Redmine 연결 안내](docs/VXVUE_REDMINE_TOOLS.md)를 따른다.

## 목차

- [무엇을 해결하는가](#무엇을-해결하는가)
- [왜 외부 AI 웹서비스가 아니라 API로 직접 만들었는가](#왜-외부-ai-웹서비스가-아니라-api로-직접-만들었는가)
- [저장소 구성](#저장소-구성)
- [아키텍처](#아키텍처)
- [기능](#기능)
- [비용 절감 설계](#비용-절감-설계)
- [AI를 어떻게 활용했는가](#ai를-어떻게-활용했는가)
- [Tech Stack](#tech-stack)
- [빠른 시작](#빠른-시작)
- [문서](#문서)

---

## 무엇을 해결하는가

SW 변경이 생겼을 때 QA가 답해야 하는 질문은 늘 같습니다.

> 이번 변경으로 **어디까지** 다시 검증해야 하는가?
> 연구소가 고친 매뉴얼이 **최신 사양을 제대로 반영했는가?**
> 그 매뉴얼의 **최신본이 어느 것인가?**

세 질문 모두 답 자체보다 **답을 찾는 준비 과정**이 오래 걸립니다. 어느 사양서가 최신인지
찾고, 무엇이 실제로 바뀌었는지 리비전을 비교하고, 수백 건의 TC를 훑어야 비로소 판단이
시작됩니다. 그리고 그 과정이 담당자마다 달라서, 같은 변경에 대해 검증 범위가 달라집니다.

이 플랫폼은 그 준비 과정을 결정적인(deterministic) 코드로 옮기고, 의미 판단이 꼭 필요한
마지막 지점에서만 AI를 부릅니다. 그래서 **결과가 흔들리는 범위 자체가 좁습니다.**

| 질문 | 담당 기능 |
|---|---|
| 매뉴얼이 최신 사양을 반영했는가 | [매뉴얼 개정 검토](docs/modules/manual-review.md) |
| 매뉴얼의 최신본이 어느 것인가 | [QA Manual Hub](services/qa-manual-hub/README.md) |
| 어제 바뀐 사양·이슈 가운데 **오늘 검토할 것**은 무엇인가 | [QA Agent 점검](docs/modules/daily-qa.md) |

QA Agent 점검은 사람이 자료를 넣지 않습니다. 서버가 선택한 일일·주간 주기에 Polarion 을 직접 읽어 바뀐 것만 분석하고,
사람은 아침 메일과 `/qa-agent` 대시보드에서 결과를 봅니다.

사양서 PDF도 담당자 PC의 통합 수집기가 Polarion에서 만들어 지식 폴더에 배포합니다. 별도 ALM 저장소 없이 실행하며, 최종 파일을 다시 읽고 페이지·해시를 확인한 완료본만 서버로 동기화합니다.

수집 PC에서는 기존 앱 설치 후 `.venv\Scripts\python.exe -m pip install -r requirements-srs.txt`와 `.venv\Scripts\python.exe -m playwright install chromium`을 실행합니다. 기존 비밀 설정의 `POLARION_HOST`·`POLARION_TOKEN`, 제품의 지식 폴더와 `config/srs-crawler.yaml`의 문서 구성을 확인합니다.

`.venv\Scripts\python.exe scripts/collect_srs_spec.py --check`로 준비 상태를 확인하고, 옵션 없이 실행하면 수집·PDF 생성·배포를 수행합니다. 완료본과 실행 기록은 `output/srs_crawler/`에 남습니다. 운영 순서는 [자동화 운영 문서](docs/AUTOMATION.md)에 있습니다.

바뀐 사양·이슈를 보려면 QA Agent 점검을 씁니다. 개정 매뉴얼은 매뉴얼 개정 검토에서 확인합니다. Knowledge에 등록한 제품 자료를 함께 사용합니다.

---

## 왜 외부 AI 웹서비스가 아니라 API로 직접 만들었는가

이 프로젝트의 출발점이자, 설계 전반을 결정한 제약입니다.

### 1. 사내 문서를 외부 AI 웹서비스에 올릴 수 없다

분석 대상은 제품 사양서, Test Case, 개정 전 매뉴얼입니다. 전부 사내 문서이고, 외부 AI
웹서비스에 업로드하는 것 자체가 허용되지 않습니다. 그래서 처음부터 **문서가 사내 서버 밖으로
파일 형태로 나가지 않는 구조**가 전제였습니다.

- 원본 문서는 사내 서버에 저장되고, 파싱·검색·후보 압축도 전부 서버 안에서 끝납니다.
- 외부로 나가는 것은 **마지막 판단에 필요한 최소한의 구조화된 텍스트 조각**뿐입니다.
  전체 사양서도, 전체 TC도 나가지 않습니다.
- API Key는 `secrets.txt` / `secrets.json` / `.env` 중 한 곳에만 두고 Git·로그·보고서에 절대
  포함하지 않습니다. `/config/status`는 Key의 **설정 여부와 길이, 출처 이름만** 반환하고
  값 자체는 반환하지 않습니다 ([SECURITY.md](SECURITY.md)).
- 무엇이 실제로 전송됐는지는 분석 상세 화면에서 **전송된 입력 JSON 원문 그대로** 확인할 수
  있습니다. 추정이 아니라 실제 payload를 봅니다.
- AI 판정은 기본으로 회사 Claude Team 계정의 Claude CLI(`claude -p`)로 받습니다. 매뉴얼 개정 검토의 호출에는 도구를 하나도 주지 않고, 저장소 밖 빈 폴더에서 실행합니다.
  `config.yaml` 의 `ai.provider: gemini` 로 바꾸면 예전처럼 Gemini API 를 씁니다.
- **예외: QA Agent 점검**도 같은 Claude CLI 를 쓰지만 방식이 다릅니다. 격리된 작업 폴더에 마스킹한
  SRS·TC 색인을 두고 Claude 가 필요한 부분을 검색해 읽으므로, 나가는 양이 작업마다 다릅니다. 보낸 입력과
  Claude 가 읽은 파일·검색어가 실행마다 남습니다. 통제 목록과 남은 확인 사항은
  [AI 점검 보안 통제](docs/SECURITY_AI_AGENT.md) 에 있습니다.

### 2. 반복 업무는 재현 가능해야 한다

채팅창은 매번 사람이 프롬프트를 다르게 씁니다. 같은 변경을 두 사람이 분석하면 다른 답이
나오고, 왜 달랐는지 확인할 방법도 없습니다.

- 프롬프트를 **YAML로 버전 관리**합니다 (`app/prompts/*.yaml`). 누가 돌려도 같은 프롬프트,
  같은 생성 설정입니다.
- 응답은 **JSON Schema로 강제된 Structured Output**입니다. 자유 서술을 사람이 다시 해석하는
  단계가 없습니다.
- 파싱·diff·BM25 검색·후보 압축은 전부 결정적인 Python 코드입니다. AI가 관여하는 구간이
  좁을수록 재현성이 올라갑니다.
- 모델이 반환한 TC ID·근거 Chunk ID가 실제 데이터에 존재하는지 **교차검증**합니다. 존재하지
  않는 ID는 결과에서 제외됩니다.

### 3. 비용은 인원수가 아니라 사용량에 비례해야 한다

유료 구독을 인원수만큼 늘리는 대신, 필요한 지점에서만 API를 호출하고 사용량을 서버에서
통제합니다.

- Rule Engine이 먼저 걸러내므로 **AI 호출 대상 자체가 줄어듭니다.**
- 동일 입력은 SHA-256 캐시로 재사용해 **API 호출이 아예 발생하지 않습니다.**
- 일일 토큰 한도를 넘으면 새 분석 실행 자체를 차단합니다. "하루"는 한국 시간 0시부터 셉니다.
- `/cost-dashboard`에서 호출 수·토큰·캐시 적중을 집계해 봅니다.

자세한 내용: [비용 절감 설계](docs/COST_OPTIMIZATION.md)

---

## 저장소 구성

이 저장소 하나에 **배포 단위 두 개**가 들어 있습니다. 어느 쪽에 기능을 붙일지 판단하는
기준은 [공용 아키텍처](docs/SHARED_PLATFORM_ARCHITECTURE.md)에 있습니다.

```text
qa-verification-management-system/
├─ app/                     ① 핵심 앱 — 하나의 FastAPI 프로세스
│  ├─ core/                 공용 인프라 (설정, 저장소, Gemini 클라이언트, 프롬프트 로더, 스케줄러)
│  ├─ prompts/              AI 프롬프트 YAML (버전·생성 설정 포함)
│  ├─ retrieval/            Exact(식별자) → BM25 단계 검색
│  ├─ modules/
│  │  ├─ qa_agent/          QA 점검 대시보드·기간별 결과·상세 → /qa-agent
│  │  ├─ manual_review/     매뉴얼 개정 검토              → /manual-review
│  │  ├─ knowledge/         문서·규칙 관리 (전 기능 공유)  → /knowledge
│  │  ├─ daily_qa/          QA Agent 점검 엔진 (변경 탐지·Claude Skill) → /qa-agent 대시보드
│  │  └─ cost_dashboard/    AI 사용량 집계                → /cost-dashboard
│  ├─ web/                  모듈 라우터를 한 서버에 취합하는 얇은 계층 + 공용 template/static
│  └─ serve.py              서버 진입점 — config.yaml 의 app.host/app.port 로 uvicorn 기동
│
├─ services/                ② 하위 서비스 — 별도 프로세스·별도 DB
│  └─ qa-manual-hub/        매뉴얼 서버                   → /manual-hub
│     ├─ backend/           FastAPI + PostgreSQL
│     ├─ frontend/          React 19 + Vite
│     └─ deploy/            자체 설치·배포·백업 스크립트
│
├─ deploy/nginx/            두 배포 단위를 하나의 origin으로 묶는 nginx 설정
├─ deploy/claude/           (선택) 서버 전체 Claude 사용 정책
├─ scripts/                 운영 CLI (일일 점검, 사양서·지식 폴더 동기화, 점검·백업)
├─ docs/                    설계·운영 문서 (docs/README.md 가 지도)
├─ knowledge/               AI 에이전트용 Knowledge (Akela)
├─ config/products/         제품별 설정
└─ tests/                   핵심 앱 테스트
```

**①과 ②는 코드를 공유하지 않습니다.** 서로를 import하지 않고, 같은 DB를 읽지 않습니다.
연결은 홈 화면의 링크와 nginx 라우팅뿐입니다. 스택이 근본적으로 다르기 때문에(Jinja2 + SQLite
vs React SPA + PostgreSQL) 억지로 한 프로세스에 넣지 않고, 대신 **저장소·이력·CI·문서를
하나로** 관리합니다.

### 왜 저장소를 합쳤는가

두 시스템은 같은 사람이, 같은 팀을 위해, 같은 서버에 운영합니다. 저장소가 나뉘어 있으면
"매뉴얼 개정 검토이 참조하는 매뉴얼"과 "매뉴얼을 보관하는 서버"의 변경이 서로 다른 이력에
쌓여, 어느 시점의 조합이 실제로 돌아갔는지 알 수 없게 됩니다. 병합은 `git subtree` 방식으로
수행해 **원래 저장소의 커밋 이력을 그대로 보존**했습니다.

---

## 아키텍처

### 실행 구조

```text
                        브라우저
                           │
            nginx <서버 IP>:24357 (80 은 닫음)
        ┌──────────────────┴──────────────────┐
        │ /                                   │ /manual-hub/
        ▼                                     ▼
  핵심 앱 (uvicorn 127.0.0.1:24357)            Manual Hub SPA (정적 파일)
  FastAPI + Jinja2                      + 백엔드 (uvicorn :24358)
        │                                     │
        ▼                                     ▼
     SQLite                              PostgreSQL 16
  + 파일 저장소                          + 문서 저장소
        │
        ├──▶ Claude CLI (기본) 또는 Gemini API  ← 분석 기능의 마지막 판단에만, 최소 입력으로
        └──▶ QA Agent 점검 (제품마다 평일 04:00, 공휴일 제외, 앱과 분리된 프로세스)
               ├─ Polarion REST (읽기 전용)
               └─ Claude CLI (격리 작업 폴더, 회사 Team 계정)
```

담당자 PC 는 사양서 PDF(평일 10:20 수집 뒤)와 지식 폴더(매일 10:00, 실패하면 15분마다 다시)를 서버로 올립니다. 서버는 그 폴더를
직접 볼 수 없기 때문입니다 ([자동화 아키텍처](docs/AUTOMATION.md) §7).

### 분석 파이프라인

```text
변경 문서 → Rule 기반 Change 추출(기준 사양서 diff) → BM25 Specification 검색
   → TC Candidate 선정 → AI Semantic Decision(Claude CLI 구조화 응답, 1회 호출)
   → TC ID / Chunk ID 교차검증 → HTML Report + XLSX + 신규 TC 초안(md)
```

AI 가 등장하는 곳은 한 군데뿐이고, 나머지는 전부 결정적인 Python 코드입니다.

---

## 기능

### 매뉴얼 개정 검토 — `/manual-review`

연구소가 제출한 Word Track Changes 개정 매뉴얼이 최신 SRS를 반영했는지 1차 검토하고, 판정
결과를 Word Comment로 삽입해 회신할 수 있게 만듭니다.

- 개정 매뉴얼 파일 하나만 끌어놓으면 파일 이름으로 제품·매뉴얼·버전·이어받을 이전 검증을 채웁니다
- Track Changes 구조화 추출(절 제목 포함) → 비기능 변경 필터 → 문장 점검(같은 단어 반복·문장 붙음 등) →
  SRS 근거 BM25 검색 → Release Note·설계검토 보고서 Scope 대조 → Cross-Manual 영향 추적 →
  quick / detail 2단계 AI 판정(QA 가이드 문서 개정 검토 기준)
- 결과는 화면에서 바로 봅니다. "연구소 요청 / QA 확인 / 문제없음" 묶음별로 동의하거나 판정을 바꿉니다
- **이미지 변경은 AI가 PASS로 판정해도 "판정 불가"로 바꾸고** 사람이 원본을 확인하도록 Word Comment에 넣음
- **PDF diff는 confidence 상한 60%** — 레이아웃 해석 오차를 인정하고 QA가 최종 판정
- Round 계보 추적. QA가 확정하기 전에는 이전 지적사항 상태를 자동 변경하지 않음
- 화면 대신 Claude Code 대화로도 돌릴 수 있습니다. 이 저장소에서 Claude에게 "이 경로의 매뉴얼 분석해 줘"라고
  말하면 작업 설명서(`.claude/skills/vxvue-manual-revision-review/`)를 따라 결과 Excel과 Word Comment 파일을
  만듭니다. 외부 AI API를 부르지 않고, 결과는 `output/manual_review_local/` 에 남습니다.

→ [상세 문서](docs/modules/manual-review.md)

### QA Agent 점검 (QA Intelligence Agent) — `/qa-agent`

운영 서버가 **선택한 일일·주간 주기에** Polarion 의 SRS·이슈를 전부 읽어 이전 스냅샷과 비교하고, **바뀐 것만**
분석합니다. 바뀐 것이 없으면 AI 를 부르지 않습니다. 결과는 요약 메일과 `/qa-agent` 대시보드로 봅니다.
공휴일에는 돌지 않고, 제품마다 따로 돕니다(VXvue 가 첫 제품).

| 분석 | 무엇이 바뀌면 | 결과 |
|---|---|---|
| 신규 이슈 분석 | 새 이슈 등록 | 중복 후보·관련 사양·비슷한 과거 이슈 |
| 수정 완료 이슈 분석 | 연구소 결과가 수정 완료(FIXED) | 수정 근거·확인 범위. 검증 TC 초안은 상세 화면에서 요청 |
| Spec 판정 이슈 분석 | 연구소 결과가 사양대로·결함 아님 | 사양 근거 확인 |
| 새 댓글 분석 | 진행 알림이 아닌 새 댓글 | 댓글이 바꾼 판단 |
| 사양 변경 Coverage 분석 | 새 SRS·바뀐 SRS | 변경 요약·QA 검토 범위. 기존 TC 검토는 상세 화면에서 요청 |

- 상태만 바뀐 이슈는 기록만 남깁니다. 사양–TC 연결 점검·매뉴얼 누락 후보 점검은 화면에서 요청할 때 수행합니다.
- 대시보드에서 [변경사항 점검하기]으로 기간(기본: 어제~오늘)을 골라 바로 돌릴 수 있고, 기간별 결과로 지난 분석을 봅니다.
- [자동 분석·메일 사용]과 [현재 검증 진행 중]을 저장해 매 업무일·주간 첫 업무일·자동 중지를 선택합니다. 자동 중지 중에도 [변경사항 점검하기]은 가능하며 메일은 보내지 않습니다.
- 예약 실행은 필요한 대상을 모두 분석하되, 절약 모드에서는 호출 직전 Claude 사용률이 5시간 80%·주간 90% 이상이면 멈추고 관리자에게 메일 한 통을 보냅니다. 일일 모드는 한도가 풀린 5분 뒤 자동으로 이어 합니다. 주간 모드는 다음 주 첫 업무일 또는 [변경사항 점검하기]에서 대기 분석을 이어갑니다.
- 한도 알림의 SMTP 수락 여부를 확인하지 못하면 운영 로그에 남기고 같은 한도 묶음을 다시 보내지 않습니다. 발송 여부는 받은 편지함에서 확인합니다.
- 분석결과는 이슈마다 최신 결과 한 장으로 보입니다. 작성자 이름과 이슈 업데이트 시각이 카드 첫 줄에 있고, 검색창·빠른 칩·작성자별로 묶기로 찾습니다. 카드를 열면 이슈 본문부터 AI 판단·할 일·댓글 순서로 읽습니다.
- **변경 리포트**: 서버가 매 업무일 04:00 에 이슈·SRS 를 수집하고, 자동 분석이 꺼져 있어도 수집은 계속됩니다(AI 를 부르지 않습니다). `/qa-agent/changes` 에서 기간을 골라 이슈·SRS 의 변경을 날짜순으로 보고, 매 업무일 변경 리포트 메일이 한 통 옵니다. 자동 분석이 꺼진 동안의 변경은 대시보드의 [밀린 변경 분석]으로 분석합니다. 자동 테스트로 확인했고, 실제 Polarion 이틀 비교와 운영 반영은 아직 확인하지 않았습니다. [사양](specs/alm-change-report.md)
- 메일은 모두 `[QA Agent]` 제목으로 갑니다. 상단 `설정` 탭에서 관리자 로그인 뒤 관리자 메일, 자동 보고 받는 사람, 모델과 사용률 기준, 메일 링크 서버 주소를 바꾸고 시험 메일을 보냅니다.
- 회사 Claude **Team 계정** 토큰으로 서버에서 `claude -p` 를 돌립니다. Claude 에게는 읽기·검색과
  결과 파일 쓰기만 허용하고 명령 실행·웹·MCP 는 막습니다. 보내는 입력은 마스킹 후 그대로 보관합니다.
- 결과의 번호·근거가 실제 자료에 없으면 코드가 버립니다. Polarion 은 GET 만 하는 읽기 전용 클라이언트로 읽습니다.
- 진행 중인 실행은 [분석 중단]으로 종료할 수 있습니다. 이미 저장한 자료와 결과는 남습니다.
- 단일 이슈 분석은 사용을 종료했습니다. 기존 DB 기록은 보존하며 전용 화면과 API는 제공하지 않습니다.

→ [엔진·운영 문서](docs/modules/daily-qa.md) · [사양](specs/qa-intelligence.md) · [보안 통제](docs/SECURITY_AI_AGENT.md) · 사용법: 앱 안 `/qa-agent/guide`

### 지식 관리 — `/knowledge`

세 분석 기능이 함께 쓰는 제품별 사양서·TC·매뉴얼·QA 규칙을 관리합니다. 파일을 하나씩
올리는 대신 **제품마다 최신본을 모아 두는 폴더 하나를 읽어 수집**합니다.

- 분류·리비전 판별이 **파일명 규약**으로 자동 처리됩니다. 제품별 설정은 폴더 경로뿐이고
  새 제품을 붙일 때 코드 변경이 필요 없습니다 ([새 제품 추가](docs/PRODUCT_ONBOARDING.md)).
- 같은 문서의 구버전, 바이트까지 같은 중복, 원본이 사라진 죽은 등록을 자동 정리하고
  **확실하지 않은 것은 지우지 않고 보고**합니다.
- 사람이 미리 뽑아둔 `.txt` 추출본이 원본 PDF보다 오래된 사례가 실제로 있어, 원본 형식을
  우선하고 제외 이유를 남깁니다.
- VXvue 최신 사양서는 별도 자동화(Polarion 연동)와도 연계됩니다 ([AUTOMATION.md](docs/AUTOMATION.md)).

→ 사용법: 앱 안 `/knowledge/guide`

### 매뉴얼 서버 — `/manual-hub` (하위 서비스)

제품 매뉴얼과 기술문서를 한 서버에 모아 **Revision 이력을 삭제 없이 보존**하는 문서관리
시스템입니다. Git이 소스 커밋 이력을 관리하듯 문서의 개정 이력을 관리합니다. 새 Revision을
올려도 기존 파일을 덮어쓰거나 지우지 않습니다.

- 제품 → 문서 → 버전 → 파일 4계층. Revision 형식을 강제하지 않음 (문서에 적힌 그대로)
- 업로더는 입력받지 않고 로그인 계정에서 자동 기록. 표시 이름은 업로드 당시 값을 스냅샷 보존
- Archive(Soft delete)만 있고 Hard delete 없음. 감사 로그는 append-only (UPDATE / DELETE 경로 없음)
- Argon2id + 서버 세션, 업로드 매직 넘버 검사, UUID 저장 경로

→ [상세 문서](services/qa-manual-hub/README.md)

---

## 비용 절감 설계

원문을 통째로 LLM에 넘기면 정확도는 높아 보여도 분석 1건마다 비용이 선형으로 늘어나 사내
서비스로 지속 운영할 수 없습니다. 원칙은 하나입니다.

> **판단이 꼭 필요한 지점에서만, 최소한의 근거로 LLM을 부른다.**

| # | 기법 | 효과 |
|---|---|---|
| 1 | 변경 감지와 사전 점검 | 분석할 변경이 없으면 Claude 호출 0회 |
| 2 | Rule Engine 사전 필터 | 비기능 변경은 AI 대상에서 제외 |
| 3 | 기준 사양서 Diff | 진짜 바뀐 줄만 분석 |
| 4 | Exact → BM25 Top-K 후보 압축 | 전체 사양서·TC를 보내지 않음 |
| 5 | 정확 일치 확보 시 후보 축소 | 확실한 근거가 있으면 유사도 후보 수를 줄임 |
| 6 | 제품 규칙과 Skill 재사용 | 같은 작업의 공통 형식을 반복해서 읽지 않도록 안내 |
| 7 | 변경 문서 관련 줄 축소 | 요청과 무관한 줄 제외 |
| 8 | 구조화된 결과 검사 | 형식·근거를 검사하며 불필요한 재시도 제한 |
| 9 | quick / detail 2단계 + PASS short-circuit | 문제없으면 비싼 호출 생략 |
| 10 | SHA-256 응답 캐시 | 동일 입력은 API 호출 자체가 없음 |
| 11 | `thinking_budget=0` | 내부 추론 토큰 소비 차단 |
| 12 | 모델 등급 라우팅 | 기본은 Flash. 근거가 흩어지거나 Root Cause가 불명확할 때만 상위 등급 |
| 13 | 일일 토큰 한도 + 감사 기록 | 초과 시 실행 차단, 사후 검증 가능 |

### 실측 — 무엇이 실제로 나가는가

VXvue Issue 1건 분석 기준입니다.

| 항목 | 크기 |
|---|---|
| 등록 문서 전체 (사양 Chunk 737개 + TC 6,407건 + QA 규칙) | **2.11MB ≈ 883K 토큰** |
| **실제 API 전송량** | **30,207자 ≈ 12.1K 토큰** |
| 비율 | **1.37%** |
| AI 호출 | **1회** |

내부 구성: Issue 구조화 986자 + 검색된 사양 Chunk 6개 6,869자 + TC 후보 40건 16,404자 +
Regression 축 730자 + QA 규칙 발췌 5,019자.

**원본 PDF·Excel·DOCX는 서버 밖으로 나가지 않습니다.** 파싱·검색·후보 압축이 전부 서버
안에서 끝나고, 나가는 것은 검색으로 추린 발췌뿐입니다.

호출 직전에 개인정보·사내 경로를 자리표로 바꿉니다 (`[PATIENT_ID]`, `[IP_ADDRESS]`,
`[NETWORK_PATH]` 등). 이때 **마스킹하면 안 되는 것이 더 위험**합니다 — 버전이나 ErrorCode가
가려지면 분석 자체가 불가능해지므로, SRS/Issue ID·DICOM Tag·Command 번호·버전은 보호합니다.
`1.1.0.001`(버전)과 `10.13.0.222`(IP)는 모양이 같아서, 0으로 채운 자리가 있으면 버전으로
판별합니다.

무엇이 마스킹됐는지는 **건수만** 기록합니다 — 로그에 원본이 남으면 마스킹의 의미가 없습니다.
실제 전송본은 분석 결과 화면의 감사 영역에서 원문 그대로 확인할 수 있습니다.

→ [단계별 상세와 관련 코드](docs/COST_OPTIMIZATION.md)

---

## AI를 어떻게 활용했는가

**런타임에서의 AI 활용**과 **개발 과정에서의 AI 활용**이 다릅니다.

### 개발: 저장소에 기준을 두고, 에이전트에게는 그 일부만 준다

구현 자체를 AI 에이전트(Claude Code)와 함께 진행했습니다. 여기서 실제로 문제가 되는 것은
모델 성능이 아니라 **컨텍스트**입니다. 매 작업마다 저장소 문서를 통째로 넣으면 토큰이
빠르게 소모되고, 무관한 문서가 판단을 흐려 엉뚱한 파일을 고칩니다.

그래서 두 가지를 같이 했습니다. 하나는 **폴더에 기준을 만드는 것**, 다른 하나는 그 기준을
이용해 **작업에 필요한 지식만 골라 주입하는 것**입니다. 앞의 것이 없으면 뒤의 것이 불가능합니다.

#### 1. 폴더를 일정한 기준으로 관리한다

"어디에 무엇이 있는지"가 규칙으로 정해져 있어야 에이전트가 전부 읽지 않고도 필요한 곳을
찾습니다. 이 저장소에서 지키는 기준은 다음과 같습니다.

| 기준 | 내용 |
|---|---|
| 배포 단위 | `app/`(핵심 앱)과 `services/*`(하위 서비스) 둘뿐. 어느 쪽에 붙일지 먼저 정한다 |
| 기능 경계 | 기능은 `app/modules/<name>/`이 라우터·서비스·템플릿·테스트를 전부 소유. `app/web/`은 URL prefix만 결정하고 로직을 갖지 않는다 |
| 문서 | 목적별로 나누고 `docs/README.md`가 지도 역할. 사용법은 문서가 아니라 앱 화면 안에 둔다 |
| 지식 | 하위 서비스도 `knowledge/`를 따로 만들지 않고 루트에 `<name>-*.md`로 모은다 |
| 테스트 | 루트 `pytest`는 `testpaths`로 핵심 앱만 수집. 하위 서비스는 자기 CI에서 |
| 프롬프트 | `app/prompts/*.yaml` 한 곳에서 버전과 생성 설정까지 관리 |

규칙은 사람이 기억하는 대신 [`CLAUDE.md`](CLAUDE.md) / [`AGENTS.md`](AGENTS.md)와
[공용 아키텍처](docs/SHARED_PLATFORM_ARCHITECTURE.md)에 적어 두고, 에이전트가 매 작업 전에
읽습니다.

#### 2. Akela — 작업 종류별로 지식을 잘라 주입한다

[Akela](https://github.com/TimothyHan/akela)는 저장소의 지식 문서를 **섹션 단위로 쪼개고,
각 섹션에 "어떤 작업에 필요한지(scope)"와 "얼마나 중요한지(tier)"를 태깅**해 두었다가, 작업
종류에 맞는 부분만 뽑아 컨텍스트로 주는 도구입니다. 런타임 의존성이 아니어서 앱 실행·배포
동작에는 전혀 영향을 주지 않습니다.

```text
knowledge/*.md            에이전트용 지식. 섹션마다 scope·tier 태그
  ↓  akela compile --activity <activity>
작업별 slice.md           그 작업에 필요한 섹션만 (나머지는 dropped 로 기록)
  ↓  에이전트 작업
akela log applied / contradicted     근거로 쓴 규칙 · 결과가 뒤집은 규칙을 기록
  ↓  akela stats / curate
지식 유지보수             안 쓰이는 규칙은 좁히거나 버리고, 틀린 규칙은 고친다
```

**이 프로젝트에서 실제로 어떤 이득이 있었나**

지식 베이스는 14개 파일 · 100개 섹션 · 약 69KB입니다. 이걸 매 작업마다 통째로 넣는 대신,
작업 종류에 따라 이만큼만 들어갑니다.

| 작업 종류 | 주입되는 섹션 | slice 크기 |
|---|---|---|
| `testing` | 8 | 3.9KB |
| `documentation` | 8 | 4.6KB |
| `web-ui` | 9 | 4.7KB |
| `manual-hub-ui` | 7 | 4.9KB |
| `manual-hub-backup` | 8 | 5.9KB |
| `manual-hub-auth` | 11 | 7.2KB |
| `deployment` | 11 | 7.7KB |
| `product-knowledge` | 12 | 8.5KB |
| `manual-hub-deploy` | 12 | 9.4KB |
| `qa-agent-dev` | 15 | 11.4KB |
| `manual-hub-dev` | 15 | 14.2KB |
| `core-development` | 25 | 15.1KB |

- **저장소가 커져도 각 작업의 컨텍스트는 그만큼 커지지 않습니다.** QA Manual Hub를 병합하며
  지식이 25KB 늘었지만, 회귀 분석 코드 작업에는 그 25KB가 한 줄도 들어가지 않습니다.
  병합할 때 하위 폴더에 지식을 그대로 두지 않고 루트로 옮겨 activity 단위로 태깅한
  결과입니다.
- **범위는 한 번 정하고 끝내는 게 아니라 재조정합니다.** 처음에는 매뉴얼 서버 지식 31개
  섹션을 `manual-hub` 하나로 묶었는데, 그러면 백업 절차 하나를 고치는 작업에도 인증 설계와
  프론트엔드 구조가 전부 따라 들어와 slice가 27KB였습니다. 실제 작업 단위 5개(백엔드 /
  인증 / 프론트엔드 / 배포 / 백업)로 쪼개 **5.0~14KB**로 줄였습니다. 한 섹션이 여러 작업에
  필요하면 `scope`에 쉼표로 여러 activity를 줍니다.
- **태깅이 잘못되면 지식이 아무 작업에도 전달되지 않는다는 것도 측정으로 확인했습니다.**
  `scope=all` + `tier=should`인 섹션 4개가 **30번의 컴파일에서 100% `general-scope`로
  버려지고 있었습니다.** 로그를 보고 나서야 알았고, activity 단위로 범위를 좁혀 되살렸습니다.
  설정해 두는 것과 실제로 전달되는 것은 다릅니다.
- 지금까지 31개 작업이 기록됐고, 근거로 사용된 규칙 56건과 결과가 반박한 규칙 1건이 로그에
  남아 있습니다(`akela/learnings-log.jsonl`). 반박된 1건은 "제품·버전당 최신 문서 1개만
  검색 대상으로 삼는다"는 잘못된 규칙이었고, 지금은 고쳐진 내용이 지식에 들어가 있습니다.
- `tier=must`(40) / `tier=should`(38)로 나눠 두어, 컨텍스트가 빠듯할 때 무엇을 먼저 버릴지가
  이미 정해져 있습니다.

구성 파일은 `akela.json`(activity 목록), `akela/PROTOCOL.md`(작업 절차),
`akela/CURATE.md`(지식 유지보수 절차)입니다. 자세한 동작은
[Context Engineering](docs/CONTEXT_ENGINEERING.md)에 정리했습니다.

### 프롬프트를 코드처럼 관리한다

프롬프트는 채팅 기록이 아니라 **저장소에 있는 버전 관리 대상**입니다.

- `app/prompts/*.yaml` — 프롬프트 본문, 버전, `thinking_budget` 같은 생성 설정을 한 파일에
- 캐시 키가 `sha256(model + prompt명 + prompt버전 + prompt내용)`이므로, 프롬프트를 고치면
  **캐시가 자동으로 무효화**됩니다. 프롬프트 변경과 결과 변경이 어긋나지 않습니다.
- 어떤 프롬프트로 무엇을 보내 무엇을 받았는지가 분석 상세 화면에 원문 그대로 남습니다.

### AI의 판단을 무조건 믿지 않는 설계

이 프로젝트에서 가장 신경 쓴 부분입니다. AI를 정답을 주는 존재가 아니라 **1차 후보를 좁혀
주는 존재**로 두고, 틀릴 수 있는 지점마다 사람이 개입할 자리를 만들었습니다.

| 위험 | 대응 |
|---|---|
| 존재하지 않는 TC·근거를 만들어냄 | TC ID·Chunk ID를 실제 데이터와 교차검증, 없으면 결과에서 제외 |
| 애매한 판정을 확신처럼 제시 | Confidence 기준으로 추천 / Manual Review를 나눔 |
| 이미지 변경을 텍스트만 보고 PASS | `IMAGE_CHANGE_REVIEW_REQUIRED` 강제 표시, 사람이 원본 확인 |
| PDF 레이아웃 해석 오차 | confidence 상한 60%, PDF에는 Comment 생성 안 함, QA가 최종 판정 |
| 다른 매뉴얼 영향을 임의 확정 | `REVIEW_REQUIRED` 후보로만 표시, QA가 직접 확정 |
| 이전 지적사항 상태를 임의 변경 | QA가 확정하기 전까지 자동 변경 없음 |
| 판단 근거를 알 수 없음 | 입력 JSON·원본 응답·BM25 후보 순위와 점수를 그대로 열람 |

Unit Test는 AI Mock Response(가짜 CLI 실행기 포함)를 사용하므로 테스트에 AI 비용이 발생하지 않습니다.

---

## Tech Stack

| 계층 | 핵심 앱 | QA Manual Hub |
|---|---|---|
| Frontend | Jinja2 + 바닐라 JS | React 19, TypeScript, Vite 6 |
| Backend | FastAPI, uvicorn | FastAPI, uvicorn |
| DB | SQLite (WAL) | PostgreSQL 16, SQLAlchemy 2.0, Alembic |
| 문서 처리 | PyMuPDF, openpyxl, python-docx | — |
| 검색 | rank-bm25 | PostgreSQL ILIKE |
| AI | Claude Code CLI (기본, QA Agent 점검 포함), Google Gemini (선택) | — |
| 인증 | 사내망 전용 | Argon2id + 서버 세션 |
| 테스트 | pytest | pytest (실제 PostgreSQL 필요) |
| 배포 | uvicorn / systemd | systemd + rsync 또는 Docker Compose |

공통: Python 3.12, nginx. GitHub Actions 워크플로는 꺼 두었고 검증은 로컬에서 합니다.

---

## 빠른 시작

### 핵심 앱

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item secrets.example.txt secrets.txt -Force   # 서버는 CLAUDE_CODE_OAUTH_TOKEN, Gemini 를 쓰면 GEMINI_API_KEY
.\scripts\run.ps1                                   # http://localhost:24357 (포트는 config.yaml 의 app.port)
```

```bash
./scripts/run.sh    # Linux / macOS
```

AI 판정에는 Claude CLI 가 필요합니다. 개발 PC 는 `claude` 를 설치하고 회사 Team 계정으로 한 번 로그인해 두면
됩니다. 서버는 로그인 대신 `claude setup-token` 으로 발급한 토큰을 `secrets.txt` 의 `CLAUDE_CODE_OAUTH_TOKEN=` 에
넣습니다([QA Agent 점검 서버 설치](docs/modules/daily-qa.md) 1~2단계와 같습니다). `/config/status`의
`ai_provider`에서 제공자와 실행 파일을 확인할 수 있습니다. 실제 인증 상태는 아래 점검 명령으로 확인합니다.

띄운 뒤 `/manual-review/guide`, `/qa-agent/guide`에서 각 기능의 사용법을 볼 수 있습니다.

### QA Agent 점검 시험 실행

설정과 자격증명이 갖춰졌는지 먼저 봅니다. 모든 줄이 `[OK]` 면 서버에서 정식 실행할 수 있습니다.

```powershell
.\.venv\Scripts\python.exe scripts\run_daily_qa.py --check
```

Claude 를 부르지 않고 입력 묶음과 코드 계산(추적 공백 등)만 해 봅니다. 메일도 보내지 않습니다.

```powershell
.\.venv\Scripts\python.exe scripts\run_daily_qa.py --dry-run --no-email
```

기대 결과: 단계별 상태가 한 줄씩 출력되고, `/qa-agent` 에 실행 기록이 생깁니다. Polarion·Claude
자격증명이 없는 PC 에서는 수집·AI 단계가 `skipped` 로 나오는 것이 정상입니다. 서버 설치와 정식 실행은
[QA Agent 점검](docs/modules/daily-qa.md) "서버 설치"를 따릅니다.

### 테스트

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

루트 `pytest`는 핵심 앱 테스트만 수집합니다 (`pytest.ini`의 `testpaths`). 하위 서비스는 자체
런타임이 필요하므로 자기 디렉터리에서 따로 실행합니다.

브라우저 화면 시험은 기본으로 창 없이 돕니다. 화면을 직접 보고 싶을 때만
`$env:QA_BROWSER_HEADED = "1"` 을 주고 실행합니다.

```bash
cd services/qa-manual-hub/backend
export TEST_DATABASE_URL="postgresql+psycopg://user:pass@127.0.0.1:5432/qa_manual_hub_test"
pytest tests -q
```

### 매뉴얼 서버까지 함께 띄우기

홈 화면의 "매뉴얼 서버" 카드는 `config.yaml`의 `services.manual_hub.url`을 엽니다. 기본값은
같은 서버 nginx가 `/manual-hub/`로 프록시하는 통합 배포 기준입니다. 절차는
[배포 가이드](docs/DEPLOYMENT.md) §8에 있습니다. URL을 빈 문자열로 두면 카드가 표시되지
않으므로, 매뉴얼 서버 없이도 핵심 앱만 그대로 운영할 수 있습니다.

---

## 문서

읽을 문서를 목적별로 고르려면 **[문서 지도](docs/README.md)**에서 시작하세요.

| 문서 | 내용 |
|---|---|
| [docs/README.md](docs/README.md) | 문서 지도 — 목적별 안내 |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | 기능별 사용 안내 — 어느 기능을 언제 쓰는지, 무엇을 보장하는지 |
| [docs/QA_AGENT_ARCHITECTURE.md](docs/QA_AGENT_ARCHITECTURE.md) | 구조 분석 · 목표 아키텍처 · RAG/DB/Metadata/Skill/Routing/Security/Audit |
| [docs/PRODUCT_ONBOARDING.md](docs/PRODUCT_ONBOARDING.md) | 새 제품 추가 — 코드 변경 없이 편입하는 방법 |
| [docs/POST_DEPLOY_TESTS.md](docs/POST_DEPLOY_TESTS.md) | 실서버 반영 후 확인 항목 |
| [docs/SHARED_PLATFORM_ARCHITECTURE.md](docs/SHARED_PLATFORM_ARCHITECTURE.md) | 두 가지 확장 방식과 경계, 새 기능 추가 체크리스트 |
| [docs/COST_OPTIMIZATION.md](docs/COST_OPTIMIZATION.md) | 비용 절감 파이프라인 9단계 |
| [docs/CONTEXT_ENGINEERING.md](docs/CONTEXT_ENGINEERING.md) | 저장소 관리 기준과 Akela — 에이전트 컨텍스트 토큰 절감 |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | 로컬 설치 · 서버 배포 · 하위 서비스 통합 |
| [docs/SERVERS.md](docs/SERVERS.md) | 운영 서버에 떠 있는 3개 서버(핵심 앱/Manual Hub/nginx) 각각의 역할과 필수 명령 |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | 작업 복구 · 백업 · 모니터링 |
| [docs/EVALUATION.md](docs/EVALUATION.md) | 벨라룬·VXvue 스킬의 실제 질문과 답변 회귀시험 |
| [docs/AUTOMATION.md](docs/AUTOMATION.md) | 진행 상태 · 사양서/지식 폴더 자동 동기화 · PC 예약 작업과 하루 실행 순서 |
| [docs/modules/daily-qa.md](docs/modules/daily-qa.md) | QA Agent 점검(QA Intelligence Agent) 엔진 구조 · Skill · 서버 설치 · 운영 |
| [docs/SECURITY_AI_AGENT.md](docs/SECURITY_AI_AGENT.md) | QA Agent 점검이 외부 AI 로 보낼 때의 보안 통제와 확인 방법 |
| [SECURITY.md](SECURITY.md) | 비밀정보 취급 규칙 |
| [NEXT_STEPS.md](NEXT_STEPS.md) · [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) | 남은 작업 · 결정 대기 항목 |
