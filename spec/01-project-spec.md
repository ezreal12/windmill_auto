# 스펙 01 — 프로젝트 개요 및 아키텍처

## 1. 프로젝트 목적

검색 주제/키워드를 입력받아 웹에서 데이터를 자동 수집하고, LLM으로 보고서를 생성한 뒤 Gmail과 Google Sheets에 동시 전달하는 완전 자동화 파이프라인.

---

## 2. 핵심 요구사항

| 요구사항 | 결정 |
|---|---|
| 무료·무제한 웹 검색 | SearXNG 자체 호스팅 |
| 무료·무제한 콘텐츠 추출 | Crawl4AI 자체 호스팅 + fetch+Readability fallback |
| LLM 보고서 생성 | OpenRouter (유료, 사용량 기반) |
| 이메일 전달 | Gmail API (OAuth2 또는 서비스 계정) |
| 이력 관리 | Google Sheets API |
| 자동화 엔진 | Windmill 자체 호스팅 |
| 외부 유료 검색 API | **사용하지 않음** |

---

## 3. 기술 스택 최종 결정

### 3.1 자동화 플랫폼: Windmill (자체 호스팅)

- AGPLv3 오픈소스, Docker Compose 단일 명령 배포
- TypeScript (Bun)/Python 스크립트 → Flow로 연결
- 스케쥴, 변수/시크릿, OAuth 리소스 내장
- 최소 사양: 2 vCPU, 4GB RAM

### 3.2 웹 검색: SearXNG (자체 호스팅)

- GPL-3 오픈소스, 70+ 업스트림 엔진 동시 집약
- 동일 Docker Compose에서 사이드카로 실행
- Windmill 워커가 `http://searxng:8080/search?format=json`으로 직접 호출
- `settings.yml`에서 `formats: [json]`과 `limiter: false` 필수

### 3.3 콘텐츠 추출: Crawl4AI (자체 호스팅) + fetch+Readability

**계층별 사용 규칙:**

| 계층 | 도구 | 사용 조건 |
|---|---|---|
| 1 | `fetch()` + `@mozilla/readability` + `jsdom` | 정적 HTML 페이지 (약 70%) |
| 2 | Crawl4AI REST API (`http://crawl4ai:11235/crawl`) | JS 렌더링 필요 페이지 |
| 3 | Playwright (`chromium` 워커 태그) | 복잡한 SPA, 로그인 필요 페이지 |

**선택 규칙:** 계층 1 → 실패 시 계층 2 → 실패 시 계층 3 순으로 escalation.

### 3.4 LLM: OpenRouter

- 단일 API 키로 500+ 모델 접근
- 기본 모델: `google/gemini-2.5-flash` (저렴, 빠름)
- Fallback: `["google/gemini-2.5-flash", "anthropic/claude-sonnet-4", "openai/gpt-4.1-mini"]`
- 보고서 생성 설정: `temperature: 0.2`, `max_tokens: 4096`
- 구조화 JSON 출력 (`response_format: json_schema`) 사용

### 3.5 이메일: Gmail API

- **개인 Gmail:** Windmill 내장 OAuth2 (`gmail` 리소스)
- **Google Workspace:** 서비스 계정 + DWD (도메인 위임)
- 스코프: `gmail.send` (최소 권한)
- 재시도: 429/500-504 코드 시 exponential backoff (최대 3회)

### 3.6 스프레드시트: Google Sheets API

- Windmill 내장 OAuth2 (`gsheet` 리소스) 또는 서비스 계정
- 행 추가: `values.append` API
- 헤더 초기화: `batchUpdate` API (최초 1회)
- 멱등성: `run_id` 컬럼으로 중복 실행 방지

---

## 4. 전체 아키텍처

```
┌─────────────────────────────────────────────────────────────────────┐
│                WINDMILL RESEARCH-TO-REPORT PIPELINE                 │
│                                                                     │
│  트리거: 수동 실행 / CRON 스케쥴 / 웹훅                              │
└─────────────────────────────┬───────────────────────────────────────┘
                              │ flow_input: {topic, recipient_email,
                              │              sheets_id, ...}
                       ┌──────▼──────┐
                       │  Step 0     │
                       │  입력 검증  │  → run_id 생성 (SHA256)
                       │  & 정규화   │  → Early Stop (유효성 실패 시)
                       └──────┬──────┘
                              │ {is_valid, run_id, normalized_topic, keywords}
                       ┌──────▼──────────────────┐
                       │  Step 1                 │
                       │  쿼리 생성              │  OpenRouter LLM
                       │  (Query Generator)      │  → 검색 쿼리 4-6개 생성
                       └──────┬──────────────────┘
                              │ {sub_queries: ["q1", "q2", "q3", "q4"]}
          ┌───────────────────▼───────────────────┐
          │  Step 2: FOR LOOP (parallel=true, n=4) │
          │  Iterator: sub_queries                 │
          │  skip_failures: true                   │
          │                                        │
          │  ┌──────────────────────────────────┐  │
          │  │  Step 2a: SearXNG 검색           │  │
          │  │  → results[]: {url, title, snip} │  │
          │  │  retry: 3회, timeout: 30s         │  │
          │  │                                  │  │
          │  │  Step 2b: 콘텐츠 추출            │  │
          │  │  → 계층 1/2/3 순서로 시도        │  │
          │  │  → LLM-ready 마크다운 텍스트     │  │
          │  │                                  │  │
          │  │  Step 2c: 소스 요약              │  │
          │  │  OpenRouter LLM → 핵심 요약 300자│  │
          │  └──────────────────────────────────┘  │
          └───────────────────┬───────────────────┘
                              │ [{url, title, summary, query}] (각 루프 결과)
                       ┌──────▼──────────────────┐
                       │  Step 3                 │
                       │  요약 통합              │  null 필터링
                       │  (Aggregator)           │  URL 중복 제거
                       │                         │  소스 번호 [1][2]…
                       └──────┬──────────────────┘
                              │ {context_text, sources[], token_count}
                       ┌──────▼──────────────────┐
                       │  Step 4                 │
                       │  보고서 생성            │  OpenRouter LLM
                       │  (Report Generator)     │  structured JSON output
                       │                         │  retry: 2회, timeout: 180s
                       └──────┬──────────────────┘
                              │ {title, exec_summary, report_markdown,
                              │  key_findings[], sources[], metadata{}}
          ┌───────────────────▼───────────────────┐
          │  Step 5: BRANCH ALL (병렬)            │
          │                                       │
          │  ┌────────────────┐ ┌──────────────┐  │
          │  │  Branch 5a     │ │  Branch 5b   │  │
          │  │  Gmail 전송    │ │  Google      │  │
          │  │                │ │  Sheets 추가 │  │
          │  │  HTML 이메일   │ │              │  │
          │  │  retry: 3회    │ │  retry: 3회  │  │
          │  └────────────────┘ └──────────────┘  │
          └───────────────────┬───────────────────┘
                              │
                       ┌──────▼──────┐
                       │  Step 6     │
                       │  실행 결과  │  {run_id, email_sent,
                       │  반환       │   sheets_updated, source_count}
                       └─────────────┘

──────────────── ERROR HANDLER ─────────────────────────────────────────
  failure_module: f/research_pipeline/notify_error
  → 관리자 이메일 알림 (실패 스텝, 에러 메시지, job_id)
  → Sheets "Errors" 탭에 에러 로그 기록
─────────────────────────────────────────────────────────────────────────
```

---

## 5. 플로우 입력 스키마

```typescript
interface FlowInput {
  // 필수
  topic: string;               // 예: "2026년 AI 에이전트 트렌드"
  recipient_email: string;     // 수신자 이메일
  sheets_id: string;           // Google Sheets 스프레드시트 ID

  // 선택 (기본값 있음)
  keywords?: string[];         // 추가 키워드 (기본: [])
  num_sub_queries?: number;    // 생성할 검색 쿼리 수 (기본: 4, 범위: 2-8)
  max_results_per_query?: number; // 쿼리당 검색 결과 수 (기본: 5)
  report_language?: string;    // 보고서 언어 (기본: "Korean")
  report_audience?: string;    // 대상 독자 (기본: "business stakeholders")
  llm_model?: string;          // LLM 모델 (기본: "google/gemini-2.5-flash")
  sheets_tab?: string;         // 시트 탭 이름 (기본: "Reports")
  dry_run?: boolean;           // true면 실제 전송/기록 건너뜀 (기본: false)
}
```

---

## 6. LLM 보고서 JSON 봉투 (Step 4 출력)

하나의 LLM 호출로 이메일 본문과 Sheets 데이터를 동시 생성:

```json
{
  "title": "AI 에이전트 트렌드 리포트 — 2026년 5월",
  "executive_summary": "3문장 평문 요약 (이메일 미리보기용)",
  "report_markdown": "# 제목\n\n## 요약\n...(마크다운 전문, [1][2] 인용 포함)",
  "key_findings": [
    {
      "finding": "발견 내용",
      "significance": "high",
      "supporting_data": "근거 데이터",
      "sources": [1, 2]
    }
  ],
  "sources": [
    { "id": 1, "title": "페이지 제목", "url": "https://...", "date": "2026-05-01" }
  ],
  "metadata": {
    "topic": "AI 에이전트",
    "keywords": ["agent", "LLM"],
    "search_result_count": 20,
    "generated_at": "2026-05-19T10:30:00Z",
    "model": "google/gemini-2.5-flash",
    "run_id": "a1b2c3d4e5f6"
  }
}
```

- `report_markdown` → HTML 변환 → Gmail 본문
- `key_findings[]`, `title`, `executive_summary` → Google Sheets 행
- `sources[]` → 이메일 하단 참조 목록

---

## 7. Google Sheets 컬럼 구조

시트 이름: `Reports` (기본)

| 컬럼 | 데이터 | 예시 |
|---|---|---|
| A | run_id | `a1b2c3d4e5f6` |
| B | 날짜 | `2026-05-19` |
| C | 주제 | `AI 에이전트 트렌드` |
| D | 보고서 제목 | `AI 에이전트 트렌드 리포트 — 2026년 5월` |
| E | 요약 (exec_summary) | `3문장 요약...` |
| F | 주요 발견 수 | `5` |
| G | 수집 소스 수 | `18` |
| H | 사용 모델 | `google/gemini-2.5-flash` |
| I | 상태 | `completed` |
| J | 실행 시간(초) | `45` |

오류 탭: `Errors`

| 컬럼 | 데이터 |
|---|---|
| A | 날짜시간 |
| B | run_id |
| C | 실패 스텝 |
| D | 에러 메시지 |
| E | job_id |

---

## 8. Gmail 이메일 구조

```
제목: [리포트] AI 에이전트 트렌드 — 2026-05-19

본문 (HTML):
┌────────────────────────────────────────────┐
│  🔍 AI 에이전트 트렌드 리포트             │
│  2026년 5월 19일                          │
├────────────────────────────────────────────┤
│  [Executive Summary 박스]                  │
│  3문장 요약 내용...                        │
├────────────────────────────────────────────┤
│  [보고서 본문 - Markdown → HTML 변환]      │
│  ## 주요 발견                             │
│  ...                                      │
│  ## 트렌드 분석                           │
│  ...                                      │
├────────────────────────────────────────────┤
│  [참조 소스]                               │
│  [1] 제목 — URL                           │
│  [2] 제목 — URL                           │
├────────────────────────────────────────────┤
│  생성: google/gemini-2.5-flash           │
│  소스: 18개 | 실행 ID: a1b2c3d4e5f6      │
└────────────────────────────────────────────┘
```

---

## 9. 멱등성 설계

```
run_id = SHA256(topic + YYYY-MM-DD)[0:16]
```

- Step 0에서 생성, 전 스텝에서 전달
- `dry_run: true` 시 Step 5 (Gmail/Sheets) 건너뜀
- Sheets 추가 전 동일 `run_id` 존재 여부 확인 → 있으면 스킵

---

## 10. 비용 예상 (보고서 1건 기준)

| 항목 | 비용 | 비고 |
|---|---|---|
| SearXNG 검색 | $0 | 자체 호스팅 |
| 콘텐츠 추출 | $0 | 자체 호스팅 |
| 쿼리 생성 (Step 1) | ~$0.001 | gemini-2.5-flash |
| 소스 요약 (Step 2c, ×4) | ~$0.004 | gemini-2.5-flash |
| 최종 보고서 (Step 4) | ~$0.003 | gemini-2.5-flash |
| Gmail 전송 | $0 | 무료 API |
| Google Sheets | $0 | 무료 API |
| **합계** | **~$0.008/건** | gemini-2.5-flash 기준 |

claude-sonnet-4 사용 시 ~$0.04/건.
