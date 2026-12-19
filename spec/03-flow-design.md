# 스펙 03 — Windmill Flow 설계

## 1. 스크립트 파일 구조

Windmill 워크스페이스 내 경로:

```
f/research_pipeline/
├── input_validator.ts          # Step 0: 입력 검증 및 run_id 생성
├── query_generator.ts          # Step 1: LLM → 검색 쿼리 생성
├── search_web.ts               # Step 2a: SearXNG 검색
├── extract_content.ts          # Step 2b: 콘텐츠 추출 (계층별)
├── summarize_chunk.ts          # Step 2c: LLM → 소스 요약
├── aggregate_summaries.ts      # Step 3: 요약 통합
├── generate_report.ts          # Step 4: LLM → 최종 보고서 JSON
├── send_gmail.ts               # Step 5a: Gmail 전송
├── append_sheets.ts            # Step 5b: Google Sheets 추가
└── notify_error.ts             # Error Handler: 에러 알림
```

---

## 2. 플로우 전체 YAML

파일 경로: `f/research_pipeline/main_flow.flow.yaml`

```yaml
summary: "Automated Research-to-Report Pipeline"
description: "주제를 받아 웹 검색 → 콘텐츠 추출 → LLM 보고서 생성 → Gmail + Sheets 전달"

schema:
  $schema: "https://json-schema.org/draft/2020-12/schema"
  type: object
  properties:
    topic:
      type: string
      description: "리서치 주제 또는 질문"
      minLength: 3
      maxLength: 500
    keywords:
      type: array
      items: { type: string }
      default: []
      description: "추가 검색 키워드 (선택)"
    num_sub_queries:
      type: integer
      default: 4
      minimum: 2
      maximum: 8
      description: "생성할 검색 쿼리 수"
    max_results_per_query:
      type: integer
      default: 5
      minimum: 3
      maximum: 15
    report_language:
      type: string
      default: "Korean"
      description: "보고서 작성 언어"
    llm_model:
      type: string
      default: "google/gemini-2.5-flash"
      description: "사용할 LLM 모델 (OpenRouter 모델 ID)"
    recipient_email:
      type: string
      format: email
      description: "보고서 수신 이메일"
    sheets_id:
      type: string
      description: "Google Sheets 스프레드시트 ID"
    sheets_tab:
      type: string
      default: "Reports"
    dry_run:
      type: boolean
      default: false
      description: "true면 실제 전송/기록 건너뜀"
  required: [topic, recipient_email, sheets_id]

modules:

  # ─── Step 0: 입력 검증 ─────────────────────────────────────────
  - id: step0_validate
    summary: "입력 검증 및 run_id 생성"
    value:
      type: script
      path: f/research_pipeline/input_validator
      lang: bun
    stop_after_if:
      expr: "results.step0_validate.is_valid === false"
      error_message: "입력 검증 실패: {{results.step0_validate.error_message}}"
    input_transforms:
      topic:
        type: javascript
        expr: "flow_input.topic"
      keywords:
        type: javascript
        expr: "flow_input.keywords ?? []"
      recipient_email:
        type: javascript
        expr: "flow_input.recipient_email"
      sheets_id:
        type: javascript
        expr: "flow_input.sheets_id"

  # ─── Step 1: 검색 쿼리 생성 ────────────────────────────────────
  - id: step1_queries
    summary: "LLM으로 검색 쿼리 생성"
    value:
      type: script
      path: f/research_pipeline/query_generator
      lang: bun
    retry:
      constant:
        attempts: 2
        seconds: 5
    timeout: 60
    input_transforms:
      topic:
        type: javascript
        expr: "results.step0_validate.normalized_topic"
      keywords:
        type: javascript
        expr: "results.step0_validate.keywords"
      num_queries:
        type: javascript
        expr: "flow_input.num_sub_queries ?? 4"
      language:
        type: javascript
        expr: "flow_input.report_language ?? 'Korean'"
      model:
        type: javascript
        expr: "flow_input.llm_model ?? 'google/gemini-2.5-flash'"

  # ─── Step 2: 병렬 검색 + 추출 + 요약 ──────────────────────────
  - id: step2_research
    summary: "병렬 웹 검색 및 콘텐츠 수집"
    value:
      type: forloopflow
      iterator:
        type: javascript
        expr: "results.step1_queries.sub_queries"
      skip_failures: true       # 개별 쿼리 실패 시 전체 중단 없음
      parallel: true
      parallelism: 4            # 최대 4개 동시 실행
      modules:

        - id: step2a_search
          summary: "SearXNG 검색"
          value:
            type: script
            path: f/research_pipeline/search_web
            lang: bun
          retry:
            constant:
              attempts: 3
              seconds: 5
          timeout: 30
          continue_on_error: true
          input_transforms:
            query:
              type: javascript
              expr: "flow_input.iter.value"
            max_results:
              type: javascript
              expr: "flow_input.max_results_per_query ?? 5"

        - id: step2b_extract
          summary: "콘텐츠 추출 (계층별 fallback)"
          value:
            type: script
            path: f/research_pipeline/extract_content
            lang: bun
          retry:
            constant:
              attempts: 2
              seconds: 3
          timeout: 60
          continue_on_error: true
          input_transforms:
            search_results:
              type: javascript
              expr: "results.step2a_search"
            max_per_source:
              type: javascript
              expr: "5000"   # 소스당 최대 문자 수

        - id: step2c_summarize
          summary: "소스별 LLM 요약"
          value:
            type: script
            path: f/research_pipeline/summarize_chunk
            lang: bun
          timeout: 60
          continue_on_error: true
          input_transforms:
            query:
              type: javascript
              expr: "flow_input.iter.value"
            extracted_sources:
              type: javascript
              expr: "results.step2b_extract"
            language:
              type: javascript
              expr: "flow_input.report_language ?? 'Korean'"
            model:
              type: javascript
              expr: "flow_input.llm_model ?? 'google/gemini-2.5-flash'"

  # ─── Step 3: 요약 통합 ─────────────────────────────────────────
  - id: step3_aggregate
    summary: "모든 요약 통합 및 컨텍스트 생성"
    value:
      type: script
      path: f/research_pipeline/aggregate_summaries
      lang: bun
    input_transforms:
      loop_results:
        type: javascript
        expr: "results.step2_research"
      topic:
        type: javascript
        expr: "results.step0_validate.normalized_topic"

  # ─── Step 4: 보고서 생성 ───────────────────────────────────────
  - id: step4_report
    summary: "LLM 최종 보고서 생성"
    value:
      type: script
      path: f/research_pipeline/generate_report
      lang: bun
    retry:
      constant:
        attempts: 2
        seconds: 10
    timeout: 180
    input_transforms:
      context_text:
        type: javascript
        expr: "results.step3_aggregate.context_text"
      sources:
        type: javascript
        expr: "results.step3_aggregate.sources"
      topic:
        type: javascript
        expr: "results.step0_validate.normalized_topic"
      keywords:
        type: javascript
        expr: "results.step0_validate.keywords"
      run_id:
        type: javascript
        expr: "results.step0_validate.run_id"
      language:
        type: javascript
        expr: "flow_input.report_language ?? 'Korean'"
      audience:
        type: javascript
        expr: "flow_input.report_audience ?? 'business stakeholders'"
      model:
        type: javascript
        expr: "flow_input.llm_model ?? 'google/gemini-2.5-flash'"
      dry_run:
        type: javascript
        expr: "flow_input.dry_run ?? false"

  # ─── Step 5: Gmail + Sheets 동시 전달 ──────────────────────────
  - id: step5_deliver
    summary: "Gmail 전송 및 Google Sheets 기록 (병렬)"
    value:
      type: branchall
      branches:

        - summary: "Gmail 전송"
          skip_failure: false    # 이메일 전송 실패 시 에러 처리
          modules:
            - id: step5a_email
              summary: "Gmail 보고서 전송"
              value:
                type: script
                path: f/research_pipeline/send_gmail
                lang: bun
              retry:
                constant:
                  attempts: 3
                  seconds: 10
              timeout: 60
              input_transforms:
                to_email:
                  type: javascript
                  expr: "flow_input.recipient_email"
                report:
                  type: javascript
                  expr: "results.step4_report"
                run_id:
                  type: javascript
                  expr: "results.step0_validate.run_id"
                dry_run:
                  type: javascript
                  expr: "flow_input.dry_run ?? false"

        - summary: "Google Sheets 기록"
          skip_failure: false
          modules:
            - id: step5b_sheets
              summary: "Google Sheets 행 추가"
              value:
                type: script
                path: f/research_pipeline/append_sheets
                lang: bun
              retry:
                constant:
                  attempts: 3
                  seconds: 10
              timeout: 60
              input_transforms:
                sheets_id:
                  type: javascript
                  expr: "flow_input.sheets_id"
                sheets_tab:
                  type: javascript
                  expr: "flow_input.sheets_tab ?? 'Reports'"
                report:
                  type: javascript
                  expr: "results.step4_report"
                run_id:
                  type: javascript
                  expr: "results.step0_validate.run_id"
                dry_run:
                  type: javascript
                  expr: "flow_input.dry_run ?? false"

# ─── 플로우 레벨 에러 핸들러 ──────────────────────────────────────
failure_module: f/research_pipeline/notify_error
```

---

## 3. 스텝별 입력/출력 계약

### Step 0: input_validator

**입력:**
```typescript
{ topic: string; keywords: string[]; recipient_email: string; sheets_id: string; }
```

**출력:**
```typescript
{
  is_valid: boolean;
  error_message?: string;          // is_valid=false 시
  normalized_topic: string;        // 앞뒤 공백 제거, 최대 200자
  keywords: string[];
  run_id: string;                  // SHA256(topic+date)[0:16]
  created_at: string;              // ISO 8601
}
```

---

### Step 1: query_generator

**입력:**
```typescript
{ topic: string; keywords: string[]; num_queries: number; language: string; model: string; }
```

**출력:**
```typescript
{
  sub_queries: string[];           // 예: ["AI 에이전트 최신 트렌드 2026", "LLM 기업 도입 사례"]
  original_topic: string;
}
```

---

### Step 2a: search_web

**입력:**
```typescript
{ query: string; max_results: number; }
```

**출력:**
```typescript
{
  query: string;
  results: Array<{
    title: string;
    url: string;
    snippet: string;
    engine: string;
    score: number;
    date: string | null;
  }>;
  total_found: number;
}
```

---

### Step 2b: extract_content

**입력:**
```typescript
{ search_results: SearchWebOutput; max_per_source: number; }
```

**출력:**
```typescript
{
  extracted: Array<{
    url: string;
    title: string;
    content: string;           // 마크다운 또는 텍스트
    extraction_method: "fetch_readability" | "crawl4ai" | "snippet_only";
    word_count: number;
  }>;
}
```

---

### Step 2c: summarize_chunk

**입력:**
```typescript
{ query: string; extracted_sources: ExtractContentOutput; language: string; model: string; }
```

**출력:**
```typescript
{
  query: string;
  summaries: Array<{
    url: string;
    title: string;
    summary: string;           // 300자 내외 핵심 요약
    relevance_score: number;   // 0-10
  }>;
}
```

---

### Step 3: aggregate_summaries

**입력:**
```typescript
{ loop_results: Step2cOutput[]; topic: string; }
```

**출력:**
```typescript
{
  context_text: string;        // 모든 요약을 번호 포함 통합한 텍스트
  sources: Array<{
    id: number;
    title: string;
    url: string;
    date: string | null;
  }>;
  token_estimate: number;      // 대략적 토큰 수
  source_count: number;
}
```

---

### Step 4: generate_report

**입력:**
```typescript
{
  context_text: string; sources: Source[]; topic: string; keywords: string[];
  run_id: string; language: string; audience: string; model: string; dry_run: boolean;
}
```

**출력 (LLM JSON 봉투):**
```typescript
{
  title: string;
  executive_summary: string;
  report_markdown: string;
  key_findings: Array<{
    finding: string;
    significance: "high" | "medium" | "low";
    supporting_data: string;
    sources: number[];
  }>;
  sources: Array<{ id: number; title: string; url: string; date: string | null; }>;
  metadata: {
    topic: string;
    keywords: string[];
    search_result_count: number;
    generated_at: string;
    model: string;
    run_id: string;
    dry_run: boolean;
  };
}
```

---

### Step 5a: send_gmail

**입력:**
```typescript
{ to_email: string; report: GenerateReportOutput; run_id: string; dry_run: boolean; }
```

**출력:**
```typescript
{ status: "sent" | "skipped"; message_id?: string; dry_run: boolean; }
```

---

### Step 5b: append_sheets

**입력:**
```typescript
{
  sheets_id: string; sheets_tab: string;
  report: GenerateReportOutput; run_id: string; dry_run: boolean;
}
```

**출력:**
```typescript
{
  status: "appended" | "skipped" | "duplicate";
  updated_range?: string;
  dry_run: boolean;
}
```

---

### Error Handler: notify_error

Windmill이 자동으로 주입하는 에러 컨텍스트:

```typescript
{
  step_path: string;         // 실패한 스크립트 경로
  error_message: string;     // 에러 메시지
  job_id: string;            // Windmill job ID
  is_flow: boolean;
  workspace_id: string;
}
```

---

## 4. 스케쥴 설정

Windmill UI → Schedules → New Schedule:

| 필드 | 값 | 설명 |
|---|---|---|
| CRON | `0 9 * * 1-5` | 평일 오전 9시 |
| Script/Flow | `f/research_pipeline/main_flow` | |
| topic | `AI 자동화 주간 트렌드` | |
| recipient_email | `team@company.com` | |
| sheets_id | `YOUR_SHEETS_ID` | |
| num_sub_queries | `4` | |
| dry_run | `false` | |

**기타 유용한 스케쥴 예시:**

```
# 매일 오전 8시
0 8 * * *

# 매주 월요일 오전 9시
0 9 * * 1

# 매월 1일 오전 10시
0 10 1 * *

# 15분마다 (모니터링용)
*/15 * * * *
```

---

## 5. 에러 처리 전략 요약

| 스텝 | retry | timeout | continue_on_error | 설명 |
|---|---|---|---|---|
| Step 0 | 없음 | 기본 | 없음 | 실패 시 즉시 중단 (stop_after_if) |
| Step 1 | 2회/5초 | 60s | 없음 | LLM 임시 오류 재시도 |
| Step 2a | 3회/5초 | 30s | true | 개별 쿼리 실패 허용 |
| Step 2b | 2회/3초 | 60s | true | 추출 실패 시 스니펫으로 대체 |
| Step 2c | 없음 | 60s | true | 요약 실패 허용 |
| Step 3 | 없음 | 기본 | 없음 | 순수 데이터 처리 |
| Step 4 | 2회/10초 | 180s | 없음 | 보고서 생성 실패 시 에러 핸들러 |
| Step 5a | 3회/10초 | 60s | 없음 | 이메일 전송 재시도 |
| Step 5b | 3회/10초 | 60s | 없음 | Sheets 기록 재시도 |
