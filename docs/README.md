# 문서 지도

> 상위: [README](../README.md)

무엇을 하려는지에 따라 읽을 문서가 다르다. 아래 표에서 목적을 먼저 고른다.

## 목적별

| 하려는 일 | 볼 문서 |
|---|---|
| 이 프로젝트가 무엇인지 훑기 | [README](../README.md) |
| 정기 보고서·기존 TC의 수정 범위를 검사하고 Skill 배포 후보 생성 | [QA 문서 변경 검사와 배포](qa-legacy-validation.md) |
| VXvue·Bellalun 작업별 지침·응답 크기·원문 선택 조회 | [QA 지침과 조회 응답 크기 관리](qa-context-budget.md) |
| ALM 변경분을 VXvue Main TC에 반영하기 전 승인 셀 대조 | [Main TC 승인 셀 검사](vxvue-main-tc-merge.md) |
| 실제 질문으로 벨라룬·VXvue 스킬 답변과 모델별 품질 비교 | [QA 답변 평가](EVALUATION.md) |
| 클린 PC에서 설치·자료 복원·개발 재개·서버 Skill 갱신 예약 | [클린 PC 재개 절차](CLEAN_PC.md) |
| QA 서버 장애 때 ALM·PLM·VXvue·XIPL·Bellalun을 PC 자료로 이어 쓰기 | [설치·점검](CLEAN_PC.md#qa-서버-장애-시-로컬-전환) · [사양](../specs/qa-client-fallback.md) · [구현 계획](superpowers/plans/2026-11-24-qa-client-fallback.md) |
| 매뉴얼 검색 조건 공유·본문 검색·색인 갱신 | [Manual Hub](../services/qa-manual-hub/README.md) · [검색 개선 계획](superpowers/plans/2026-11-06-manual-hub-search.md) · SPEC의 REQ-HUB-008과 TEST-HUB-008 |
| Bellalun 공용 서버 설치·조회·ALM 사양과 지침 동기화 | 앱 안 `/static/skills/bellalun/index.html` · [운영 절차](BELLALUN_SHARED.md) · [사양](../specs/bellalun-shared.md) · [구현 계획](superpowers/plans/2026-11-03-bellalun-shared.md) |
| **매일 어떤 자동화가 돌고 어디로 보고되는지** | [SPEC 4절](../SPEC.md#4-전체-자동화-흐름) · 설치·실행 확인 결과는 [progress](../progress.md) |
| Claude 한도 알림의 재전송 조건 확인 | [QA Intelligence 사양 REQ-QAINTEL-049](../specs/qa-intelligence.md#req-qaintel-049-한도-알림과-풀린-뒤-이어-하기) |
| 개발 사양·변경 이력·진행 상태 확인 | [SPEC](../SPEC.md) · [CHANGELOG](../CHANGELOG.md) · [progress](../progress.md) |
| VXvue·Bellalun에서 XIPL 공용 문서 읽기 | [XIPL 공용 조회 사양](../specs/xipl-shared.md) · [구현 계획](superpowers/plans/2026-11-03-xipl-shared.md) |
| master 통합·운영 배포 상태 | [진행 상태](../progress.md) · 2026-11-12 Redmine 초안 응답 보완 선택 배포·복구 위치·실제 MCP 확인, 기존 브랜치 통합·배포 이력 |
| 전체 시험 경고·DB 초기화와 남은 확인사항 | [잔여 작업](../NEXT_STEPS.md) · [진행 상태](../progress.md) (2026-10-20 규칙 80절·의존성 경고·Windows 초기화 점검) |
| 화면에서 사양서 읽기·목차와 요구사항 검색 | [HTML 사양서](SPEC.html) · 긴 표와 명령은 줄바꿈하며 작은 화면의 넓은 표는 세로 목록으로 표시 |
| **기능별 사용법을 알기** | [사용 안내](USER_GUIDE.md) → 각 화면의 `사용법` 메뉴 |
| **써 보기** — 로컬에 띄우고 분석 1건 돌려보기 | [배포 가이드 §2–3](DEPLOYMENT.md) → 앱 안 `/qa-agent/guide` |
| **서버에 올리기** | [배포 가이드](DEPLOYMENT.md) |
| **운영 서버에 뭐가 떠 있는지 알기** | [서버 3개 안내](SERVERS.md) |
| **매뉴얼 서버까지 같이 올리기** | [배포 가이드 §8](DEPLOYMENT.md#8-하위-서비스qa-manual-hub를-같은-서버-manual-hub에-붙이기) |
| 점검 입력 크기·실행 전 대기분 안내 | [QA Intelligence 사양 REQ-QAINTEL-040·041](../specs/qa-intelligence.md#req-qaintel-040-분석-입력-크기와-규칙-반복-읽기-줄이기) · [확인 결과](../progress.md) |
| **QA 점검 사용량을 줄이는 단계별 계획** | [사용량 절감 실행 계획](superpowers/plans/2026-10-14-qa-usage-reduction.md) · Sonnet 기본화, AI 없는 대상 확인, 호출 예산, 품질 비교와 단계별 도입(1차 적용 2026-10-14, 이후 진행은 [진행 상태](../progress.md)) |
| **이미 분석한 이슈 재사용·상세 화면 정리·작성자 검색** | [결과 재사용과 화면 정리 계획](superpowers/plans/2026-10-14-qa-result-reuse-and-reading.md) · 기간 확대 시 기존 결과 연결, 실제 작성자 이름, 번호·작성자 필터(설계안) |
| **기능 하나를 자세히 알기** | [QA Agent 점검 엔진](modules/daily-qa.md) · [QA Agent 화면·진행·결과](modules/qa-agent.md) · [QA Intelligence 사양](../specs/qa-intelligence.md)(TC Expected 충돌 분류 포함) · [매뉴얼 개정 검토](modules/manual-review.md) · [QA Manual Hub](../services/qa-manual-hub/README.md) |
| **VXvue Redmine 상세·다중 프로젝트 검색·등록 초안 검증·공용 연결 설정** | [Redmine 읽기 연결과 초안 검증](VXVUE_REDMINE_TOOLS.md) · [사양 REQ-VXVUECHATBOT-016·017·020·021](../specs/vxvue-chatbot.md) · PC 보조 스크립트(영상·증거 수집·환경 정보·등록) [scripts/vxvue_issue_tools](../scripts/vxvue_issue_tools/README.md) |
| **VXvue 챗봇의 동작·근거·첨부·이력 기준** | [챗봇 기능 사양](../specs/vxvue-chatbot.md) · 사용법은 `/vxvue-chatbot/guide` |
| **제작자의 선택 이력·팀 익명 실행 지표·공개용 CSV** | [활용 이력 사양](../specs/vxvue-usage.md) · [구현 계획](superpowers/plans/2026-10-26-vxvue-usage-history.md) · 검증과 운영 미확인 범위는 [progress](../progress.md) |
| **파트원 공용 매뉴얼 검토·한국어 근거 설명·짧은 메모** | [사양 REQ-MANUAL-021~023](../SPEC.md#req-manual-021-공용-매뉴얼-검토-자료와-원문-인용-보고서) · [구조와 적용 범위](modules/manual-review.md) · [개정 계획](superpowers/plans/2026-10-20-manual-review-policy.md) · 원문 상단 표시, 한국어 초안 구분, 최신 지침 조회에서 적용 |
| **Claude Desktop·Claude Code에 VXvue AI 배포하기** | [사양 REQ-VXVUECHATBOT-011~015](../specs/vxvue-chatbot.md) · 입력 없는 설치·CLI 설치 명령·연결 실패 안내는 앱의 `/vxvue-desktop` · 연결된 PC 목록·취소는 `scripts/vxvue_desktop_devices.py` · 한 PC의 Claude·Codex Skill 사본 맞춤은 `scripts/sync_vxvue_local_skill.py` · [구현 계획](superpowers/plans/2026-10-15-vxvue-claude-desktop.md) |
| **설정 탭·한도 알림·분석 상세와 결과 목록 개정(2026-10-15)** | [개정 실행 계획](superpowers/plans/2026-10-15-qa-settings-and-result-revision.md) · 절약 모드 master 병합(완료), 메일 재구성·사용률 기준 호출, 관리자 설정, 상세·목록 재구성(2026-10-15 운영 배포) |
| **ALM 이슈·SRS 변경 리포트(매일 수집·기간 비교·메일)** | [사양 REQ-ALMCHG-001~005](../specs/alm-change-report.md) · [구현 계획](superpowers/plans/2026-10-16-alm-change-report.md) · AI 설정과 상관없는 매 업무일 수집, `/qa-agent/changes` 화면, 변경 리포트 메일, [밀린 변경 분석] |
| **챗봇 미확인 범위·검색 비용 개선** | [실행 계획](superpowers/plans/2026-10-14-chat-evidence-coverage.md) · [운영 검증 기록](verification/2026-10-14-production-integration.md) |
| **Opus medium 챗봇의 사용량 절감 방안** | [절감 계획과 적용 기준](VXVUE_CHATBOT_COST_PLAN.md) |
| **서버형 Skill과 통합 QA 지침 관리하기** | [서버형 지침 관리](VXVUE_SKILL_SYNC_PLAN.md) |
| **VXvue QA 지침을 MD 하나로 관리하기** | [단일 MD 전환 계획](superpowers/plans/2026-10-16-vxvue-single-rule-source.md) · 최신 원문 적용, Rev 고정 해제, 기존 서버 연결 호환·운영 전환 결과 |
| **새 제품을 추가하기** | [새 제품 추가](PRODUCT_ONBOARDING.md) |
| **QA 규칙을 자동화로 어디까지 구현했는지** | [QA Agentic Workflow 구조](QA_AGENT_ARCHITECTURE.md) → 앱 안 `/qa-agent/rules` |
| **2026-10-14 통합 배포와 운영 기능 검증 현황** | [운영 검증 기록](verification/2026-10-14-production-integration.md) |
| **실서버 반영 후 확인하기** | [배포 후 테스트](POST_DEPLOY_TESTS.md) · 챗봇 운영·지식·예약·실제 CLI 확인 결과는 [progress](../progress.md) |
| **할당량 소진 알림 설정** | [배포 후 테스트 §3.8](POST_DEPLOY_TESTS.md) → `scripts/test_notification.py` |
| **현재 AI 실행 경로와 모델을 확인하기** | [QA 점검 구조](QA_AGENT_ARCHITECTURE.md) · [모델 설정 계획](superpowers/plans/2026-10-13-ai-model-settings-ui.md) |
| **옛 추천 평가의 보관 상태 확인** | [추천 평가 종료 안내](EVALUATION.md) |
| **새 기능을 추가하기** | [공용 아키텍처](SHARED_PLATFORM_ARCHITECTURE.md) |
| **AI 비용이 왜 이렇게 설계됐는지** | [비용 절감 설계](COST_OPTIMIZATION.md) |
| **에이전트와 개발할 때 폴더·지식을 어떻게 관리하는지** | [Context Engineering](CONTEXT_ENGINEERING.md) |
| **운영 중 문제 대응** | [운영·백업·모니터링](OPERATIONS.md) |
| **스킬 관리·상세 사용법·업데이트와 개선 문서** | 앱 안 `/static/skills/index.html` · [하위 페이지 유지보수](../app/web/static/skills/AGENTS.md) · [ALM 안내 사양](../specs/alm-skill.md) · 앱 안 `/static/alm-ai/index.html#local-issue-api` · [PLM 안내 사양](../specs/plm-skill.md) · 상세 업무 예시 원본 `deploy/skill-examples.json`, 생성·대조 `py -X utf8 scripts/render_skill_examples.py --check` |
| **Claude 메모리 사용과 캡처 잔존 확인** | [운영 점검](OPERATIONS.md#claude-메모리와-캡처-정리) · [사양 REQ-OPS-005](../SPEC.md#req-ops-005-claude-메모리-점검과-캡처-잔존-정리) |
| **2026-10-13 후속 작업·다른 세션용 프롬프트(서버 실행 오류·진행 표시·남은 일)** | [후속 작업 프롬프트](local/CONTINUE_2026-10-13.md) |
| **2026-10-01 후속 작업·다른 세션용 프롬프트·테스트 페이지 자동 실행** | [후속 작업과 테스트 웹페이지](local/CONTINUE_2026-10-01.md) |
| **AI 모델·추론 정도 화면 설정** | [모델 설정 화면 계획](superpowers/plans/2026-10-13-ai-model-settings-ui.md) · [SPEC REQ-AICALL-007](../SPEC.md) (서버 안에서만 저장, 외부는 읽기 전용) |
| **등록된 Excel 사양서 읽기** | [SPEC REQ-PARSE-010](../SPEC.md) · 등록·동기화된 XLSX의 모든 시트·행과 원문 위치를 분석에 사용 |
| **VXvue 챗봇 화면·답변 개선 계획(2026-10-14)** | [챗봇 개선 계획](superpowers/plans/2026-10-14-vxvue-chatbot-ui-improvements.md) · 제목 자동 판단, VP- ID 인용, 진행 카드, 사용량 표시, 지식 상태 토글, 미확인 범위 원인 |

| **분석 결과 설명 개선 범위(2026-10-14)** | [분석 결과 설명 계획](superpowers/plans/2026-10-14-finding-explanation.md) |
| **2026-10-02 자동 분석 간소화·TC 수동 점검 작업 계획** | [핵심 분석 전환 계획](superpowers/plans/2026-10-02-qa-agent-core-analysis.md) · 최신 검증 결과는 [progress](../progress.md) |
| **사양서·지식 폴더 자동 동기화 설정, PC 예약 작업 확인** | [자동화 아키텍처 §7](AUTOMATION.md) · 10-19 평일 03:30 변경·중단 작업 재개 확인은 [progress](../progress.md) |
| **비밀정보 취급 규칙** | [SECURITY.md](../SECURITY.md) |
| **운영 서버 반영 계획(2026-10-02 서버 상태·배포·되돌리기, 미실행)** | [운영 서버 반영 계획](local/DEPLOY_PLAN_2026-10-02.md) |
| **운영 서버 주소·경로·재기동 절차(사내 정보)** | [운영 로컬 메모](local/OPERATIONS_LOCAL.md) · 2026-09-09 노출 사고 기록은 [보안 사고 메모](local/SECURITY_INCIDENT_2026-09-09.md). 비공개 저장소에만 있다 |
| **AI 제공자(Claude CLI / Gemini) 바꾸기** | [SPEC REQ-AICALL-005](../SPEC.md) → `config.yaml` 의 `ai.provider` |
| **QA Agent 점검을 서버에 설치·운영하기** (일일·주간·중지·공휴일·한도·기간 실행) | [QA Agent 점검 엔진](modules/daily-qa.md) |
| **AI 점검의 보안 통제를 설명하기** | [AI 점검 보안 통제](SECURITY_AI_AGENT.md) |

## 사용법은 앱 안에 있다

기능별 사용법은 문서가 아니라 **앱 화면 안**에 둔다. 화면이 바뀌면 같이 바뀌어야 하기
때문이다.

| 주소 | 내용 |
|---|---|
| `/` | 허브 — 기능 선택. 모든 화면 위쪽의 공통 메뉴로도 기능 사이를 옮겨 간다(SPEC REQ-WEB-007) |
| `/qa-agent/guide` | QA Agent 사용법 (대시보드·기간별 결과·변경사항 점검하기·중단·자동 점검 모드·한도 안내) |
| `/vxvue-chatbot/guide` | VXvue AI 챗봇 사용법 (대화·첨부 10개·근거·갱신 상태) |
| `/manual-review/guide` | 매뉴얼 개정 검토 사용법 |
| `/knowledge/guide` | Knowledge 사용법 (제품 상태 보기, 자동·수동 자료, 파일 교체, 문제 상태 대처, 새 제품 추가) |
| `/cost-dashboard/guide` | AI 사용량 사용법 (지표 해석, 절감 기법) |
| `/qa-agent/rules` | 규칙 절별 구현현황과 Skill별 규칙 주입량 |
| `/manual-hub/` | 매뉴얼 서버 (하위 서비스) |
| `/config/status` | API Key 설정 여부와 일일 토큰 사용량 (Key 값은 반환하지 않음) |

`/guide`는 하위 호환용으로 남아 있으며 `/qa-agent/guide`로 연결된다.

## 전체 문서 목록

### 저장소 루트

| 문서 | 내용 |
|---|---|
| [README.md](../README.md) | 프로젝트 소개, 구성, 설계 배경 |
| [SECURITY.md](../SECURITY.md) | API Key·비밀정보·운영 서버 취급 규칙 |
| [HANDOFF.md](../HANDOFF.md) | 작업 인수인계 기록 |
| [NEXT_STEPS.md](../NEXT_STEPS.md) | 남은 작업 (우선순위 순) |
| [OPEN_QUESTIONS.md](../OPEN_QUESTIONS.md) | 결정이 필요한 항목 |
| [AGENTS.md](../AGENTS.md) | AI 에이전트 작업 규칙의 단일 원본 (`CLAUDE.md`가 이 파일을 import) |

### `docs/` — 설계와 운영

| 문서 | 내용 |
|---|---|
| [REQUIREMENTS_AND_FUNCTIONAL_SPEC.md](REQUIREMENTS_AND_FUNCTIONAL_SPEC.md) | 과거 화면 사양 기록(현재 동작 기준은 SPEC) — 화면 단위 사양번호(`01-03` 등), 진입경로·버튼동작·스크린샷 포함 |
| [REQUIREMENTS_AND_FUNCTIONAL_SPEC.html](REQUIREMENTS_AND_FUNCTIONAL_SPEC.html) | 위 과거 화면 기록을 사이드바 목차·뱃지·스크린샷 프레임을 입혀 보기 좋게 렌더링한 정적 HTML (브라우저로 직접 열람). `.md`를 고친 뒤 `python scripts/build_spec_html.py`로 재생성 |
| [SPEC.html](SPEC.html) | 공통 키트 기준 사양(`../SPEC.md`)과 변경 이력을 사람이 읽기 쉽게 만든 페이지. `SPEC.md`나 `CHANGELOG.md`를 고친 뒤 `node .project-check/render-spec-html.js .`로 재생성 |
| [SPEC_CODE_MISMATCH.md](SPEC_CODE_MISMATCH.md) | `SPEC.md` 와 코드가 다른 곳 목록. 항목마다 코드를 고칠지, 사양을 고칠지, 사용자가 정할지를 적는다. 고친 항목 아래에는 `해결 <날짜>:` 줄이 붙는다 |
| [SHARED_PLATFORM_ARCHITECTURE.md](SHARED_PLATFORM_ARCHITECTURE.md) | 두 가지 확장 방식(모듈 / 하위 서비스), 경계, 추가 체크리스트 |
| [COST_OPTIMIZATION.md](COST_OPTIMIZATION.md) | LLM 호출을 줄이는 흐름, 일일 점검 실측·재시도 수정과 다음 절감 방안 |
| [CONTEXT_ENGINEERING.md](CONTEXT_ENGINEERING.md) | 저장소 관리 기준과 Akela — 작업별 지식 주입으로 컨텍스트 토큰 절감 |
| [DEPLOYMENT.md](DEPLOYMENT.md) | 로컬 설치부터 서버 배포, 실행 중인 작업 차단·재시작, 하위 서비스 통합, 한도 증거·PC 예약 확인까지 |
| [SERVERS.md](SERVERS.md) | 운영 서버에 떠 있는 3개 서버 프로그램(핵심 앱/Manual Hub/nginx)이 각각 무엇을 하는지, 필수 명령 |
| [OPERATIONS.md](OPERATIONS.md) | 작업 복구, 백업과 보관 기간(배포 전 백업 이름 규칙), 상태 모니터링 |
| [EVALUATION.md](EVALUATION.md) | 벨라룬·VXvue 스킬 회귀시험, 최신 사양서 선택, 게시 전 비교 |
| [AUTOMATION.md](AUTOMATION.md) | 진행 상태 SSE, 사양서·지식 폴더 자동 동기화(PC 예약 작업), 하루 실행 순서, 보고서 구조 |
| [SRS 수집 통합 설계](superpowers/specs/2026-10-13-srs-collection-design.md) · [실행 계획](superpowers/plans/2026-10-13-srs-collection.md) | ALM 수집기의 핵심 앱 통합 범위, PDF 접근 권한·최종 배포 검증, 실패 복구와 운영 전환 |
| [SECURITY_AI_AGENT.md](SECURITY_AI_AGENT.md) | QA Agent 점검이 외부 AI 로 보낼 때의 보안 통제와 확인 방법 |
| [modules/daily-qa.md](modules/daily-qa.md) | QA Agent 점검(QA Intelligence Agent) 엔진 구조, 분석 5종·Skill, 제품별 분리, 서버 설치, 설정, 운영 |
| [USER_GUIDE.md](USER_GUIDE.md) | 기능별 사용 안내 — 어느 기능을 언제 쓰는지, 무엇을 보장하는지 |
| [QA_AGENT_ARCHITECTURE.md](QA_AGENT_ARCHITECTURE.md) | 구조 분석 · 목표 아키텍처 · RAG/DB/Metadata/Skill/Routing/Security/Audit 설계 · 변경 탐지 점검과 공유하는 것(17절) |
| [PRODUCT_ONBOARDING.md](PRODUCT_ONBOARDING.md) | 새 제품 추가 — 설정 파일·출처 프로필, 파일명 규약, 리비전 판별, QA Agent 점검 연결(Polarion·필드·연구소 결과 매핑·예약·Baseline), 코드 변경 없이 편입 |
| [POST_DEPLOY_TESTS.md](POST_DEPLOY_TESTS.md) | 실서버 반영 후 확인 항목 (로컬에서 확인 불가한 것만) |

### `docs/modules/` — 기능별 상세

| 문서 | 내용 |
|---|---|
| [qa-agent.md](modules/qa-agent.md) | QA Agent 화면·실행 상태·결과·공용 자료와 폐기 경계 |
| [manual-review.md](modules/manual-review.md) | 매뉴얼 개정 검토 — 흐름, Human Review Gate, 설정 |

### `services/` — 하위 서비스

| 문서 | 내용 |
|---|---|
| [qa-manual-hub/README.md](../services/qa-manual-hub/README.md) | 매뉴얼 서버 전체 (설치·운영·데이터 모델·보안) |
| [qa-manual-hub/docs/USERGUIDE.md](../services/qa-manual-hub/docs/USERGUIDE.md) | 매뉴얼 서버 사용자·관리자 안내 |

### AI 에이전트용 Knowledge (`knowledge/`)

`akela compile`이 작업 종류에 맞는 부분만 골라 컨텍스트로 주입하는 지식 베이스다. 사람이
읽어야 하는 문서는 위 표에 있고, 이쪽은 에이전트가 쓴다. 동작 방식은
[Context Engineering](CONTEXT_ENGINEERING.md)에 정리했다.

| 파일 | 범위 (scope) |
|---|---|
| `project-overview.md`, `workflow.md` | 모든 작업에 공통 (`all`) |
| `core-architecture.md`, `core-ai-integration.md` | 핵심 앱 코드 작업 (`core-development`) |
| `core-web-ui.md` | 화면 작업 (`web-ui`) |
| `core-testing.md` | 테스트 작업 (`testing`) |
| `core-deployment.md` | 배포·운영 (`deployment`) |
| `qa-agent-*.md` | QA Agent (`qa-agent-dev`) · 제품 지식 자산 (`product-knowledge`) |
| `core-documentation.md` | 문서 작업 (`documentation`) |
| `manual-hub-*.md` | 하위 서비스 QA Manual Hub (`manual-hub-dev` / `-auth` / `-ui` / `-deploy` / `-backup`) |

제출용 Word 기본 양식과 생성 기준은 [챗봇 기능 사양](../specs/vxvue-chatbot.md#req-vxvuechatbot-018-제출용-word-기본-양식)을 따른다. 사용법은 앱의 /vxvue-chatbot/guide에 있다.
