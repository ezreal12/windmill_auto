# Windmill Research-to-Report Pipeline

자동화 파이프라인: 웹 검색 → LLM 분석 → Gmail 이메일 + Google Sheets 기록

---

## 서비스 접속 정보

| 서비스 | URL | 설명 |
|--------|-----|------|
| Windmill | http://localhost:8000 | 워크플로우 엔진 (관리자 계정은 `.env` 참고) |
| SearXNG | http://localhost:8080 | 메타 검색 엔진 (내부: `http://searxng:8080`) |
| Crawl4AI | http://localhost:11235 | 웹 콘텐츠 추출 (내부: `http://crawl4ai:11235`) |
| PostgreSQL | localhost:5432 | DB 정보는 `.env` 참고 |

---

## 시작 방법

```bash
python start_server.py
```

`docker compose up -d`를 직접 사용하지 않습니다. `start_server.py`가 다음을 자동으로 처리합니다:

1. Docker Compose 서비스 전체 시작
2. Windmill이 준비될 때까지 대기 (최대 2분)
3. **OAuth 토큰 강제 갱신** — Gmail/Google Sheets 인증 토큰을 즉시 재발급
4. `oauth_token_refresh_30min` 스케줄 활성화 확인 (이후 30분마다 자동 갱신)

> 서버를 끄고 다시 켤 때마다 이 명령어를 사용하세요. 그래야 OAuth 토큰 만료로 인한 이메일/Sheets 오류가 발생하지 않습니다.

---

## 최초 설치 (새 PC)

```bash
# 1. 의존성 설치
pip install requests

# 2. .env 파일 작성 (아래 양식 참고)
cp .env.example .env  # 없으면 직접 작성

# 3. Windmill 초기 세팅 (최초 1회만)
python setup_windmill.py

# 4. Google OAuth 리소스 등록 (최초 1회만)
python setup_oauth_resources.py

# 5. 이후 매번 서버 시작 시
python start_server.py
```

---

## .env 파일 구성

`.env` 파일을 프로젝트 루트에 직접 작성하세요. 민감 정보이므로 Git에 포함되지 않습니다.

```env
# 데이터베이스
POSTGRES_DB=windmill
POSTGRES_USER=windmill
POSTGRES_PASSWORD=<DB 비밀번호>

# Windmill
WM_BASE_URL=http://localhost:8000
WM_ADMIN_EMAIL=<관리자 이메일>
WM_ADMIN_PASSWORD=<관리자 비밀번호>
WM_ADMIN_USERNAME=admin

# SearXNG
SEARXNG_SECRET_KEY=<랜덤 문자열>

# Crawl4AI
CRAWL4AI_MAX_CONCURRENT_TASKS=5
```

---

## Windmill 설정 항목

### Variables (u/admin/ 네임스페이스)
| 경로 | 설명 |
|------|------|
| `u/admin/openrouter_api_key` | OpenRouter API Key |
| `u/admin/naver_client_id` | 네이버 쇼핑 API Client ID |
| `u/admin/naver_client_secret` | 네이버 쇼핑 API Client Secret |
| `u/admin/product_sheets_id` | 상품 검색 결과 기록용 Google Sheets ID |
| `u/admin/google_client_id` | Google OAuth Client ID |
| `u/admin/google_client_secret` | Google OAuth Client Secret |
| `u/admin/gmail_refresh_token` | Gmail OAuth Refresh Token |
| `u/admin/gsheets_refresh_token` | Google Sheets OAuth Refresh Token |
| `u/admin/searxng_url` | `http://searxng:8080` |
| `u/admin/crawl4ai_url` | `http://crawl4ai:11235` |

### Resources (u/admin/ 네임스페이스)
| 경로 | 타입 | 설명 |
|------|------|------|
| `u/admin/gmail_oauth` | gmail | Gmail 전송용 OAuth 토큰 (자동 갱신) |
| `u/admin/gsheets_oauth` | gsheets | Google Sheets 접근용 OAuth 토큰 (자동 갱신) |

---

## 자동화 목록

| 스케줄 경로 | 실행 주기 | 역할 |
|-------------|-----------|------|
| `u/admin/oauth_token_refresh_30min` | 30분마다 | OAuth 토큰 자동 갱신 |
| `u/admin/research_pipeline_10min` | 5분마다 | IT 뉴스 수집 → 리포트 → 이메일 + Sheets |
| `u/admin/product_search_10min` | 5분마다 | 네이버 쇼핑 검색 → Sheets 기록 |

스케줄 활성/비활성 전환: Windmill → **Schedules** 메뉴에서 토글

---

## Google OAuth 설정

Google Cloud Console에서 OAuth 2.0 클라이언트 ID를 발급받고 아래 Redirect URI를 등록합니다:

```
http://localhost:8000/oauth/callback/gmail
http://localhost:8000/oauth/callback/gsheets
```

발급된 Client ID/Secret은 `setup_oauth_resources.py` 실행 시 입력합니다.

---

## 파이프라인 구조

```
[스케줄 / 수동 트리거]
        ↓
[Step 0] 입력 검증 (키워드, 이메일 등)
        ↓
[Step 1] 검색 쿼리 생성 (LLM)
        ↓
[Step 2] 병렬 웹 검색 + 콘텐츠 추출 (SearXNG + Crawl4AI)
        ↓
[Step 3] LLM 리포트 생성 (OpenRouter)
        ↓
[Step 4] 병렬 출력
  ├── Gmail 이메일 발송
  └── Google Sheets 행 추가
```

수동 실행: Windmill → **Flows** → `f/research_pipeline/main_flow` → Run
