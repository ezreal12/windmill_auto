# 자동화 리서치-투-리포트 파이프라인 아키텍처 가이드

## 1. 유사 프로젝트 사례

### GPT Researcher (핵심 참조 아키텍처)
- GitHub: https://github.com/assafelovic/gpt-researcher (27,000+ Stars)
- 이 프로젝트의 정확한 패턴을 구현한 오픈소스 참조

아키텍처:
1. Planner Agent: 주제에서 세부 질문들 생성
2. Execution Agents: asyncio.gather()로 URL 병렬 스크래핑
3. 각 소스 요약 + 출처 추적
4. Publisher Agent: 모든 요약 → 최종 보고서

**핵심 교훈:** 검색/스크래핑 단계를 병렬화하면 85% 속도 향상

### Windmill Hub 관련 템플릿
https://hub.windmill.dev/flows 에서 직접 임포트 가능:
- "Do sentiment analysis on recent Reddit mentions" — OpenAI + 검색 API 체이닝
- "Do sentiment analysis on recent HackerNews mentions" — HackerNews + OpenAI 멀티스텝
- "Automatically Populate CRM Contact Details from Simple Email" — AI + 외부 서비스 출력
- "Upon new user signup... add record to postgres and airtable, send an email" — 멀티 출력 팬아웃
- "Google native trigger template flow" — GWorkspace 통합 보일러플레이트

### n8n 참조 템플릿 (패턴 참조용)
이 조합의 완성된 워크플로우 존재:
- "Generate a weekly business health report from Google Sheets with Claude"
- "Monitor news risk with Google News, Groq, and Gmail alerts"
- "Automate research-based newsletters with Perplexity, GPT-4, and image generation"

---

## 2. 아키텍처 패턴

### Planner-Executor-Publisher 패턴

```
INPUT TOPIC
    │
    ▼
[PLANNER] LLM이 세부 검색 쿼리 생성
"최신 X 트렌드는?"
"X의 주요 플레이어는?"
"X의 리스크와 도전은?"
    │
    ▼
[EXECUTOR - 병렬 팬아웃]
┌──────────┬──────────┬──────────┬──────────┐
│ 쿼리 1   │ 쿼리 2   │ 쿼리 3   │ 쿼리 N   │
│ 검색     │ 검색     │ 검색     │ 검색     │
│ 스크래핑 │ 스크래핑 │ 스크래핑 │ 스크래핑 │
│ 요약     │ 요약     │ 요약     │ 요약     │
└──────────┴──────────┴──────────┴──────────┘
    │
    ▼
[AGGREGATOR - 팬인]
모든 요약 + 출처 병합 → 컨텍스트 문자열
    │
    ▼
[PUBLISHER - LLM]
구조화된 최종 보고서 생성
    │
    ▼
[OUTPUT - 병렬 팬아웃]
┌────────────────┬───────────────────────┐
│ Gmail 전송     │ Google Sheets 추가    │
└────────────────┴───────────────────────┘
    │
    └─── ERROR HANDLER (모든 스텝 실패 시 실행)
```

---

## 3. 플로우 입력 파라미터 스키마

```typescript
interface ResearchPipelineInput {
  // 필수
  topic: string;                    // "엔터프라이즈 AI 자동화 트렌드"
  
  // 선택 (기본값 있음)
  keywords?: string[];              // ["automation", "LLM", "workflow"]
  num_sub_queries?: number;         // 기본: 4
  search_results_per_query?: number;// 기본: 5
  report_language?: string;         // 기본: "Korean"
  report_audience?: string;         // 기본: "business stakeholders"
  
  // 출력 대상
  recipient_email: string;          // "team@company.com"
  sheets_id: string;                // Google Sheets 스프레드시트 ID
  sheets_tab?: string;              // 기본: "Reports"
  
  // 제어
  dry_run?: boolean;                // 기본: false (실제 전송 건너뛰기)
  run_id?: string;                  // 멱등성용; null이면 자동 생성
}
```

---

## 4. 전체 플로우 아키텍처

```
┌──────────────────────────────────────────────────────────────────────┐
│                    RESEARCH PIPELINE FLOW                            │
│                                                                      │
│  TRIGGER: 수동 / 스케쥴 / 웹훅 / HTTP Route                          │
└──────────────────────────┬───────────────────────────────────────────┘
                           │
                    ┌──────▼──────┐
                    │  Step 0:    │
                    │  Input      │◄── flow_input.topic
                    │  Validator  │◄── flow_input.keywords
                    │             │◄── flow_input.recipient_email
                    └──────┬──────┘
                           │ {is_valid, run_id, normalized_topic}
                    ┌──────▼──────┐
                    │  EARLY STOP │ if !is_valid → 에러 메시지로 중단
                    └──────┬──────┘
                           │
                    ┌──────▼──────────────┐
                    │  Step 1:            │
                    │  Query Generator    │◄── results.a.normalized_topic
                    │  (OpenRouter LLM)   │◄── results.a.keywords
                    │                     │
                    │  "4-6개 검색 쿼리   │
                    │  생성 (주제의       │
                    │  다양한 각도)"      │
                    └──────┬──────────────┘
                           │ {sub_queries: ["q1", "q2", "q3", "q4"]}
                           │
           ┌───────────────▼───────────────┐
           │  Step 2: FOR LOOP (병렬)      │
           │  Iterator: sub_queries        │
           │  Parallelism: 4               │
           │  Skip failures: true          │
           │                               │
           │  ┌─────────────────────────┐  │
           │  │  각 반복:               │  │
           │  │  2a. 웹 검색            │  │
           │  │      (Tavily/Serper)     │  │
           │  │      retry: 3x, 5s      │  │
           │  │                         │  │
           │  │  2b. 텍스트 추출/정제   │  │
           │  │      HTML 제거          │  │
           │  │      소스당 2000 토큰   │  │
           │  │                         │  │
           │  │  2c. 소스 요약          │  │
           │  │      (OpenRouter LLM)   │  │
           │  │      URL + 제목 유지    │  │
           │  └─────────────────────────┘  │
           └───────────────┬───────────────┘
                           │ [{url, title, summary, query}]
                           │
                    ┌──────▼──────────────┐
                    │  Step 3:            │
                    │  Aggregator         │
                    │                     │
                    │  - null 필터링      │
                    │  - URL 중복 제거    │
                    │  - 소스 번호 매기기 │
                    │  - [1][2] 참조 포함 │
                    │    컨텍스트 생성    │
                    └──────┬──────────────┘
                           │ {context_text, sources[], token_count}
                           │
                    ┌──────▼──────────────┐
                    │  Step 4:            │
                    │  Report Generator   │
                    │  (OpenRouter LLM)   │
                    │                     │
                    │  Returns JSON:      │
                    │  {                  │
                    │    title,           │
                    │    exec_summary,    │
                    │    report_markdown, │
                    │    key_findings[],  │
                    │    sources[],       │
                    │    metadata{}       │
                    │  }                  │
                    │  retry: 2x, 10s     │
                    │  timeout: 180s      │
                    └──────┬──────────────┘
                           │ {report JSON}
                           │
           ┌───────────────▼────────────────────┐
           │  Step 5: BRANCH ALL (병렬)         │
           │                                    │
           │  ┌────────────────┐  ┌──────────┐  │
           │  │  Branch 5a:    │  │Branch 5b:│  │
           │  │  Gmail 전송    │  │G. Sheets │  │
           │  │                │  │행 추가   │  │
           │  │  Subject:      │  │          │  │
           │  │  [Report]      │  │컬럼:     │  │
           │  │  {title}       │  │run_id    │  │
           │  │                │  │날짜      │  │
           │  │  Body: HTML    │  │주제      │  │
           │  │  (Markdown→)   │  │제목      │  │
           │  │                │  │요약      │  │
           │  │  retry: 3x     │  │주요발견  │  │
           │  └────────────────┘  │출처      │  │
           │                      │모델      │  │
           │                      │상태      │  │
           │                      └──────────┘  │
           └──────────────────────┬─────────────┘
                                  │
                    ┌─────────────▼──────┐
                    │  Step 6: 결과 정리 │
                    │  {                 │
                    │    run_id,         │
                    │    email_sent,     │
                    │    sheets_updated, │
                    │    source_count,   │
                    │    duration_ms     │
                    │  }                 │
                    └────────────────────┘

─────────────────── ERROR HANDLER ─────────────────────────────────
│  failure_module: f/research_pipeline/notify_error               │
│  - 관리자에게 알림 이메일 전송                                   │
│  - Google Sheets "Errors" 탭에 로그: 날짜, 스텝, 에러          │
│  - (선택) Slack 알림                                            │
└─────────────────────────────────────────────────────────────────
```

---

## 5. 플로우 YAML 스켈레톤

```yaml
summary: "Automated Research-to-Report Pipeline"
schema:
  $schema: https://json-schema.org/draft/2020-12/schema
  properties:
    topic:
      type: string
      description: "리서치 주제 또는 질문"
    keywords:
      type: array
      items: { type: string }
      default: []
    num_sub_queries:
      type: integer
      default: 4
      minimum: 2
      maximum: 8
    recipient_email:
      type: string
      format: email
    sheets_id:
      type: string
    dry_run:
      type: boolean
      default: false
  required: [topic, recipient_email, sheets_id]

modules:
  - id: a
    summary: "입력 검증"
    value:
      type: script
      path: f/research_pipeline/input_validator
    stop_after_if:
      expr: "results.a.is_valid === false"
      error_message: "입력 검증 실패"

  - id: b
    summary: "검색 쿼리 생성"
    value:
      type: script
      path: f/research_pipeline/query_generator
    retry:
      constant: { attempts: 2, seconds: 5 }
    timeout: 60
    input_transforms:
      topic: { type: javascript, expr: "results.a.normalized_topic" }
      num_queries: { type: javascript, expr: "flow_input.num_sub_queries ?? 4" }

  - id: c
    summary: "병렬 웹 검색 + 요약"
    value:
      type: forloopflow
      iterator:
        type: javascript
        expr: "results.b.sub_queries"
      skip_failures: true
      parallel: true
      parallelism: 4
      modules:
        - id: c1
          summary: "웹 검색"
          value:
            type: script
            path: f/research_pipeline/search_web
          retry:
            constant: { attempts: 3, seconds: 5 }
          timeout: 30
          continue_on_error: true
          input_transforms:
            query: { type: javascript, expr: "flow_input.iter.value" }

        - id: c2
          summary: "결과 요약"
          value:
            type: script
            path: f/research_pipeline/summarize_chunk
          timeout: 60
          input_transforms:
            content: { type: javascript, expr: "results.c1.content" }
            url: { type: javascript, expr: "results.c1.url" }

  - id: d
    summary: "요약 통합"
    value:
      type: script
      path: f/research_pipeline/aggregate_summaries
    input_transforms:
      search_results: { type: javascript, expr: "results.c" }

  - id: e
    summary: "최종 보고서 생성"
    value:
      type: script
      path: f/research_pipeline/generate_report
    retry:
      constant: { attempts: 2, seconds: 10 }
    timeout: 180
    input_transforms:
      context: { type: javascript, expr: "results.d.context_text" }
      sources: { type: javascript, expr: "results.d.sources" }
      topic: { type: javascript, expr: "results.a.normalized_topic" }
      run_id: { type: javascript, expr: "results.a.run_id" }

  - id: f
    summary: "Gmail + Sheets 동시 전달"
    value:
      type: branchall
      branches:
        - summary: "Gmail 전송"
          skip_failure: false
          modules:
            - id: f1
              value:
                type: script
                path: f/research_pipeline/send_gmail
              retry:
                constant: { attempts: 3, seconds: 10 }
              input_transforms:
                to: { type: javascript, expr: "flow_input.recipient_email" }
                report: { type: javascript, expr: "results.e" }
                dry_run: { type: javascript, expr: "flow_input.dry_run ?? false" }

        - summary: "Google Sheets 추가"
          skip_failure: false
          modules:
            - id: f2
              value:
                type: script
                path: f/research_pipeline/append_sheets
              retry:
                constant: { attempts: 3, seconds: 10 }
              input_transforms:
                sheets_id: { type: javascript, expr: "flow_input.sheets_id" }
                report: { type: javascript, expr: "results.e" }
                run_id: { type: javascript, expr: "results.a.run_id" }
                dry_run: { type: javascript, expr: "flow_input.dry_run ?? false" }

failure_module: f/research_pipeline/notify_error
```

---

## 6. LLM 보고서 생성 패턴

### 구조화된 JSON 봉투 (이메일 + 시트 동시 지원)

LLM에게 두 형식을 담은 JSON 봉투를 요청:

```json
{
  "title": "AI 자동화 트렌드 리포트 Q2 2026",
  "executive_summary": "3문장 평문 요약 (이메일 제목/미리보기용)",
  "report_markdown": "# 전체 리포트\n\n## 요약...(인용 포함 마크다운)",
  "key_findings": [
    {"finding": "...", "confidence": "high", "sources": [1, 3]},
    {"finding": "...", "confidence": "medium", "sources": [2]}
  ],
  "sources": [
    {"id": 1, "title": "...", "url": "...", "date": "2026-05-01"}
  ],
  "metadata": {
    "topic": "AI 자동화",
    "keywords": ["automation", "LLM"],
    "search_result_count": 47,
    "generated_at": "2026-05-19T10:30:00Z",
    "model": "anthropic/claude-sonnet-4"
  }
}
```

- `report_markdown` → 이메일 본문 (HTML 변환)
- `key_findings` + `metadata` → Google Sheets 컬럼
- LLM 호출 1회로 두 가지 출력 포맷 생성

### 보고서 생성 시스템 프롬프트
```
You are an expert research analyst. Generate comprehensive, well-structured 
reports in Markdown. Always cite sources using [Source N] notation inline 
and include a numbered References section at the end.
```

### 사용자 프롬프트 구조
```
## Research Task
Topic: {topic}
Date: {current_date}
Audience: {audience}

## Source Material
{aggregated_summaries_with_urls}

## Instructions
Generate a detailed research report with the following structure:
1. Executive Summary (3-5 bullet points)
2. Key Findings (H2 sections for each major theme)
3. Detailed Analysis
4. Trends & Implications
5. Conclusion
6. References (numbered, with URLs)

Requirements:
- Cite sources inline as [1], [2], etc.
- Minimum 1000 words
- Use Markdown formatting
- Flag any conflicting information between sources
```

### 보고서 생성 핵심 원칙
- **Temperature: 0.1~0.3** (일관된 사실적 보고서용)
- 출력 형식 명시: "Use markdown headers", "Return JSON"
- 할루시네이션 방지: "Only report what is explicitly present in the data"

---

## 7. 멱등성(Idempotency) 설계

안전하게 재시도할 수 있는 파이프라인:

1. **run_id 생성**: `runId = SHA256(topic + date)[0:16]` 또는 UUID
2. **쓰기 전 확인**: Sheets 추가 전 동일 `runId` 행 조회
3. **dry_run 플래그**: 실제 전송 없이 테스트 가능
4. **Windmill Resume**: 플로우를 특정 스텝부터 재시작 가능

### 멱등성 체크리스트
- [x] 첫 번째 스텝에서 `run_id` 생성
- [x] Gmail 전송 전: `dry_run` 플래그 확인
- [x] Sheets 추가 전: `run_id` 컬럼으로 중복 확인
- [x] Sheets 행에 `run_id` 저장 (향후 재시도 감지용)
- [x] 검색 for-loop: `skip_failures: true` (한 쿼리 실패 시 전체 재실행 방지)

---

## 8. 검색 API 추천

**Tavily (1순위 추천)**
- LLM 파이프라인 전용으로 설계
- 월 1,000 무료 요청
- 이미 MCP 도구로 통합됨
- HTML 파싱 불필요 (정제된 텍스트 반환)
- 비용: $0.008/요청 (5결과 × 4쿼리 = 20요청 = $0.16/실행)

**모델별 역할 분담**
| 스텝 | 추천 모델 | 이유 |
|---|---|---|
| 쿼리 생성 | `google/gemini-flash-1.5` | 빠름, 저렴, 목록 생성 우수 |
| 청크 요약 (병렬) | `meta-llama/llama-3.1-8b-instruct` | 매우 저렴, 병렬 실행 시 비용 중요 |
| 보고서 생성 | `anthropic/claude-sonnet-4` | 장문 구조화 보고서 최고 품질 |

---

## 9. 핵심 권장 사항 요약

1. **GPT Researcher의 Planner-Executor-Publisher 패턴 적용** — Windmill의 for-loop + branch-all에 완벽히 매핑
2. **검색 스텝 병렬화** (`parallel: true`, `parallelism: 4`) — 80%+ 속도 향상
3. **LLM에서 JSON 봉투 요청** — `report_markdown`(이메일용) + `key_findings[]`(시트용) 동시 생성
4. **모든 외부 API 호출에 재시도 설정** (Exponential backoff)
5. **`continue_on_error: true`** 개별 검색 반복에 적용 (한 쿼리 실패가 전체 중단 방지)
6. **`run_id`로 멱등성 보장** (Google Sheets 첫 번째 컬럼에 저장)
7. **`failure_module`** 사용으로 치명적 실패 시 알림 이메일/Slack 전송

---

## 참고 자료

- GPT Researcher: https://github.com/assafelovic/gpt-researcher
- Windmill Hub: https://hub.windmill.dev/flows
- Windmill 에러 처리: https://www.windmill.dev/docs/flows/error_handling
- Windmill For Loop: https://www.windmill.dev/docs/flows/flow_loops
- Windmill Branch: https://www.windmill.dev/docs/flows/flow_branches
- Windmill 재시도: https://www.windmill.dev/docs/flows/retries
- Tavily 문서: https://docs.tavily.com
