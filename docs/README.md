# Windmill 자동화 리포트 프로젝트 - 개발 자료 인덱스

## 프로젝트 개요

Windmill을 이용한 자동화 리포트 생성 시스템:
1. 사용자가 검색 주제/키워드를 입력으로 설정
2. 웹에서 데이터 수집 (검색 API)
3. OpenRouter LLM으로 리포트 자동 작성
4. Gmail + Google Sheets에 동시 전달

---

## 조사 자료 목록

| 파일 | 내용 |
|---|---|
| [windmill-platform.md](./windmill-platform.md) | Windmill 플랫폼 전체 기술 레퍼런스 (스크립트, 플로우, 스케쥴, 리소스, 시크릿) |
| [openrouter-api.md](./openrouter-api.md) | OpenRouter API 완전 가이드 (인증, 모델, 코드 예제, 재시도 전략) |
| [gmail-gsheets-api.md](./gmail-gsheets-api.md) | Gmail + Google Sheets API 통합 가이드 (인증, 코드 예제, Windmill 연동) |
| [web-data-collection.md](./web-data-collection.md) | 웹 데이터 수집 방법 — 기존 API 조사 (참고용) |
| [project-architecture.md](./project-architecture.md) | 프로젝트 아키텍처 설계 (플로우 다이어그램, YAML, 패턴, 권장사항) |
| **[free-search-engines.md](./free-search-engines.md)** | **무료/자체 호스팅 검색 엔진 (SearXNG, HN, Wikipedia, Reddit 등)** |
| **[free-crawling-tools.md](./free-crawling-tools.md)** | **무료 자체 호스팅 크롤링 도구 (Crawl4AI, Firecrawl OSS, Playwright, Browserless, curl_cffi)** |
| **[windmill-crawling-patterns.md](./windmill-crawling-patterns.md)** | **Windmill 네이티브 크롤링 패턴 (Docker Compose, 병렬 크롤, SearXNG 통합)** |

---

## 핵심 기술 스택 결정사항 (업데이트됨)

### 검색: **SearXNG (자체 호스팅)** ← Tavily 대체
- 완전 무료, 무제한 (자체 서버에서 실행)
- 70+ 엔진 동시 집약: DuckDuckGo, Bing, Brave, Google, Wikipedia 등
- Windmill과 같은 Docker Compose에서 사이드카로 실행
- API 호출: `http://searxng:8080/search?q=...&format=json`
- 보완: HN Algolia API (무료 무제한) + RSS 피드 + GDELT 뉴스 (무료)

### 콘텐츠 추출: **Crawl4AI (자체 호스팅)**
- Apache 2.0, LLM-ready 마크다운 출력
- Docker 1개로 배포: `http://crawl4ai:11235/crawl`
- 정적 페이지: `fetch() + Readability.js` (기본 워커, 브라우저 불필요)
- JS 렌더링 페이지: Playwright (`chromium` 태그, reports 워커)
- 안티봇 우회: `curl_cffi` Python 라이브러리

### LLM: **OpenRouter (claude-sonnet-4 또는 gemini-2.5-flash)**
- 단일 API 키로 500+ 모델 접근
- 보고서 생성 추천 설정: `temperature: 0.2`, `max_tokens: 4096`
- 비용: gemini-2.5-flash ~$0.003/보고서, claude-sonnet-4 ~$0.021/보고서
- Fallback 모델 목록: `["google/gemini-2.5-flash", "anthropic/claude-sonnet-4", "openai/gpt-4.1-mini"]`

### 이메일: **Gmail API (서비스 계정 + DWD)**
- Google Workspace 사용 시: 서비스 계정 + DWD
- 개인 Gmail 사용 시: OAuth2 (Windmill 내장 OAuth 커넥터)
- 스코프: `gmail.send` (최소 권한)

### 스프레드시트: **Google Sheets API**
- Windmill OAuth 리소스 (`gsheet`) 또는 서비스 계정
- 행 추가: `values.append` API
- 헤더 서식: `batchUpdate` API

---

## 플로우 아키텍처 요약 (업데이트됨)

```
[스케쥴/수동 트리거]
      ↓
[Step 0] 입력 검증 → run_id 생성 (멱등성)
      ↓
[Step 1] LLM으로 검색 쿼리 4-6개 생성
      ↓
[Step 2] For-Loop (parallel=true, parallelism=4)
  각 쿼리: SearXNG 검색 → Crawl4AI/fetch로 콘텐츠 추출 → LLM 요약
      ↓
[Step 3] 모든 요약 통합 → 소스 번호 매기기 → 컨텍스트 생성
      ↓
[Step 4] LLM 최종 보고서 생성 (JSON: title + report_markdown + key_findings)
      ↓
[Step 5] Branch All (병렬)
  ├── Gmail 전송 (HTML 이메일)
  └── Google Sheets 행 추가
      ↓
[Error Handler] 실패 시 관리자 알림 이메일
```

---

## 개발 우선순위

1. **Phase 1 - 기본 파이프라인**
   - Windmill + SearXNG + Crawl4AI Docker Compose 설정
   - SearXNG 검색 스크립트
   - Crawl4AI 콘텐츠 추출 스크립트
   - OpenRouter 보고서 생성 스크립트
   - Gmail 전송 스크립트
   - Google Sheets 추가 스크립트
   - 기본 플로우 연결

2. **Phase 2 - 안정성 강화**
   - 병렬 검색 (For-Loop)
   - 재시도 로직 (모든 외부 API)
   - Error Handler 연결
   - 입력 검증 및 멱등성 (run_id)

3. **Phase 3 - UX 개선**
   - Windmill App 빌더로 사용자 UI 생성
   - 스케쥴 자동화 설정
   - 보고서 HTML 템플릿 개선

---

## 외부 서비스 가입 필요 목록 (업데이트됨)

| 서비스 | 용도 | 비용 | 비고 |
|---|---|---|---|
| Windmill | 자동화 플랫폼 | 자체 호스팅 무료 | windmill.dev |
| SearXNG | 웹 검색 | 완전 무료 | 자체 호스팅 |
| Crawl4AI | 콘텐츠 추출 | 완전 무료 | 자체 호스팅 |
| OpenRouter | LLM 게이트웨이 | 사용량 기반 | openrouter.ai |
| Google Cloud | Gmail + Sheets API | 무료 (API 사용량 내) | console.cloud.google.com |

**외부 유료 API 완전 제거** — 검색/크롤링은 모두 자체 호스팅으로 해결
