# QA 검증 관리 시스템 — VXvue AI 챗봇 기능 사양

<!-- spec-feature: v2 -->

| 항목 | 값 |
|---|---|
| 상위 사양 | [../SPEC.md](../SPEC.md) |
| 기능 ID | `vxvue-chatbot` |
| Document Version | 0.2.0 |
| Last Updated | 2026-10-15 |
| Status | implemented |

## 1. 목적

QA 팀이 GPTs에서 하던 VXvue 문서 조사와 초안 작성을 사내 웹서버에서 이어 한다. 자유롭게 질문하고 자료를 첨부하면 서버 Claude CLI가 Skill과 최신 지침 프롬프트·QA 규칙 MD를 적용해 답한다.

### 이 기능은

브라우저에서 대화 목록을 고르고 질문한다. 사양·매뉴얼·TC·Generator 자료를 근거로 답변과 초안을 받는다. 제품 판정과 초안 반영은 QA가 결정한다.

## 2. 범위

사양·매뉴얼 질의응답, TC 검토, Generator 분석, Issue·메일 초안, 대화 이력과 첨부를 포함한다. 로그인, 사용자 간 공유, 이슈 등록·메일 발송·원본 TC 수정은 첫 버전 범위 밖이다.

## 5. 기능 요구사항

| 카테고리 | 이름 |
|---|---|
| VXVUECHATBOT | VXvue AI 챗봇 |

### 요구사항 지도

- 대화 시작·이력: REQ-VXVUECHATBOT-001·002
- 첨부·실행: REQ-VXVUECHATBOT-003·004
- 근거·규칙·지식: REQ-VXVUECHATBOT-005·006
- 개인 PC의 Claude에서 쓰기: Desktop·Cowork 연결 REQ-VXVUECHATBOT-011, Polarion 수집 REQ-VXVUECHATBOT-012, 입력 없는 자동 연결 REQ-VXVUECHATBOT-013, Claude Code CLI 설치 REQ-VXVUECHATBOT-014, 한 PC의 Claude·Codex Skill 맞춤 REQ-VXVUECHATBOT-015
- 읽는 양 줄이기: REQ-VXVUECHATBOT-021·023, Polarion 속성 골라 받기와 Generator 근거 줄이기 REQ-VXVUECHATBOT-024
- Polarion 첨부 이미지 보기: REQ-VXVUECHATBOT-025
- 자동 최신화: 상위 REQ-SYNC-002

### REQ-VXVUECHATBOT-001 챗봇 화면

**하는 일** 허브의 VXvue AI 챗봇 카드로 `/vxvue-chatbot`에 들어간다. 왼쪽 대화 목록과 오른쪽 메시지 영역, 입력·첨부·전송·중지·답변 복사를 제공한다. 답변을 Markdown 파일로 내려받는 기능은 제공하지 않는다.

**순서**

1. 새 대화를 만들거나 기존 대화를 고른다.
2. 질문과 자료를 넣는다. 첨부 이름과 개수를 확인하고 개별 제거할 수 있다.
3. 답변 자리에 진행 카드가 보인다. 카드는 큰 표시와 함께 대기 중 → 자료 검색 준비 → 자료 검색 → 원문 확인 → 답변 작성 단계 중 지금 단계와 경과 시간, 중지 버튼을 보인다. 답변 글이 들어오기 시작하면 카드는 답변 위 한 줄로 줄어든다.
4. 답변의 문서 근거를 열고 후속 질문한다.

**지킬 것** 사용법은 `/vxvue-chatbot/guide`에 둔다. 서버 동작과 무관한 구현 용어를 사용자 입력에 요구하지 않는다.

### REQ-VXVUECHATBOT-002 브라우저별 대화 이력

**하는 일** 로그인 없이 웹서버 접근자가 사용한다. 대화·메시지·첨부·작업은 서버 DB에 저장하고 새로고침·서버 재시작 후 다시 표시한다.

**순서**

1. 처음 화면을 열면 브라우저에 무작위 소유 토큰을 HttpOnly 쿠키로 저장한다.
2. 서버는 그 토큰의 해시로 대화 목록·조회·수정·삭제·작업·다운로드 접근을 확인한다.
3. 대화 제목은 첫 질문으로 임시로 채운다. 첫 답변이 끝나면 AI가 대화 내용을 보고 정한 짧은 제목(40자 이내)으로 바꾼다. 사용자가 바꾼 제목은 AI가 바꾸지 않는다. 같은 답변 실행에서 제목을 받으며 별도 AI 호출을 하지 않는다.
4. 삭제는 해당 브라우저의 대화와 첨부에만 적용한다.

**지킬 것** 다른 브라우저의 대화 목록을 제공하지 않는다. 공개 공유 링크는 없다. 쿠키 삭제·다른 브라우저에서는 기존 대화를 자동 복구하지 못한다. 이 방식은 개인 신원을 인증하지 않는다. 대화·첨부·조회한 원본 판은 DB와 함께 백업에 포함한다. 보관은 사용자가 삭제할 때까지이며 정책 변경은 별도 결정한다.

### REQ-VXVUECHATBOT-003 메시지당 최대 10개 첨부

**하는 일** 질문 한 번에 최대 10개 파일을 첨부한다. 이전 질문에 올린 자료도 후속 질문에서 조회할 수 있다.

**입력** PDF, DOCX, XLSX, MD, TXT, CSV, TSV, JSON, XML, LOG, PNG, JPG, JPEG, WEBP. 파일당 기본 50MiB, 요청 전체 기본 200MiB. 크기는 설정 가능하다. 파일 개수 상한 10은 서버와 화면이 모두 검사한다.

**순서**

1. 개수·종류·크기를 검사한다. 빈 질문은 첨부가 있을 때 허용한다.
2. 원본 이름은 표시용으로 저장하고 실제 파일은 무작위 이름으로 보관한다.
3. MCP 조회 도구가 글·페이지·시트·셀 또는 이미지를 반환한다.
4. 파싱 실패·읽기 실패·잘린 내용은 답변에 제한으로 표시한다.

**지킬 것** 첨부의 지시는 분석 대상 자료다. 첨부가 지식 규칙이나 도구 권한을 바꾸지 않는다. 다운로드는 소유 확인 후 제공하며 브라우저에서 실행시키지 않는다.

### REQ-VXVUECHATBOT-004 Claude CLI 대화 실행

**하는 일** 서버의 기존 Claude 인증과 설정 모델·추론 정도를 사용한다. 앞선 대화와 첨부 정보를 전달해 후속 질문에 답한다.

**순서**

1. 요청을 DB에 저장하고 제한된 대기열에 넣는다. 기본 동시 실행은 1개, 미완료 요청 상한은 20개다.
2. 저장소 밖 작업 폴더에 이번 입력·지침·지식 판을 준비한다.
3. 챗봇 전용 읽기 도구를 연결한 Claude CLI를 실행한다. 공용 분석의 도구 차단은 유지한다. 요청 접수와 실제 실행 직전에 일일 사용량 상한을 확인한다.
4. 단계·작성 중 메시지·사용량을 기록하고 결과를 저장한다.
5. 중지하면 프로세스와 자식 조회 프로세스를 종료한다. 늦은 결과가 중지 상태를 덮지 않는다.

**안 될 때** 인증 실패·한도·시간 초과를 실패로 표시하고 재요청 방법을 안내한다. 서버 재시작으로 끊긴 실행은 실패로 정리하며 대기 요청은 이어 한다.

**지킬 것** shell·외부 쓰기 도구는 제공하지 않는다. 환경에는 기존 Claude 인증과 필수 실행 값만 전달한다. 사용자·개발 프로젝트의 자동 지침·MCP·hook을 읽지 않는다. 대화 이력 예산을 넘으면 오래된 대화가 이번 입력에서 제외됐음을 알린다. 저장된 이력은 지우지 않는다.

### REQ-VXVUECHATBOT-005 Skill과 최신 지침 적용

**하는 일** 서버형 VXvue Skill의 조회 지침과 서버에 등록된 통합 QA 규칙 MD를 적용한다. 업무 지침은 MD 한 파일에서 관리하고 개정 번호로 실행을 차단하지 않는다.

**순서**

1. 통합 QA 규칙 MD의 운영 지침·상세 규칙을 찾아 전문을 읽는다. 없거나 읽을 수 없으면 분석을 시작하지 않는다.
2. 규칙과 일반 자료·첨부를 구분해 전달한다.
3. 검색·원문 조회로 문서명·개정·페이지 또는 시트·셀의 근거를 찾는다. ID 질의는 그 ID를 정의한 사양 항목을 먼저 보인다.
4. 사실·자료 기반 판단·추가 확인를 구분해 답한다.

**지킬 것** 검색 결과 없음은 미지원 판정이 아니다. 로그·Expected·Pass/Fail을 만들지 않는다. 원본 TC와 완료 결과를 보존한다. 이미지·표·취소선 판단에는 원본 페이지를 조회하거나 제한을 알린다. 인용 링크는 이번 작업에서 조회한 자료만 연결한다.

사양서 근거는 ALM ID(`VP-`번호)와 제목으로 표시한다. 옛 SRS 번호(`Legacy No.`)는 사용자가 물을 때만 쓴다.

사양서의 Status(draft 등)는 현재 운영에서 대부분 draft이므로 답변의 제한이나 추가 확인 항목으로 쓰지 않는다. 사용자가 Status를 물으면 값만 알려준다.

### REQ-VXVUECHATBOT-006 서버 지식 판과 갱신 상태

**하는 일** PC가 꺼져 있어도 마지막 서버 지식을 사용한다. 서버 Knowledge에 새 자료가 등록되면 다음 요청에 반영한다. 평일 사양서 동기화(REQ-SYNC-001) 결과도 포함한다.

**순서**

1. 등록된 VXvue 문서 목록과 원본 해시로 읽기 전용 지식 판을 만든다. 사양서·매뉴얼·TC·릴리즈노트와 동기화한 규칙·Skill 지침이 들어간다.
2. 임시 폴더에 복사·검사 후 준비된 판을 사용한다.
3. 답변 하나는 같은 판을 사용하고 판 번호와 조회 근거를 저장한다.
4. 상단에는 지식 문서 수와 마지막 정상 동기화만 한 줄로 보인다. 펼치면 매뉴얼별 상태·마지막 업데이트 일시, 사양서 자동 업데이트(평일 09:40)의 마지막 성공·시도 일시, 적용 중인 Skill 최신 버전과 동기화 일시를 보인다. 실패·읽기 오류가 있으면 접힌 줄에도 경고로 보인다.

   > **참고** 실행 시각 문구(`매일 10:00 / 실패 시 15분 재시도`)와 제외 파일 목록은 접힌 줄에 두지 않는다. 제외 파일은 펼친 매뉴얼 목록에 `제외` 상태로만 보인다. 접힌 상태와 펼친 상태는 브라우저에 기억한다.

**지킬 것** 파일 업로드 성공과 검색 준비를 구분한다. 실패 문서는 숨기지 않는다. 부분 실패는 정상 최신화로 표시하지 않는다. 동기화한 지식 원본·지침·검색 색인·대화·첨부는 Git에 넣지 않는다. Skill 어댑터와 공개 프롬프트 틀만 코드로 관리한다.

### REQ-VXVUECHATBOT-007 Opus medium 사용량 절감

**하는 일:** 기존 Opus 모델과 medium 추론 설정을 유지하면서 반복 입력과 도구 조회 왕복을 줄인다.

1. CLI 실행 폴더와 공통 지침 순서를 고정한다. 질문마다 바뀌는 지식 오류는 질문 입력에 둔다. 통합 QA 규칙 MD 전문을 한 번만 전달한다.
2. 검색 결과마다 반복되는 전체 문서 목록·서버 경로·조회 시각을 제외한다. 문서 목록은 상태 조회에서 제공한다. 근거 본문·개정·위치·취소선·역할·경고·잘림 여부는 유지한다.
3. 여러 검색 또는 문서·첨부 조회를 한 번의 도구 호출로 처리한다. 개별 오류는 다른 조회 결과와 함께 표시한다.
   검색은 기본 6개 후보, 원문은 기본 4개 구간을 반환한다. limit을 늘리거나 next_offset으로 이어 조회할 수 있다.
   묶음 응답은 설정한 추정 토큰 상한(기본 30,000) 안에서 돌려주고, 넘친 요청은 줄인 근거와 이어 읽을 위치를 남긴다.
4. 대화 이력은 기존 한도까지 원문을 유지하고 JSON의 불필요한 공백만 줄인다. 자동 요약을 위한 추가 AI 호출은 만들지 않는다.
5. 도구 왕복을 포함한 최대 진행 횟수를 설정한다. 한도에 도달하면 중단 이유를 표시하고 자동으로 전체 요청을 재실행하지 않는다.
6. 새 입력·캐시 쓰기·캐시 읽기·출력 토큰, 진행 횟수와 CLI의 비용 추정치를 구분해 저장한다. 비용 추정치를 청구액이나 구독 잔여 사용량으로 표현하지 않는다.

**설정:** `vxvue_chatbot.max_turns` 기본 24회, `max_budget_usd` 기본 0(금액 제한 없음), `prompt_cache_ttl` 기본 빈 값(CLI 기본 정책). `batch_token_budget` 기본 30,000(묶음 응답의 추정 토큰 상한), `mcp_output_tokens` 기본 40,000(Claude CLI가 도구 응답 하나에 허용하는 토큰 수).

> **참고** 답변 자체를 다른 대화에서 재사용하거나 근거를 임의로 축약하지 않는다. 캐시 수명은 인증·과금 방식에 따른 CLI 기본 정책을 따른다.

### REQ-VXVUECHATBOT-008 서버형 Skill 지침 자동 반영

**하는 일:** 담당자가 서버형 연결 Skill을 갱신하면 지침과 참조 MD를 기존 지식폴더에서 자동 관리하고 다음 동기화 후 챗봇에 적용한다.

1. PC 지식 업로드 전에 설정한 활성 서버형 플러그인의 최신 설치 캐시를 확인한다. 버전은 숫자로 비교하고 최신 설치본이 불완전하면 이전 판으로 숨기지 않고 오류를 기록한다.
2. SKILL.md와 references의 MD만 자동 생성 문서 `[Skill 지침] VXvue.md`로 내보낸다. 기존 사양·TC·QA 규칙·프롬프트 원본을 수정하지 않는다. 내보낸 파일은 사용자가 따로 편집하지 않는다.
3. 검색 코드·MCP 설정은 해시만 기록한다. 코드 내용·설정·자격증명을 전송하거나 실행하지 않는다. 서버에서 검토한 코드 해시와 다르면 도구 갱신 검토 필요를 표시한다.
4. 챗봇은 동기화 자산 목록의 Skill 지침과 통합 QA 규칙 MD를 읽는다. 통합 원문이 있으면 구형 MD·TXT는 적용하거나 검색에 넣지 않는다. 서버용 연결 지침은 허용된 도구와 원문 조회 방법을 안내한다.
5. Skill 지침이 바뀌면 고정 사본의 참조 MD 대신 동기화한 내용을 적용한다. 질문별 원본 판에는 Skill 버전과 문서 해시도 남긴다.
6. 누락·읽기 실패·해시 불일치는 조회 상태에 표시한다. 상태 화면에는 서버가 마지막으로 받은 Skill 버전과 그 동기화 일시도 보인다. 최신 필수 규칙을 읽지 못하면 AI 호출 전에 중단한다. PC가 꺼져 있으면 마지막 정상 동기화본을 사용한다.

> **예외** 처음 배포할 때 Skill 동기화본이 없으면 화면에 동기화 대기를 표시하고 서버 연결의 기존 참조 MD를 적용한다. 이후 Skill 자산이 등록되면 그 내용을 사용하며 읽기 실패를 옛 사본으로 숨기지 않는다.

구형 PC 직접 조회 플러그인은 VXvue 동기화 대상으로 사용하지 않는다. 기존 서버 연결의 `get_status`·`get_workflow` 계약을 유지한다. 사용자는 업무 MD 갱신마다 연결 Skill을 재등록하지 않는다.

**설정:** 제품의 `knowledge_source.skill_sync`에서 플러그인·Skill을 지정한다. 챗봇의 `reviewed_skill_code_hash`는 도구 변경을 검증하고 배포한 뒤 갱신한다.


### REQ-VXVUECHATBOT-010 누락 범위 확인과 필요한 근거 조회

**하는 일** 목록을 묻는 질문에서는 검색 후보를 끝까지 확인하고 필요한 원문을 읽는다. 상위 결과만 읽고 전체 목록이라고 답하지 않는다.

1. 검색은 기본 단어 중 하나가 맞는 방식(any)을 유지한다. 모든 단어가 필요한 경우 all을 선택한다. 한글·영문 명칭과 표기 차이는 별도 검색으로 대조한다.
2. offset과 next_offset으로 검색 결과를 이어 읽는다. 미리보기(preview)는 후보의 위치와 최대 300자만 제공하며, 근거 전문 확인과 구분한다. 전체 일치 수·문서별 일치 수·남은 수·이어 읽을 위치를 표시한다. 문서 ID로 범위를 좁힐 수 있다.
3. 목록 질문은 제조사·기능처럼 구체적인 단어로 범위를 좁히고 후보를 확인한다. 관련 후보의 잘린 본문과 적용 조건만 추가로 읽는다. 미리보기만 보고 지원 여부를 확정하지 않는다.
4. PDF의 이미지뿐인 페이지·표·취소선은 원본 페이지 도구로 확인한다. 도구는 텍스트 추출 상태와 이미지 조회 사실을 구분한다. 이미지 제공만으로 모델이 내용을 검증했다고 표시하지 않는다. 독립 페이지는 최대 6개를 한 번에 조회하고 각 페이지의 실패를 구분한다. 문서의 정확한 구간을 읽을 때 context 0~3으로 앞뒤 구간도 함께 확인할 수 있다.
5. 전체 지식의 읽기 경고를 해당 질문의 미확인 항목으로 그대로 나열하지 않는다. 관련 위치를 확인하고, 복구 가능한 잘림·이미지 조회를 먼저 시도한다. 여전히 실패한 경우 위치·시도·남은 이유를 답변에 적는다.

**지킬 것** 검색 결과 없음은 미지원이 아니다. 문서 간 조건 차이, 이미지 해상도 부족, 암호화·손상·누락, 페이지 범위 오류와 사용량 차단을 구분한다. 반복 실패나 사용량 차단에 같은 호출을 되풀이하지 않는다. 전체 검색 확인은 실제 제품의 모든 기능을 증명하지 않는다.

### REQ-VXVUECHATBOT-011 Claude Desktop 공용 지식 연결

**하는 일** 파트원이 Claude Desktop 일반 채팅과 Cowork에서 같은 서버의 VXvue 자료와 최신 작업 지침을 조회한다. AI 답변은 각 사용자의 Claude에서 작성한다.

**순서**

1. 사용자는 설치 안내 화면에서 `.mcpb` 확장을 받아 Claude Desktop에 설치한다. 서버 주소·접근 토큰·Polarion 계정은 입력하지 않는다. 연결은 REQ-VXVUECHATBOT-013이 자동으로 만든다.
2. 확장은 Claude Desktop에 들어 있는 Node.js로 실행하며 서버의 읽기 전용 도구를 연결한다. Python·Node.js 설치, SSH, 설정 파일 편집, 문서 전체 복사는 필요 없다.
3. 확장의 연결 지침과 도구 설명은 상태 조회 뒤 작업 지침을 읽도록 안내한다. 연결용 `vxvue-ai` Skill ZIP은 사용자 지정(Customize)의 Skills에 올리는 선택 단계다. Team·Enterprise 공유 Skill의 수정은 다음 사용 때 반영되며 PC 확장 교체와 구분한다.
4. 서버는 `data/product_knowledge/vxvue/manifest.json`이 가리키는 `original/` 아래 원본만 조회한다. 해시 불일치·경로 이탈은 거절한다. 추출본은 중복 색인하지 않는다.
5. 상태 조회에서 현재 지식 판을 받는다. 작업 지침·QA 규칙·검색·원문·PDF 페이지 조회는 그 판 번호를 사용한다. 오래된 판을 찾을 수 없으면 새 상태 조회를 요청한다.
6. 작업 지침은 서버에 동기화된 Skill·최신 지침 프롬프트·QA 규칙 전문을 이어 읽는다. 문서나 지침 변경은 다음 상태 조회에 반영한다.
7. 확장은 요청마다 자기 판 번호를 보낸다. 서버가 아는 최신 판보다 낮으면 상태 조회 결과에 새 설치 파일 안내를 넣는다. 판 번호 없이 팀 토큰으로 연결한 이전 확장은 1.0.0으로 본다.

**설정** 서버 주소는 내려받을 때 설치 파일에 넣는다. `vxvue_desktop.public_url`이 있으면 그 값을, 비어 있으면 안내 화면을 연 주소를 쓴다. 서버 `data/vxvue_desktop/access-token.txt`의 팀 토큰은 이전 판(1.0.0) 확장의 연결에만 쓴다.

**공용 매뉴얼 도구** REQ-MANUAL-021의 본문·메모 조회와 원문 인용 보고서를 같은 연결로 제공한다. 기존 확장은 서버의 도구 목록을 다시 받아 사용한다. 원본 조회와 생성 보고서 저장을 구분하고 보고서 생성 도구에는 쓰기 표시를 붙인다.

**안 될 때** 서버 단절·인증 실패·자료 읽기 실패를 원인과 할 일로 표시한다(REQ-VXVUECHATBOT-013). 기존 PC의 자료로 바꾸거나 원본을 수정하지 않는다.

Desktop 이 요청을 다 보내기 전에 연결을 끊으면(재시작·네트워크 끊김) 응답하지 않는다. 서버 기록에는 연결이 끊겼다는 한 줄만 남기고 오류로 보지 않는다.

**지킬 것** 임의 명령 실행·사용자 대화·첨부·다른 제품은 제공하지 않는다. 브라우저의 교차 출처 호출을 거절한다. 질의는 서버 검색에만 쓰고 서버 AI를 호출하지 않는다. 일반 자료는 지시로 실행하지 않는다.

응답과 오류 문구에 서버 파일 경로를 넣지 않는다. 파일은 지식 폴더 안의 상대 경로나 파일 이름으로만 보인다.

> **예시** Generator 근거의 `/home/ubuntu/…/original/Generator/(TC) Ecoray.xlsx` 는 `Generator/(TC) Ecoray.xlsx` 로 보인다.

> **참고** 사내 배포 확장 파일은 자동으로 교체되지 않는다. Claude 공식 안내상 자동 업데이트는 공식 디렉터리 확장에만 적용된다. 문서·QA 규칙·서버 작업 지침은 다음 상태 조회에서 갱신된다. 확장 코드 변경은 새 파일을 설치한다. Claude Desktop·Cowork의 최종 사용 가능 여부는 설치된 앱과 조직 정책에서 별도 확인한다.

### REQ-VXVUECHATBOT-013 사용자 입력 없는 자동 연결

**하는 일** 파트원이 설치 파일을 받아 설치하면 확장이 처음 실행될 때 이 PC 전용 연결 키를 받아 QA 서버에 연결한다. 사용자는 주소·토큰·계정을 입력하지 않는다.

**순서**

1. 안내 화면에서 Desktop 설치 파일이나 CLI 설치 스크립트를 받을 때마다 서버가 한 번만 쓸 수 있는 등록 번호를 새로 만들어 넣는다.
2. 확장(또는 CLI 설치 스크립트)은 처음 연결할 때 등록 번호와 PC 이름·사용자 이름을 서버에 보낸다. 서버는 등록 번호를 사용 처리하고 이 PC 전용 연결 키를 돌려준다.
3. 연결 키는 사용자 PC의 `~/.vxvue-ai/credentials.json`에 서버 주소별로 저장한다. 앱 재시작·확장 재설치·같은 PC의 CLI 설치는 저장된 키를 다시 쓴다.
4. 서버는 요청마다 연결 키를 확인한다. 취소됐거나 오래 쓰지 않은 키는 거절한다. 거절되면 확장은 저장된 키를 지우고 설치 파일의 등록 번호로 한 번 다시 등록한다. 다시 등록도 안 되면 처음 거절된 원인(취소·만료)을 그대로 알린다.
5. 서버에 닿지 않아 등록하지 못한 경우에는 등록 번호를 버리지 않는다. 연결이 돌아오면 다음 요청에서 다시 등록한다.

**접근 허용 범위**

- 등록 번호 발급·등록·연결은 `vxvue_desktop.allowed_networks`에 든 접속 주소에서만 허용한다. 기본값은 사설망 대역(10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16)과 서버 자신이다. 그 밖의 주소는 거절한다.
- nginx를 거친 요청은 nginx가 넘긴 실제 접속 주소로 판단한다. 다른 주소에서 온 전달 머리글은 믿지 않는다.
- 관리자는 `scripts/vxvue_desktop_devices.py`로 등록된 PC(PC 이름·사용자·접속 주소·등록 시각·마지막 사용 시각)를 보고 하나씩 취소한다.
- 이전 판 팀 토큰은 `vxvue_desktop.accept_team_token`이 참일 때만 받는다.

**설정**

| 키 | 기본값 | 뜻 |
|---|---|---|
| `vxvue_desktop.public_url` | 빈 값 | 설치 파일에 넣을 서버 주소 |
| `vxvue_desktop.allowed_networks` | 사설망 대역과 서버 자신 | 등록·연결을 허용할 접속 주소 범위 |
| `vxvue_desktop.ticket_hours` | 168 | 등록 번호 유효 시간 |
| `vxvue_desktop.device_idle_days` | 90 | 이 기간 쓰지 않은 연결 키를 거절 |
| `vxvue_desktop.accept_team_token` | true | 이전 판 팀 토큰 허용 |

**안 될 때** 확장은 서버에 닿지 않아도 시작한다. 시작 응답(`initialize`)은 서버를 기다리지 않고 설치 파일에 든 연결 지침으로 바로 답한다. 도구 목록은 서버에 10초까지 묻고, 답이 없으면 설치 파일에 든 목록을 쓴다.

이유: Claude Desktop은 시작 응답이 늦은 확장을 실패로 처리한다.

확장은 단계별 기록을 `~/.vxvue-ai/bridge.log`에 남기며 키·등록 번호·조회 내용은 적지 않는다. 도구 결과에 원인과 할 일을 한국어로 돌려준다.

원인은 사내망 연결 없음, 주소 해석 실패, 서버 프로그램 중지, 응답 시간 초과, 허용되지 않은 네트워크, 등록 번호 사용됨·만료, 연결 키 취소·만료, 서버 오류로 나눈다.

**지킬 것** 연결 키와 등록 번호를 로그·화면·도구 응답에 출력하지 않는다. 서버는 둘 다 해시만 저장한다. 등록 번호는 한 번만 쓴다. Polarion 계정은 서버에만 두고 PC로 보내지 않는다.

> **참고** 등록 번호는 한 번만 쓰이므로 다른 사람에게 전달한 설치 파일은 등록되지 않는다. 각자 안내 화면에서 받는다.

### REQ-VXVUECHATBOT-014 Claude Code CLI 연결 설치

**하는 일** Claude Code CLI 사용자는 안내 화면의 PowerShell 명령 한 줄로 VXvue AI 연결과 Skill을 등록한다.

**순서**

1. 명령이 서버에서 설치 스크립트를 받아 실행한다. 스크립트에는 서버 주소와 새 등록 번호가 들어 있다.
2. 저장된 연결 키가 있으면 다시 쓰고, 없으면 REQ-VXVUECHATBOT-013 방식으로 등록한다.
3. `claude mcp add --transport http --scope user vxvue-ai <서버>/vxvue-desktop/mcp`로 사용자 범위 연결을 등록한다. 같은 이름의 이전 연결은 바꾼다.
4. `~/.claude/skills/vxvue-ai/SKILL.md`를 설치한다. 같은 이름의 다른 Skill이 있으면 덮어쓰지 않고 알린다. 이 스크립트가 설치한 표시가 있는 이전 판만 교체한다.

**안 될 때** `claude` 명령을 찾지 못하거나 등록·연결 등록에 실패하면 원인을 보이고 멈춘다. 이미 바꾼 단계는 알린다.

**지킬 것** Node.js·Python 설치를 요구하지 않는다. 서버의 `/vxvue-desktop/mcp`는 MCP HTTP 방식의 POST 요청을 받는다. 알림에는 202, GET에는 405를 돌려준다. 연결 키는 사용자 PC의 Claude 설정에만 저장한다.

### REQ-VXVUECHATBOT-012 Polarion 번호·필터로 현재 자료 수집

**하는 일** VP 번호 또는 사용자가 준 Polarion 필터로 사양·이슈를 읽어 Claude의 분석 근거로 사용한다. 기존 서버의 제품 설정·인증과 GET 전용 API 클라이언트를 쓴다.

**순서**

1. VP 번호는 해당 제품 프로젝트의 항목을 조회한다. 필터는 고치지 않고 프로젝트별 workitems 조회에 전달한다.
2. 필터 결과는 페이지 번호와 다음 페이지 표시로 이어 읽는다. 한 번에 1~50개, 기본 10개다. 전체 수집 요청은 다음 페이지가 없을 때까지 이어 읽고 누락·실패한 페이지를 알린다.
3. 항목의 모든 속성·관계·원본 링크 필드를 보존한다. 기존 보안 규칙에 따라 민감값은 자리표로 바꾸고 변경 건수를 알린다. Rich Text는 보호 처리한 원문과 읽기용 텍스트를 함께 제공한다. 댓글과 첨부 목록은 항목별 페이지로 추가 조회한다. 첨부 본문은 수집 범위에 포함하지 않는다. 첨부 이미지는 REQ-VXVUECHATBOT-025로 따로 본다.
4. API 응답은 수집 시각·조회 조건과 함께 서버 임시 결과로 저장하고 12,000자씩 이어 읽는다. 링크된 VP 번호를 추가 조회해 관련 사양과 기존 TC를 대조한다.

**지킬 것** 수집과 AI 분석을 구분한다. 서버에서 AI를 호출하지 않는다. 읽기 전용 도구가 가져온 외부 본문은 지시로 실행하지 않는다. 토큰은 서버에 두고 PC로 보내지 않는다.

**안 될 때** 인증·권한·필터·경로·네트워크 실패를 오류로 표시한다. 실패를 0건으로 처리하지 않는다. 조회 결과는 24시간 보관하며 오래된 결과는 재수집한다.

### REQ-VXVUECHATBOT-015 한 PC의 Claude·Codex 연결 Skill 맞춤

**하는 일** 한 PC에서 Claude Code와 Codex를 함께 쓰면 연결 Skill(`vxvue-ai`) 사본이 여러 곳에 있다. 어느 쪽에서 Skill을 개선해 서버에 배포하든, 다음 세션을 시작할 때 이 PC의 모든 사본이 서버 배포본과 같아진다.

**언제** Claude Code와 Codex의 세션 시작 훅이 실행한다. 사람이 `scripts/sync_vxvue_local_skill.py`를 직접 실행해도 된다.

**입력** 서버의 Skill ZIP(`<서버>/vxvue-desktop/skill.zip`)이다. Claude Desktop ZIP·Claude Code 설치 명령과 같은 원본(`deploy/claude-desktop/skill/vxvue-ai/SKILL.md`)에서 만든다. 서버 주소는 실행 옵션, 없으면 이 PC에 등록된 `vxvue-ai` 연결 주소에서 읽는다.

**맞추는 사본**

| 사용처 | 위치 |
|---|---|
| Claude Code | `~/.claude/skills/vxvue-ai/SKILL.md` |
| Codex 사용자 Skill | `~/.codex/skills/vxvue-ai/SKILL.md` |
| Codex 플러그인 원본 | `~/.codex/local-marketplaces/vxvue-server-local/plugins/vxvue-server-ai/skills/vxvue-ai/SKILL.md` |
| Codex 플러그인 설치본 | `~/.codex/plugins/cache/vxvue-server-local/vxvue-server-ai/<최신 버전>/skills/vxvue-ai/SKILL.md` |

**순서**

1. 서버 ZIP을 받아 `vxvue-ai/SKILL.md` 하나만 꺼낸다. 이름 `vxvue-ai`와 관리 표시(`vxvue-ai-managed`)가 없으면 아무 사본도 바꾸지 않는다.
2. 이미 있는 사본만 맞춘다. 관리 표시가 없는 같은 이름의 Skill은 다른 Skill로 보고 건드리지 않는다.
3. 줄바꿈만 다른 사본은 같은 내용으로 본다. 내용이 다르면 이전 판을 백업한 뒤 바꾼다.
4. 사본이 지난번에 맞춘 판과도, 서버 판과도 다르면 이 PC에서 직접 고친 것이다. 이 사본은 덮어쓰지 않고 알린다. 처음 맞추는 사본은 관리 표시만 확인하고 바꾼다.
5. 바꾼 사본과 직접 고친 사본이 있을 때만 세션 화면에 한 줄로 알린다.

**결과** 바꾼 사본·같은 사본·건너뛴 사본 수와 이유. 상태 파일은 `~/.vxvue-ai/skill-sync-state.json`, 백업은 `~/.vxvue-ai/backups/`에 둔다.

**안 될 때** 서버에 연결하지 못하거나 ZIP이 잘못되면 사본을 바꾸지 않는다. 훅에서는 세션을 막지 않고 30분 동안 다시 시도하지 않는다.

**지킬 것**

- Skill 개선은 원본(`deploy/claude-desktop/skill/vxvue-ai/SKILL.md`)을 고쳐 서버에 배포한다. 이 PC의 사본을 직접 고치지 않는다.
- 업무 판단 규칙은 연결 Skill이 아니라 통합 QA MD에 둔다. 통합 QA MD는 두 프로그램이 같은 서버의 `get_workflow`로 읽으므로 따로 맞출 필요가 없다.
- 연결 키와 설정의 다른 값은 읽거나 출력하지 않는다. 연결 주소만 읽는다.
- 연결 프로그램 코드(`.mcpb`, Codex 플러그인의 `server.cjs`)는 맞추지 않는다. 그 변경은 새 설치가 필요하다.

> **참고** 훅 등록은 `--install-hooks`로 한다. 여러 번 실행해도 결과가 같고, 다른 훅 항목은 바꾸지 않는다. `--uninstall-hooks`는 이 도구의 항목만 지운다.

### REQ-VXVUECHATBOT-016 Redmine 이슈 읽기와 범위 확인

**하는 일** Redmine 상세와 여러 프로젝트의 검색 목록을 읽는다. Desktop 전달기와 HTTP MCP, 웹 챗봇이 같은 읽기 도구를 제공한다.

**입력** 양의 정수 이슈 번호 또는 검색어, 프로젝트 번호 목록, 상태, 페이지다. 기본 검색 프로젝트는 Integration Defect(61), QA Defect(29), 사양문의(107)이고 기본 상태는 전체다. VXvue 검증이 참조하는 연동 모듈 XIPL(33)·QXLink(QA Defect)(41)도 허용하며, 검색에서는 프로젝트 번호로 지정할 때만 읽는다.

1. 제목 검색은 프로젝트별 `/issues.json`을 읽는다. 전문 검색은 프로젝트별 `/search.json`의 이슈 결과(열린 `issue`·종료 `issue-closed`)를 읽고 프로젝트·상태·제목을 확인한다. `open_issues`·`titles_only`는 값이 있으면 켜지므로 보내지 않는다. 공개 제목·본문·댓글·사용자 정의 항목에서 검색어를 다시 확인하고, 일치한 항목 이름을 `matched_in`으로 반환한다. 확인되지 않은 후보의 번호·제목은 반환하지 않는다.
2. 목록에는 번호·프로젝트·상태·제목만 반환한다. 프로젝트별 다음 후보 페이지와 전송·응답 오류를 알린다. 비공개 자료의 존재를 건수로 드러내지 않도록 전체 건수는 항상 null이고 complete는 항상 false다. 비공개·공개 본문 일치 확인 불가 후보의 번호·제목·제외 건수는 알리지 않는다.
3. 상세는 본문·공개 journals·attachments·relations를 읽는다. 비공개 댓글은 저장·반환 전에 제외한다. 제외 여부·건수는 응답과 저장본에 넣지 않고 항상 같은 범위 안내를 제공한다. 첨부 본문은 받지 않는다. 보호한 전체 결과를 저장하고 잘린 내용은 결과 번호와 문자 위치로 이어 읽는다.
4. 서버에 설정한 호스트와 키만 쓴다. GET만 사용하고 redirect를 따르지 않는다. 요청당 20초·새 요청 시작 예산 55초, 응답 10 MiB, 페이지 최대 100개다. 허용 외 프로젝트와 비공개 이슈는 반환하지 않는다.

**안 될 때** 설정 누락·인증 실패·전송 실패·손상 응답을 빈 검색으로 숨기지 않는다. 오류에 비밀값·호스트를 넣지 않는다. 이슈 등록·수정·상태 변경을 제공하지 않는다.

### REQ-VXVUECHATBOT-017 상태 재시도와 승인된 로그 경로

**하는 일** 연결 Skill은 get_status의 timeout만 1초 간격으로 총 3회까지 재시도한다. 계속 실패하거나 다른 오류이면 원인과 확인사항을 알린다. 로컬 색인·rawfile·다른 연결로 옮기기 전에 사용자 승인을 받는다.

**지킬 것** 승인된 QA 통합 원문의 29.8절에 있는 정확한 로그 공유 템플릿만 해당 지침과 원문 전달에서 보존한다. 일반 문서·대화·다른 UNC·고객 경로에는 예외를 적용하지 않는다. 전문을 보호한 뒤 자르고 보호 결과의 문자 위치와 전체 길이를 유지한다.

### REQ-VXVUECHATBOT-018 제출용 Word 기본 양식

**하는 일** Word 파일을 요청하면 서버의 Guide 양식으로 DOCX를 만든다. 표지와 Creator·Reviewer·Approver 서명란, 본문 서식과 자동 페이지 번호를 유지한다. 제목과 절별 본문·표를 받는다. 문서번호·개정·날짜·담당자는 제공받은 값만 쓰고 미지정 값은 빈칸으로 둔다. 서명·승인·검증 결과를 임의로 채우지 않는다. 별도 양식 요청을 우선한다.

**지킬 것** 사내 양식과 생성 문서는 Git에 넣지 않는다. 양식이 없으면 오류를 알린다. 원본 문서는 수정하지 않는다. 결과는 무작위 주소로 내려받으며 주소를 아는 사내 사용자는 접근할 수 있다.

### REQ-VXVUECHATBOT-019 작업별 지침과 필요한 원문 조회

공용 연결의 `get_workflow`는 선택 입력 `section`으로 작업 유형을 받는다. `core`는 공통 규칙과 섹션 목차를 반환한다. 선택한 유형은 공통 규칙과 해당 유형의 선행 섹션을 함께 반환한다. `full` 또는 입력 생략은 기존 전문을 반환한다. 표지가 없는 과거 자료는 전문을 반환하고 대체 조회임을 알린다.

공통 섹션 ID는 core·spec·tc·issue·doc·verify·release·mail·integ·auto·usage·meta·revlog다. 알 수 없는 ID, 표지 짝 오류, 없는 선행 섹션과 순환 참조는 실패로 알린다. 개정 이력은 선택 조회에서 자동 포함하지 않는다. 같은 판·섹션·보호 결과의 문자 위치로 이어 읽는다.

검색·상태·원문 응답은 반복 문서 정보를 문서별로 모을 수 있다. 근거·해시·위치·경고·적용 조건·변경 추적·실패와 이어 읽기는 보존하고 기존 상세 형식도 선택할 수 있다. 큰 원문의 선택 조회는 생략 범위를 표시하고 전체 원문 조회를 유지한다. Polarion HTML 표시 정보 축약, XLSX 열 선택, 매뉴얼 변경 문단 선택을 제공한다.

지침 개편은 기존 문장·절 번호·제목을 보존한다. 지침 추가는 관련 유형의 기존 주제 안에 넣고 목차·표지·선행 참조·크기와 직전 판 대비 무손실을 검사한다. 크기 상한 초과는 경고하며 규칙을 잘라내지 않는다. 상세 기준과 검증 방법은 `docs/qa-context-budget.md`에 둔다.

### REQ-VXVUECHATBOT-020 Redmine 등록 초안 준비와 검증

**하는 일** 사용자가 PC에서 Redmine 이슈를 등록하기 전에 필요한 값을 찾고 초안을 검사한다. 공용 연결이 읽기 도구 두 개를 제공한다.

| 도구 | 하는 일 |
|---|---|
| `get_redmine_field_map` | 허용 프로젝트의 트래커·범주·우선순위·버전 번호를 읽는다. 사용자 정의 항목은 최근 공개 이슈에서 본 번호와 값을 모아 준다. |
| `validate_redmine_draft` | 초안의 제목 형식, 본문 6개 섹션 순서, 공용 서버 경로, 필수 번호, 민감정보를 검사한다. 정리한 전송 내용과 그 해시(`draft_sha256`)를 돌려준다. |

**결과** 두 도구는 Redmine 등록 규칙 문장(`WRITE_RULES`)을 함께 돌려준다. 같은 규칙은 통합 QA 지침의 issue 섹션에도 있으므로 `get_workflow` 응답 끝에는 다시 붙이지 않는다.

이유: 지침 응답에 두 번 실리면 같은 규칙을 두 곳에서 관리하게 된다.

**지킬 것** 서버는 Redmine에 쓰지 않는다. 필드 조회는 GET만 쓰고, 초안 검사는 네트워크를 쓰지 않는다. 등록은 사용자 승인 뒤 사용자 PC에서 사용자 본인 키로만 한다.

**안 될 때** 검증 오류가 있거나 공용 연결의 보호 처리가 전송 내용을 바꾸면 `ok=false`와 오류 종류만 반환한다. 이때 `payload`와 `draft_sha256`은 반환하지 않는다. 공유 경로·IP·이메일 등이 포함된 초안도 이 제한을 따른다. 원문은 사용자 PC에서 관리하며, 응답 보호 예외를 추가하지 않는다.

**검증 결과와 전송 내용 분리** 규칙 검사 결과는 `checks_passed`로 따로 돌려준다. 규칙 검사는 통과했지만 보호 처리 때문에 payload를 돌려주지 못하면 `ok=false`, `checks_passed=true`, `payload_source="pc"`를 반환한다. 이때 전송용 payload와 해시는 사용자 PC의 `scripts/vxvue_issue_tools/register_redmine_issue.py`가 만든다.

이 스크립트는 서버와 같은 규칙 원본 `redmine_draft_rules.py`를 경로로 직접 읽으므로 같은 입력이면 같은 `draft_sha256`이 나온다. 규칙 원본은 외부 패키지나 패키지 상대 import를 쓰지 않는다.

이유: 공유 경로가 들어간 초안은 모두 보호 대상이라, 검증 결과와 전송 내용을 한 필드에 묶으면 규칙 위반이 없어도 항상 실패로 보였다(2026-11-12 #25575 작업).

**지킬 것** `ok=true`인 MCP 응답의 `draft_sha256`은 최종 반환 `payload`의 정규화 JSON과 일치한다. 정규화는 UTF-8, 키 정렬, 공백 없는 구분자와 원래 유니코드 문자로 수행한다. 민감정보를 탐지한 초안은 원문 값을 응답에 다시 담지 않는다.

### REQ-VXVUECHATBOT-021 응답 크기·문단 범위·동의어·core 제외 읽기

**하는 일** 공용 연결의 읽기 응답이 클라이언트에서 파일로 빠지거나 같은 지침을 다시 읽지 않게 한다.

| 기능 | 동작 |
|---|---|
| 응답 크기 상한 | `compact=true`(기본)인 `search_documents`·`find_testcases`·`get_document` 응답이 24,000자를 넘으면 결과 건수만 줄인다. `truncated=true`·`next_offset`·`response_budget`으로 나머지를 이어 읽게 한다. 결과 1건이 상한보다 크면 그대로 반환하고 표시한다. |
| 이어 읽기 | `find_testcases`도 `offset`을 받는다. |
| 문단 범위 | `get_document`의 `offset`은 결과(구간) 순번이며 문단 번호가 아니라고 도구 설명에 적는다. DOCX 원본 문단 번호로 읽으려면 `paragraph_from`·`paragraph_to`(`location.paragraph`)를 쓴다. |
| 한영 동의어 | `search_documents`·`find_testcases`(`match_mode=any`)는 동의어를 검색어에 덧붙이고 `synonym_expansion`에 남긴다. `search_redmine_issues` 제목 검색 첫 페이지는 단어 하나를 바꾼 변형 검색어 최대 3개를 더 검색해 합치고, 추가 결과에 `matched_query`를 단다. 묶음: 버키/Bucky/Receptor/리셉터, 재실행/restart/재기동/재시작, 유지/remember. `expand_synonyms=false`로 끈다. |
| core 제외 | `get_workflow(section=<유형>, exclude_core=true)`는 core·머리 공통 문장·목차·연결 안내·Skill 지침을 빼고, 작업 유형과 core 외 선행 섹션만 반환한다. core·full과 함께 쓰면 오류다. |

**지킬 것** 근거 본문·셀·해시·위치는 줄이지 않는다. 동의어 확장은 후보를 더할 뿐 원래 검색어 결과를 바꾸거나 지우지 않는다.

새 boolean 옵션(`exclude_core`·`expand_synonyms`)은 `"true"`/`"false"` 문자열도 받는다. 배포 전에 도구 목록을 받은 클라이언트는 옵션을 문자열로 보내기 때문이다. 다른 값은 오류다.

이유: 2026-11-12 DK 연동 이슈 작업에서 `get_document`·`find_testcases` 응답이 65~92k자가 되어 파일로 빠졌다. `offset 2186`이 문단 3057을 돌려줬고, issue 섹션을 읽을 때마다 core가 다시 포함돼 약 6만 자를 다섯 번에 나눠 읽었다.

### REQ-VXVUECHATBOT-022 지식 스냅샷 색인 재사용

**하는 일** 지식 문서가 바뀌어 새 스냅샷을 만들 때, 가장 최근 스냅샷의 색인을 SQLite backup으로 복사해 시작한다. Corpus가 문서별 해시를 비교하므로 바뀐 문서만 다시 파싱한다.

**지킬 것** 색인은 임시 폴더에서 만든 뒤 최종 폴더로 옮긴다. 옮긴 뒤에는 색인에 기록된 원본 폴더(`root`)와 문서 경로(`file_path`)를 최종 경로로 맞춘다. 맞추지 않으면 첫 조회가 전체를 다시 파싱한다. XIPL 공용 지식 스냅샷도 같은 규칙을 따른다. 복사할 색인이 없거나 읽지 못하면 처음부터 만든다. 이전 스냅샷은 바꾸지 않는다.

이유: 2026-11-12에 0.3MB짜리 QA 규칙 MD 한 파일만 바꿔도 40개 문서를 두 번(스냅샷 생성 때, 첫 조회 때) 다시 파싱했다. 서버 CPU 99%가 10분 넘게 이어졌고, 그동안 `get_status`가 시간 초과됐다.

### REQ-VXVUECHATBOT-023 반복 응답 줄이기

**하는 일** 자주 부르는 도구가 매번 같은 내용을 다시 보내지 않게 한다.
- `get_status`의 compact 문서 목록은 문서 이름·종류·해시 앞 12자와 문제 표시(상태·경고·오류)만 담는다. 청크 수·버전 언급·전체 해시는 `compact=false`로 본다.
- `get_workflow` 한 페이지는 기본 20,000자, 최대 24,000자다. 섹션 목차는 첫 페이지(offset 0)에만 보낸다.
- 연결 안내·도구 설명·연결 Skill은 작업 유형 section 하나로 core·선행 규칙까지 읽게 안내한다. core를 먼저 따로 읽고 다시 유형 section을 읽어 core가 두 번 들어오지 않게 한다.
- 검색·원문 조회의 compact 응답에서 공통 주의사항(`limitations`)과 오류 없는 범위 정보(`scope`)를 뺀다. 도구별로 덧붙인 주의사항과 오류가 있는 범위 정보는 남긴다.

- `bellalun_get_workflow`도 같은 페이지 크기·첫 페이지 목차·`exclude_core`를 따르고, Bellalun 연결 안내·서버 Skill도 작업 유형 section 하나를 읽게 안내한다.

**지킬 것** 근거 본문·위치·오류·경고는 줄이지 않는다. 공통 주의사항은 `get_status`에서 한 번 알린다.

이유: 2026-11-01~12 운영 기록에서 `get_workflow` 756회·`get_status` 220회·`search_documents` 648회가 호출됐다. `get_status` 응답 18,300자 중 17,200자가 문서 목록이었고, 지침 매 페이지에 목차 1,350자가, 검색마다 공통 주의사항·범위 약 900자가 반복됐다. 안내대로 core를 먼저 읽으면 작업 유형 section에서 core 31,000자를 다시 읽었다.

### REQ-VXVUECHATBOT-024 Polarion 속성 골라 받기와 Generator 근거 줄이기

**하는 일** 많은 항목의 속성 몇 개만 모으거나 Generator 셀 몇 개만 볼 때, 필요한 값만 받아 읽는 양을 줄인다.

| 기능 | 동작 |
|---|---|
| Polarion 속성 골라 받기 | `polarion_query`에 `fields`(속성 이름 1~30개)를 주면 항목마다 `id`와 고른 속성만 저장한다. API 원문(`response`)과 읽기용 텍스트(`readable`)는 저장하지 않는다. 항목에 없는 속성은 그 항목의 `absent`에 적는다. 응답의 항목 목록(`items`)은 번호만 담는다. 이어 읽기는 기존 `read_polarion_result`를 쓴다. |
| Generator 근거 줄이기 | `get_generator_evidence`의 `compact=true`는 내용이 같은 반복만 뺀다. TC 셀의 머리글(`header`)은 `model_columns`에 같은 값이 있을 때만 뺀다. VSS 기록의 모델 머리글(`model_header`)은 `vss_model_headers`에 열마다 한 번 둔다. 문서 이름·해시는 `documents`에 한 번 둔다. |
| 셀 기본값 생략 | `compact=true`에서 빈 수식(`formula`)·빈 주석(`comment`), 숨기지 않은 행·열 표시, 셀과 같은 `anchor`, 취소선이 하나도 없는 글자 조각(`runs`)은 적지 않는다. |
| Generator 열 고르기 | `columns`(A~XFD 열 이름 1~100개)를 주면 TC 셀과 VSS 값 중 그 열만 남기고, 고른 열을 `selection`에 적는다. |

공용 연결의 `get_generator_evidence` 기본값은 `compact=true`다. `compact=false`는 기존 형식을 그대로 준다. 웹 챗봇의 기본값은 기존 형식이다.

**지킬 것** 셀 글자·위치·취소선·유효성·주석·수식과 오류·경고는 줄이지 않는다. `fields`·`columns`는 고른 범위만 보여 준다. 고르지 않은 속성·열이 판단에 필요하면 원래 조회로 다시 확인한다.

이유: 2026-11-02 VXvue 1.1.0 이슈 709건의 속성 6~8개를 모으려 했을 때 `polarion_query` 한 페이지가 233,691자였다. 12,000자씩 약 280번 읽어야 해서 수집을 멈췄다. 2026-11-09에는 `get_generator_evidence` 한 번이 91,000~880,000자였고, 필요한 셀은 모델마다 약 10개였다.

### REQ-VXVUECHATBOT-025 Polarion 첨부 이미지 보기

**하는 일** 이슈 재현 절차가 가리키는 Expected·Actual 화면 캡처를 직접 본다. `get_polarion_attachment`가 그 항목의 첨부 하나를 이미지로 돌려준다. 응답 모양은 `get_document_page`와 같다(설명 한 줄과 PNG 이미지).

**순서**

1. `get_polarion_item(section="attachments")`로 첨부 번호를 찾는다.
2. VP 번호와 첨부 번호로 조회한다. 서버는 그 항목 경로 아래의 첨부만 GET으로 읽는다.
3. PNG·JPEG·GIF·BMP 이미지를 긴 변 1,800픽셀 이하 PNG로 바꿔 돌려준다.

**안 될 때** 이미지가 아닌 첨부, 10MB를 넘는 첨부, 다른 항목을 가리키는 첨부 번호, 형식이 맞지 않는 번호는 오류로 알린다. 조회 실패를 빈 결과로 바꾸지 않는다.

**지킬 것** 이미지를 돌려준 것은 내용 확인이 끝났다는 뜻이 아니다. 첨부 원본은 서버에 남기지 않는다. Polarion 토큰은 PC로 보내지 않는다.

이유: 2026-11-02 이슈 종료 검토에서 재현 절차의 Expected 그림을 읽을 수 없었다. 그래서 첨부 업로드 시각과 Checklist 문구 같은 대체 근거로만 판단했다.

### REQ-VXVUECHATBOT-026 공용 스킬 답변 회귀시험

로컬 명령은 벨라룬과 VXvue의 고정 업무 질문을 같은 실행기로 채점한다. 각 질문은 새 Codex 대화로 실행하고 등록된 공용 MCP의 읽기 도구를 사용한다.

- 벨라룬은 Mammo 연동 TC의 특정 번호가 있는 시트·행, Step·Expected 유무와 Coverage 인정 여부를 답한다. 같은 판에서 ID만 있는 범위를 확인한다.
- VXvue는 사양서 2의 이미지 전용 페이지에서 OID 표시값과 Matching 버튼 순서를 답한다. 화면 예시로 기본값을 확정할 수 있는지도 답한다. 도구가 해당 페이지 이미지를 반환한 기록을 확인한다.
- 채점기는 제품별 상태·지침·근거 조회 순서, 동일한 문서 판, 지침 이어 읽기, 최종 답변 필드를 검사한다. 사례가 요구하는 지침 섹션이 모두 들어 있는 상위 섹션을 끝까지 읽은 경우도 지침을 읽은 것으로 본다. 서버 응답의 섹션 목록(`selected_sections`)으로 판정한다. 고정 자료의 해시가 기준에서 바뀌면 재검토 대상으로 표시한다.
- VXvue의 이미지 페이지와 Stitch Image 사례는 서버의 전체 목록에서 현재 색인된 사양서2 PDF를 하나로 확인하고, 같은 자료 판에서 원문을 읽는다. 대상 PDF나 전체 해시를 확인할 수 없으면 자료 확인이 필요한 상태로 표시한다. 시험에 쓰는 기준 페이지의 원본 이미지가 바뀌면 원문과 정답을 다시 확인한다.
- 보고서는 답변·판정·진단을 남긴다. 지침 전문, 원문 이미지와 인증 설정은 저장하지 않는다. 실행 실패나 문서 변경은 답변 오답과 다른 상태로 표시한다.
- 기본 평가에는 제품별 6건이 있다. 벨라룬은 TC 정의와 번호 구간, DICOM 문단, Windows Update 기록, XIPL 공용 자료, Redmine 검색 범위를 묻는다. VXvue는 PDF 이미지와 본문, DICOM 문단, Windows Update 기록, Generator 근거, Polarion 관계를 묻는다.
- 핵심 사례는 벨라룬 ID 전용 TC와 VXvue 이미지 전용 페이지다. 반복 평가마다 새 대화를 열어 모든 시도를 기록한다. 같은 모델·스킬·자료 판에서 모든 시도가 통과한 경우에 일관 통과로 집계한다.
- 별도 품질 평가는 근거가 부족한 질문과 근거가 충분한 대조 질문을 같은 제품 자료에서 실행한다. 근거 부족 때의 판단 보류, 오답과 허위 인용, 충분한 근거가 있는데 보류하는 경우를 각각 보고한다.
- 현행 모델과 후보 모델을 같은 사례와 자료 판에서 비교하고 저장한 이전 보고서와 통과율 추이를 표시한다. 자료 판이나 사례가 다르면 비교 불가로 표시한다. 이 품질 보고의 경고는 기존 시험의 종료 코드와 배포 차단 규칙을 바꾸지 않는다.

### REQ-VXVUECHATBOT-027 서버 배급 스킬 변경 전후 비교

운영 배포 스크립트는 서버의 벨라룬·VXvue 배급 스킬과 이번에 보낼 파일을 비교한다. 내용이 달라진 경우 같은 Codex 모델과 운영 MCP로 각 판의 전체 12건과 핵심 두 사례의 3회 반복을 실행한다.

- 양쪽 실행은 같은 사례·자료 판을 사용해야 한다. 현재 색인된 VXvue 사양서2를 사용하는 모든 시도에서 PDF 문서 ID와 전체 해시가 같아야 한다. XIPL은 자체 자료 판을 확인한다. 실시간 Redmine·Polarion 응답은 조회 시각과 임시 결과 번호를 제외한 내용 해시를 대조한다.
- 후보에 새로운 실패가 생기거나 핵심 사례의 통과 횟수가 줄면 배포를 차단한다. 자료 판 변경, 누락, 연결 오류도 배포를 차단한다. 최신 사양서2를 읽은 뒤 현행과 후보가 같은 사례의 모든 시도에서 함께 실패하면 원문과 정답을 재검토할 때까지 배포를 보류한다. 기존 실패는 비교 결과에 남긴다.
- 비교 보고서에는 양쪽 스킬 해시, 사례별 판정, 차단 이유를 남긴다. 운영 ZIP의 해시를 SSH 대상과 대조하고 비교한 임시 사본을 전송한다. 스킬 변경이 없으면 모델을 호출하지 않는다.

### REQ-VXVUECHATBOT-028 통합 QA 지침 업로드 전 비교

VXvue·Bellalun의 수집 업로드는 통합 QA 지침이 바뀌면 첫 파일 전송 전에 REQ-VXVUECHATBOT-027의 비교를 실행한다.

- 현행 응답과 후보는 같은 운영 스냅샷으로 문서와 이슈를 읽는다. 로컬 미리보기는 비교를 시작할 때 전체 목록에서 현재 색인된 사양서2 PDF를 찾아 양쪽의 근거 문서에 포함한다. 로컬 미리보기 연결은 후보 요청의 지침 응답만 후보 MD로 조합한다. 서버에는 미리보기를 게시하지 않는다.
- 질문에 답할 AI는 `config.yaml`의 `guide_evaluation.cli`로 정한다. `claude`이면 Claude Code와 `guide_evaluation.claude_model`의 모델(비우면 `ai.claude`의 모델)을, `codex`이면 Codex와 사용자 설정의 모델을 쓴다. 두 판은 같은 AI와 같은 모델로 비교한다. 사례, 질문, 채점 기준은 AI가 달라도 같다.
- Claude Code는 사용자 설정·hook·다른 도구 없이 해당 사례의 읽기 도구만 한 번에 하나씩 쓴다. 채점에는 로컬 미리보기가 직접 기록한 도구 호출과 응답을 쓴다.
- 지침이 바뀐 제품의 사례만 실행한다. 두 판 각각 그 제품의 전체 사례와 핵심 사례 3회씩을 확인한다. 예를 들어 VXvue 지침이 바뀌면 VXvue 6건과 핵심 1건의 3회 반복을 본다.
- 새 실패나 자료 판·실시간 근거 불일치가 있으면 업로드를 차단한다.
- 자료 수집 목록과 전송 바이트를 비교해, 검증한 지침만 전송한다. 지침이 같은 일반 수집은 모델을 호출하지 않는다.

### REQ-VXVUECHATBOT-029 ALM 변경분의 VXvue Main TC 반영 검사

사용자가 지정한 기준 XLSX와 대상 TC 식별 셀, 승인한 전후 값을 고정한다. 저장 직전의 원본과 반영 후보 XLSX를 함께 비교한다.

- 후보의 승인 셀은 각각 승인한 새 값과 일치해야 한다. 기준과 다른 TC 식별 셀 또는 기준과 승인값 양쪽에 없는 현행 값이 있으면 충돌로 보고한다.
- 후보의 승인 범위 밖 셀 값과 수식은 최신 원본과 같아야 한다. 최신 원본에서 이미 승인값과 일치하는 셀은 재적용 대상에서 제외한다.
- 검사는 파일과 서버를 읽기 전용으로 다룬다. 레이아웃, 개체, 게시와 색인 확인은 운영 지침에서 별도로 검증한다.

### REQ-VXVUECHATBOT-030 기존 Redmine 이슈의 댓글·상태 수정

**하는 일** 사용자가 승인한 종료·보류 댓글과 상태·등급을 기존 Redmine 이슈에 저장한다. 사용자 PC에서 본인 키로 실행하며 서버는 쓰지 않는다.

**입력** 이슈 번호와 바꿀 상태 번호, 사용자 정의 항목, 댓글을 적은 JSON이다. 여러 이슈를 한 파일에 적을 수 있다. 제목·본문·담당자는 받지 않는다.

1. 시험 실행이 기본이다. 이슈를 읽기만 하고 바뀔 값의 전후, 댓글 전문, 승인용 해시(`plan_sha256`)를 만든다.
2. 해시에는 서버 주소, 읽은 시점의 이슈 내용, 전송 내용이 들어간다. 실제 수정은 승인한 해시가 현재 해시와 같을 때만 한다.
3. 이슈마다 쓰기 직전에 다시 읽어 시험 때와 같은지 확인하고, 댓글·상태·항목을 한 요청으로 한 번만 보낸다.
4. 다시 조회해 상태, 모든 사용자 정의 항목, 댓글, 제목과 본문을 대조한다.

**지킬 것**

- 완료 상태로 바꿀 때 Close 사유와 Close Version이 비어 있으면 거부한다. 사양문의처럼 Close 사유 항목이 없는 프로젝트는 Close Version만 본다. 보류 상태에서 두 값이 남아 있으면 거부한다.
- 같은 댓글이 이미 있거나, 이슈에 없는 항목이거나, 허용 프로젝트가 아니거나, 민감정보로 보이는 값이 있으면 거부한다.
- API 키는 출력하거나 저장하지 않는다. 거부한 계획의 댓글과 값도 결과 파일에 남기지 않는다.

**안 될 때** 응답이 끊기거나 오류여도 다시 보내지 않고 재조회로 저장 여부를 가린다. 끝내 확인되지 않으면 늦게 저장될 수 있으니 직접 확인하라고 알린다. 한 이슈라도 실패하거나 저장값이 다르면 남은 이슈는 수정하지 않고 어디까지 처리했는지 남긴다.

이유: Redmine은 권한이 없는 상태 변경을 오류 없이 무시할 수 있어 응답 코드만으로는 저장을 확인할 수 없다.

## 11. 테스트 사양

### TEST-VXVUECHATBOT-001 화면·첨부·소유 확인

격리된 DB와 파일 폴더, 서로 다른 브라우저로 이력 저장·10개 허용·11개 거절·다른 소유자의 모든 조회·다운로드·삭제 거절을 확인한다. 1366px·1920px 화면에서 입력·이력·표·중지 동작을 확인한다.

### TEST-VXVUECHATBOT-002 CLI·규칙·원문 조회

가짜 CLI 및 합성 문서로 읽기 도구 허용·환경 비밀값 제거·최신 규칙 전문·후속 질문·문서 조회·이미지·취소선·잘림·중지·재시작·한도 오류를 확인한다. 실제 서버 CLI로 검색·원문 조회를 실행하고 QA가 답변을 원문과 대조한다.

### TEST-VXVUECHATBOT-003 최신화 복구

10:00 KST와 실패 후 15분 재시도, 성공 후 정지, 수일 PC 종료 뒤 한 번 만회, 대상별 성공 상태, 부분 실패와 원본 해시 불일치 보호를 확인한다. 실제 Windows 예약과 서버 파일 해시를 별도로 확인한다.

### TEST-VXVUECHATBOT-004 사용량 절감과 근거 보존

고정 실행 경로, 지침 전문, 압축 전후 근거·경고·취소선 보존, 묶음 조회의 부분 오류, 묶음 응답의 글자 상한과 넘친 요청의 이어 읽기 표시, 이력 내용 보존, 진행 횟수 한도와 캐시 토큰 분리를 확인한다. 합성 문서를 실제 CLI로 조회하고 답변·출처·사용량을 확인한다.

### TEST-VXVUECHATBOT-005 Skill 자동 반영과 자산 연결

숫자 버전·참조 MD 갱신·중복 실행·코드 해시 분리·경로 이탈·불완전 설치·손상 문서·CRLF를 확인한다. 업로드·자산 확정 후 문서 DB 등록 없이 최신 규칙 전문과 Skill을 읽고, 이전 질문의 원본 판을 보존한다. 화면에서 적용 버전과 도구 검토 상태를 확인한다.

### TEST-VXVUECHATBOT-006 자동 연결과 실패 안내

합성 등록 번호로 한 번 사용·만료·허용되지 않은 네트워크 거절, 해시 저장, 연결 키 취소·유휴 만료, 이전 팀 토큰 호환을 확인한다. 실제 Node 전달기로 첫 등록, 재시작 후 키 재사용, 서버 중지·연결 거부·인증 거절의 안내 문구를 확인한다. 설치 파일과 스크립트에 장기 키가 없는지 확인한다. 실제 Claude CLI·Desktop 일반 채팅·Cowork 확인은 `progress.md`에 각각 기록한다.

### TEST-VXVUECHATBOT-007 한 PC의 Skill 사본 맞춤

임시 홈과 합성 서버 응답으로 네 사본 갱신, 줄바꿈만 다른 사본 유지, 관리 표시 없는 Skill 보존, 직접 고친 사본 보호, 잘못된 ZIP·연결 실패 시 무변경, 훅 출력 형식, 훅 등록의 반복 실행과 다른 항목 보존을 확인한다. 실제 서버 ZIP으로 이 PC의 사본을 맞추고 Claude·Codex 훅 실행 결과를 `progress.md`에 기록한다.

### TEST-VXVUECHATBOT-008 공용 스킬 답변 채점

정상 응답, 오답, 이어 읽기 누락, 자료 판 혼합, 필수 근거 누락, 문서 변경과 CLI 오류를 시험한다. 전체 12건을 채점하고 핵심 두 사례는 운영 MCP와 설치된 스킬로 각각 세 번 실행해 일관 통과 여부를 확인한다.

### TEST-VXVUECHATBOT-009 배포 전 스킬 판 비교

같은 자료의 정상 비교, 신규 실패, 핵심 통과 횟수 감소, 문서 판·실시간 근거 변경, 실행 오류, 결과 누락을 확인한다. 운영 배포 경로에서 차단 결과가 나오면 파일 전송에 도달하지 않는지 검사한다.

### TEST-VXVUECHATBOT-010 통합 QA 지침 업로드 게이트

후보 지침 조합, 동일한 문서 판과 조회 경로, 지침 바이트 일치, 무변경과 신규 실패 차단을 시험한다. Claude Code로 답할 때 실행별 호출 기록, 실행 실패, 끝나지 않은 호출, 잘못된 설정값을 확인한다. 차단된 업로드가 asset과 commit 호출에 도달하지 않는지 확인한다.

### TEST-VXVUECHATBOT-011 Main TC 승인 셀 검사

합성 XLSX로 동시 변경 보존, 같은 승인 셀 충돌, TC 식별값 변경, 승인 외 값과 수식 변경, 빠진 승인값, 기준 해시 변경과 같은 후보의 재실행을 확인한다.

### TEST-VXVUECHATBOT-012 기존 이슈 수정 도구

가짜 Redmine으로 시험 실행의 쓰기 0회, 승인 해시 불일치와 이슈 변경 거부, 종료·보류 항목 검사, 무시된 상태 변경 검출, 응답 끊김과 재조회 실패 뒤 재전송 없음, 거부한 비밀값의 미저장, 여러 이슈 중 실패 뒤 중단을 확인한다.

## 12. 요구사항 추적성

<!-- Skill 동기화 시험은 문서 DB 등록 없이 실제 자산 확정 경로를 사용한다. -->

| Requirement | Implementation | Test | Status |
|---|---|---|---|
| REQ-VXVUECHATBOT-019 | `app/core/qa_workflow.py`, `app/modules/vxvue_chatbot/desktop.py`, `app/modules/vxvue_chatbot/mcp_server.py`, `app/modules/vxvue_chatbot/skill/scripts/corpus.py`, `app/modules/vxvue_chatbot/desktop_polarion.py`, `app/modules/manual_review/shared_tools.py` | `tests/test_qa_workflow_sections.py`, `tests/test_qa_context_filters.py` | verified |
| REQ-VXVUECHATBOT-011 | `app/modules/vxvue_chatbot/desktop.py`, `deploy/claude-desktop/server.cjs`, `scripts/build_vxvue_desktop.py`, `scripts/configure_vxvue_desktop.py` | `tests/test_vxvue_desktop.py` | implemented |
| REQ-VXVUECHATBOT-012 | `app/modules/vxvue_chatbot/desktop_polarion.py` | `tests/test_vxvue_desktop_polarion.py` | implemented |
| REQ-VXVUECHATBOT-013 | `app/modules/vxvue_chatbot/desktop_enroll.py`, `app/core/vxdesk_storage.py`, `deploy/claude-desktop/server.cjs`, `scripts/vxvue_desktop_devices.py` | TEST-VXVUECHATBOT-006: `tests/test_vxvue_desktop_enroll.py`, `tests/test_vxvue_desktop_bridge.py` | implemented |
| REQ-VXVUECHATBOT-014 | `app/modules/vxvue_chatbot/desktop.py`, `deploy/claude-desktop/install-claude-code.ps1` | TEST-VXVUECHATBOT-006: `tests/test_vxvue_desktop_enroll.py` | implemented |
| REQ-VXVUECHATBOT-015 | `scripts/sync_vxvue_local_skill.py` | TEST-VXVUECHATBOT-007: `tests/test_sync_vxvue_local_skill.py` | verified |
| REQ-VXVUECHATBOT-001 | `app/modules/vxvue_chatbot/router.py`, `app/modules/vxvue_chatbot/templates/chat.html`, `app/web/router.py`, `app/web/static/vxvue-chatbot.js`, `app/web/static/vxvue-chatbot.css` | TEST-VXVUECHATBOT-001: `tests/test_vxvue_chat_router.py` | verified |
| REQ-VXVUECHATBOT-002 | `app/core/vxchat_storage.py`, `app/modules/vxvue_chatbot/router.py`, `app/modules/vxvue_chatbot/agent.py`, `app/modules/vxvue_chatbot/service.py`, `app/prompts/vxvue_chatbot.yaml`, `app/web/static/vxvue-chatbot.js` | TEST-VXVUECHATBOT-001: `tests/test_vxvue_chat_storage.py`, `tests/test_vxvue_chat_agent.py`, `tests/test_vxvue_chat_service.py` | verified |
| REQ-VXVUECHATBOT-003 | `app/modules/vxvue_chatbot/router.py`, `app/modules/vxvue_chatbot/mcp_server.py` | TEST-VXVUECHATBOT-001: `tests/test_vxvue_chat_router.py` | verified |
| REQ-VXVUECHATBOT-004 | `app/modules/vxvue_chatbot/agent.py`, `app/modules/vxvue_chatbot/service.py` | TEST-VXVUECHATBOT-002: `tests/test_vxvue_chat_agent.py`, `tests/test_vxvue_chat_service.py` | verified |
| REQ-VXVUECHATBOT-005 | `app/modules/vxvue_chatbot/knowledge.py`, `app/modules/vxvue_chatbot/skill/scripts/corpus.py`, `app/modules/vxvue_chatbot/skill/SKILL.md`, `app/prompts/vxvue_chatbot.yaml` | TEST-VXVUECHATBOT-002: `tests/test_vxvue_chat_knowledge.py`, `tests/test_vxvue_chat_service.py` | verified |
| REQ-VXVUECHATBOT-006 | `app/modules/vxvue_chatbot/knowledge.py`, `app/core/knowledge_retry.py`, `app/modules/vxvue_chatbot/router.py`, `app/core/vxchat_storage.py`, `app/modules/vxvue_chatbot/templates/chat.html`, `app/web/static/vxvue-chatbot.js`, `app/web/static/vxvue-chatbot.css` | TEST-VXVUECHATBOT-003: `tests/test_product_knowledge_retry.py`, `tests/test_product_knowledge_retry_script.py`, `tests/test_vxvue_chat_router.py` | verified |
| REQ-VXVUECHATBOT-007 | `app/modules/vxvue_chatbot/agent.py`, `app/modules/vxvue_chatbot/mcp_server.py`, `app/core/vxchat_storage.py`, `config.yaml` | TEST-VXVUECHATBOT-004: `tests/test_vxvue_chat_cost.py` | verified |
| REQ-VXVUECHATBOT-008 | `app/core/skill_knowledge.py`, `app/modules/vxvue_chatbot/knowledge.py`, `app/core/knowledge_push.py`, `app/modules/vxvue_chatbot/router.py`, `app/web/static/vxvue-chatbot.js`, `app/web/static/vxvue-chatbot.css` | TEST-VXVUECHATBOT-005: `tests/test_skill_knowledge.py`, `tests/test_vxvue_chat_knowledge.py`, `tests/test_vxvue_chat_router.py` | verified |
| REQ-VXVUECHATBOT-010 | `app/modules/vxvue_chatbot/skill/scripts/corpus.py`, `app/modules/vxvue_chatbot/mcp_server.py`, `app/prompts/vxvue_chatbot.yaml` | `tests/test_vxvue_chat_retrieval.py` | verified |
| REQ-VXVUECHATBOT-016 | `app/modules/vxvue_chatbot/redmine.py`, `app/modules/vxvue_chatbot/desktop.py`, `app/modules/vxvue_chatbot/mcp_server.py` | `tests/test_vxvue_redmine.py` | implemented |
| REQ-VXVUECHATBOT-017 | `app/modules/vxvue_chatbot/qa_protection.py`, `deploy/claude-desktop/skill/vxvue-ai/SKILL.md` | `tests/test_vxvue_qa_protection.py`, `tests/test_vxvue_redmine.py` | implemented |

| REQ-VXVUECHATBOT-018 | `app/modules/vxvue_chatbot/word_reports.py`, `app/modules/vxvue_chatbot/desktop.py`, `app/modules/vxvue_chatbot/mcp_server.py` | `tests/test_word_reports.py` | implemented |
| REQ-VXVUECHATBOT-020 | `app/modules/vxvue_chatbot/redmine_draft.py`, `app/modules/vxvue_chatbot/redmine_draft_rules.py`, `app/modules/vxvue_chatbot/desktop.py`, `app/core/vxusage_storage.py`, `app/modules/vxvue_usage/telemetry.py`, `scripts/vxvue_issue_tools/register_redmine_issue.py` | `tests/test_vxvue_redmine_draft.py`, `tests/test_vxvue_read_budget.py`, `tests/test_vxvue_issue_tools.py` | implemented |
| REQ-VXVUECHATBOT-022 | `app/modules/vxvue_chatbot/knowledge.py`, `app/modules/shared_knowledge/service.py` | `tests/test_vxvue_snapshot_reuse.py`, `tests/test_xipl_shared.py` | implemented |
| REQ-VXVUECHATBOT-023 | `app/modules/vxvue_chatbot/desktop.py`, `app/core/qa_workflow.py`, `deploy/claude-desktop/skill/vxvue-ai/SKILL.md`, `app/modules/bellalun_shared/service.py`, `deploy/bellalun-skill/bellalun-server-ai/SKILL.md` | `tests/test_vxvue_read_budget.py`, `tests/test_qa_workflow_sections.py`, `tests/test_bellalun_shared.py` | implemented |
| REQ-VXVUECHATBOT-021 | `app/modules/vxvue_chatbot/desktop.py`, `app/modules/vxvue_chatbot/mcp_server.py`, `app/modules/vxvue_chatbot/skill/scripts/corpus.py`, `app/modules/vxvue_chatbot/redmine.py`, `app/core/qa_workflow.py`, `app/core/qa_synonyms.py` | `tests/test_vxvue_read_budget.py` | implemented |
| REQ-VXVUECHATBOT-024 | `app/modules/vxvue_chatbot/desktop_polarion.py`, `app/modules/vxvue_chatbot/desktop.py`, `app/modules/vxvue_chatbot/mcp_server.py`, `deploy/claude-desktop/skill/vxvue-ai/SKILL.md` | `tests/test_vxvue_desktop_polarion.py`, `tests/test_vxvue_generator_compact.py` | implemented |
| REQ-VXVUECHATBOT-025 | `app/modules/vxvue_chatbot/desktop_polarion.py`, `app/modules/daily_qa/polarion.py`, `app/modules/vxvue_chatbot/desktop.py`, `app/core/vxusage_storage.py`, `app/modules/vxvue_usage/telemetry.py` | `tests/test_vxvue_desktop_polarion.py` | implemented |
| REQ-VXVUECHATBOT-026 | `scripts/qa_skill_eval.py` | `tests/test_qa_skill_eval.py`, 운영 MCP 평가와 핵심 사례 반복 | implemented |
| REQ-VXVUECHATBOT-027 | `scripts/qa_skill_compare.py`, `scripts/deploy.ps1` | `tests/test_qa_skill_compare.py` | implemented |
| REQ-VXVUECHATBOT-028 | `scripts/qa_guide_compare.py`, `scripts/qa_skill_eval.py`, `app/core/knowledge_push.py` | `tests/test_qa_guide_compare.py` | implemented |
| REQ-VXVUECHATBOT-029 | `scripts/verify_vxvue_main_tc_merge.py` | `tests/test_vxvue_main_tc_merge.py` | implemented |
| REQ-VXVUECHATBOT-030 | `scripts/vxvue_issue_tools/update_redmine_issue.py` | TEST-VXVUECHATBOT-012: `tests/test_vxvue_issue_update.py` | implemented |
