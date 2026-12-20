# Windmill Research-to-Report Pipeline

Last updated: 2026-12-20

Windmill 기반 자동화 파이프라인: 웹 검색(SearXNG) → 콘텐츠 추출(Crawl4AI) → LLM 분석(OpenRouter) → Gmail 이메일 + Google Sheets 기록. 네이버 쇼핑 검색 결과를 Google Sheets에 기록하는 `product_search` 플로우도 포함합니다.

## 주요 기능

- **research_pipeline**: 검색 쿼리 생성 → SearXNG 검색 → Crawl4AI 콘텐츠 추출 → 청크 요약 → 최종 리포트 생성 → Gmail 발송 및 Google Sheets 행 추가. 실패 시 관리자 알림(`notify_error`)을 수행합니다.
- **product_search**: 네이버 쇼핑 검색 결과를 Google Sheets에 기록합니다.
- **OAuth 토큰 자동 갱신**: `u/admin/oauth_token_refresh_30min` 스케줄(`0 */30 * * * *`)이 Gmail/Google Sheets OAuth 리소스를 갱신합니다.
- **자체 호스팅 검색·크롤링**: SearXNG와 Crawl4AI를 Docker Compose로 함께 실행합니다.

## 서비스 접속 정보

| 서비스 | URL | 설명 |
|--------|-----|------|
| Windmill | http://localhost:8000 | 워크플로우 엔진 (관리자 계정은 `.env` 참고) |
| SearXNG | http://localhost:8080 | 메타 검색 엔진 (내부: `http://searxng:8080`) |
| Crawl4AI | http://localhost:11235 | 웹 콘텐츠 추출 (내부: `http://crawl4ai:11235`) |
| Windmill LSP | http://localhost:3001 | 코드 에디터 자동완성 |
| PostgreSQL | localhost:5432 | DB 정보는 `.env` 참고 |

## 시작 방법

```bash
python start_server.py
```

`docker compose up -d`를 직접 사용하지 않습니다. `start_server.py`가 다음을 자동으로 처리합니다:

1. Docker Compose 서비스 전체 시작
2. Windmill이 준비될 때까지 대기 (최대 2분)
3. `setup_oauth_resources.py` 실행으로 OAuth 토큰 강제 갱신
4. `oauth_token_refresh_30min` 스케줄 활성화 확인 (이후 30분마다 자동 갱신)

> Google OAuth access token은 발급 후 1시간이 지나면 만료됩니다. 서버를 끄고 다시 켤 때마다 `python start_server.py`를 사용하세요.

## 최초 설치 (새 PC)

상세 절차와 사전 준비 값은 `SETUP.md`를 참고하세요. 요약:

```bash
# 1. 의존성 설치
pip install requests

# 2. .env 파일 작성
cp .env.example .env    # Windows: copy .env.example .env

# 3. Docker 서비스 시작 (WSL2 필수)
python start_server.py

# 4. 브라우저에서 http://localhost:8000 접속해 Windmill 관리자 계정 생성

# 5. Windmill Variables/스크립트/플로우 자동 설치 (최초 1회)
python setup_windmill.py

# 6. 브라우저에서 Gmail / Google Sheets OAuth 동의
#    http://localhost:8000/api/oauth/connect/gmail?workspace_id=admins
#    http://localhost:8000/api/oauth/connect/gsheets?workspace_id=admins

# 7. OAuth 리소스 등록 (최초 1회, 브라우저 동의 직후)
python setup_oauth_resources.py

# 8. 이후 서버 시작 시마다
python start_server.py
```

`setup_windmill.py`는 `windmill/f/research_pipeline/`, `windmill/f/product_search/`, `windmill/f/maintenance/`의 스크립트와 플로우를 배포하고 Variables를 생성합니다.

## .env 파일 구성

`.env.example`을 복사해 프로젝트 루트에 `.env`를 작성합니다. 민감 정보이므로 Git에 포함되지 않습니다.

```env
# PostgreSQL
POSTGRES_PASSWORD=<DB 비밀번호>
# POSTGRES_USER=windmill
# POSTGRES_DB=windmill

# SearXNG (생성: python -c "import secrets; print(secrets.token_hex(32))")
SEARXNG_SECRET_KEY=<랜덤 문자열>

# Windmill
# WM_BASE_URL=http://localhost:8000

# Crawl4AI
# CRAWL4AI_MAX_CONCURRENT_TASKS=5

# Google OAuth
GOOGLE_CLIENT_ID=<OAuth Client ID>
GOOGLE_CLIENT_SECRET=<OAuth Client Secret>

# Windmill 관리자 계정
WM_ADMIN_EMAIL=<관리자 이메일>
WM_ADMIN_PASSWORD=<관리자 비밀번호>
```

## Windmill 설정 항목

### Variables (`u/admin/` 네임스페이스)

| 경로 | 설명 |
|------|------|
| `u/admin/openrouter_api_key` | OpenRouter API Key |
| `u/admin/searxng_url` | `http://searxng:8080` |
| `u/admin/crawl4ai_url` | `http://crawl4ai:11235` |
| `u/admin/sheets_id` | 리포트 기록용 Google Sheets ID |
| `u/admin/report_recipient` | 리포트 수신 이메일 |
| `u/admin/naver_client_id` | 네이버 쇼핑 API Client ID |
| `u/admin/naver_client_secret` | 네이버 쇼핑 API Client Secret |
| `u/admin/product_sheets_id` | 상품 검색 결과 기록용 Google Sheets ID |
| `u/admin/google_client_id` | Google OAuth Client ID |
| `u/admin/google_client_secret` | Google OAuth Client Secret |
| `u/admin/gmail_refresh_token` | Gmail OAuth Refresh Token |
| `u/admin/gsheets_refresh_token` | Google Sheets OAuth Refresh Token |

### Resources (`u/admin/` 네임스페이스)

| 경로 | 타입 | 설명 |
|------|------|------|
| `u/admin/gmail_oauth` | gmail | Gmail 전송용 OAuth 토큰 (자동 갱신) |
| `u/admin/gsheets_oauth` | gsheets | Google Sheets 접근용 OAuth 토큰 (자동 갱신) |

### 스케줄

| 스케줄 경로 | 실행 주기 | 역할 |
|-------------|-----------|------|
| `u/admin/oauth_token_refresh_30min` | 30분마다 (`0 */30 * * * *`) | OAuth 토큰 자동 갱신 |

스케줄 활성/비활성 전환: Windmill → **Schedules** 메뉴에서 토글

## Google OAuth 설정

Google Cloud Console에서 OAuth 2.0 클라이언트 ID를 발급받고 아래 Redirect URI를 등록합니다:

```
http://localhost:8000/api/oauth/callback/gmail
http://localhost:8000/api/oauth/callback/gsheet
```

`Gmail API`와 `Google Sheets API`를 활성화하고, 발급된 Client ID/Secret을 `.env`에 넣으면 `setup_windmill.py` 실행 시 Instance OAuth로 등록됩니다.

## 파이프라인 구조

### research_pipeline (`f/research_pipeline/main_flow`)

```
[스케줄 / 수동 트리거]
        ↓
[Step 0] 입력 검증 (topic, recipient_email, sheets_id 등)
        ↓
[Step 1] 검색 쿼리 생성 (LLM, 기본 4개)
        ↓
[Step 2] 검색 + 콘텐츠 추출 + 청크 요약 (SearXNG + Crawl4AI + OpenRouter)
        ↓
[Step 3] 요약 통합 → 소스 컨텍스트 구성
        ↓
[Step 4] 최종 리포트 생성 (OpenRouter)
        ↓
[Step 5] 병렬 출력
  ├── Gmail 이메일 발송
  └── Google Sheets 행 추가
```

주요 입력값: `topic`, `recipient_email`, `sheets_id`, 선택값 `keywords`, `num_sub_queries`(기본 4), `report_language`(기본 `Korean`), `llm_model`(기본 `google/gemini-2.5-flash`), `max_results_per_query`(기본 5), `dry_run`(기본 false).

수동 실행: Windmill → **Flows** → `f/research_pipeline/main_flow` → Run

### product_search (`f/product_search/main_flow`)

`keyword`를 입력하면 네이버 쇼핑 검색 결과를 Google Sheets에 기록합니다.

## 저장소 구조

```text
windmill_auto/
├── README.md / SETUP.md / GUIDE.md / CLAUDE.md
├── docker-compose.yml          # Windmill, PostgreSQL, SearXNG, Crawl4AI, LSP
├── start_server.py             # 서버 시작 + OAuth 갱신 + 스케줄 활성화
├── setup_windmill.py           # Variables/스크립트/플로우 배포
├── setup_oauth_resources.py    # OAuth 리소스·토큰 갱신 스케줄 설정
├── create_flow.py / update_flow.py
├── flow_def.json / flow_def2.json
├── .env.example
├── searxng/settings.yml
├── windmill/f/
│   ├── research_pipeline/      # main_flow.flow.yaml 및 TS 스크립트
│   ├── product_search/         # main_flow.flow.yaml 및 TS 스크립트
│   └── maintenance/            # refresh_oauth_tokens.ts
├── docs/                       # 플랫폼/API/크롤링 조사 자료
└── spec/                       # 프로젝트 스펙 문서
```

## 요구사항 및 주의사항

- Windows 10 21H2 이상(Windows 11 권장), RAM 16GB 이상, Docker Desktop(WSL2 백엔드 필수), Python 3.7+, Git이 필요합니다 (`SETUP.md` 기준).
- 서버 시작은 `python start_server.py`만 사용합니다. `docker compose up -d` 단독 실행은 OAuth 토큰 만료로 Gmail/Sheets 401 오류를 유발하므로 금지되어 있습니다 (`CLAUDE.md`).
- `.env`는 Git에 커밋하지 않습니다.
- 첫 테스트 실행 시 `dry_run: true`를 사용하고, 성공 확인 후 `dry_run: false`로 실제 실행합니다.
- OAuth 토큰 만료(401) 시 `python setup_oauth_resources.py`를 다시 실행합니다.
- 데스크톱에서 HTML 가이드(`guide.html`, `setup-guide.html`)도 제공됩니다.
