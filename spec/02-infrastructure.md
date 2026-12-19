# 스펙 02 — 인프라 설정 (Docker Compose, 서비스 구성)

## 1. 디렉토리 구조

```
windmill-project/
├── docker-compose.yml          # 전체 스택 정의
├── .env                        # 환경변수 (git 제외)
├── .env.example                # 템플릿 (git 포함)
├── searxng/
│   └── settings.yml            # SearXNG 설정
└── windmill/
    └── (Windmill이 자동 생성)
```

---

## 2. 환경변수 (.env)

```bash
# ─── 데이터베이스 ──────────────────────────────────────────────────
POSTGRES_DB=windmill
POSTGRES_USER=windmill
POSTGRES_PASSWORD=CHANGE_ME_STRONG_PASSWORD

# ─── Windmill ─────────────────────────────────────────────────────
WM_BASE_URL=http://localhost:8000
# 프로덕션 도메인 사용 시: WM_BASE_URL=https://windmill.example.com

# ─── SearXNG ──────────────────────────────────────────────────────
# 64자 랜덤 문자열 (openssl rand -hex 32 로 생성)
SEARXNG_SECRET_KEY=CHANGE_ME_64_CHAR_RANDOM_STRING

# ─── Crawl4AI ────────────────────────────────────────────────────
CRAWL4AI_MAX_CONCURRENT_TASKS=5
```

---

## 3. Docker Compose (전체 스택)

```yaml
# docker-compose.yml
version: "3.8"

services:

  # ─── 데이터베이스 ──────────────────────────────────────────────
  db:
    image: postgres:16
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${POSTGRES_DB:-windmill}
      POSTGRES_USER: ${POSTGRES_USER:-windmill}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - windmill_db:/var/lib/postgresql/data
    networks: [windmill-net]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER:-windmill}"]
      interval: 10s
      timeout: 5s
      retries: 5

  # ─── Windmill 서버 ─────────────────────────────────────────────
  windmill_server:
    image: ghcr.io/windmill-labs/windmill:main
    pull_policy: always
    restart: unless-stopped
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=postgresql://${POSTGRES_USER:-windmill}:${POSTGRES_PASSWORD}@db/${POSTGRES_DB:-windmill}
      - MODE=server
      - BASE_URL=${WM_BASE_URL:-http://localhost:8000}
      - RUST_LOG=info
    depends_on:
      db:
        condition: service_healthy
    networks: [windmill-net]
    volumes:
      - windmill_logs:/tmp/windmill/logs

  # ─── Windmill 워커 (기본: HTTP, Python, 데이터 처리) ──────────
  windmill_worker:
    image: ghcr.io/windmill-labs/windmill:main
    pull_policy: always
    restart: unless-stopped
    environment:
      - DATABASE_URL=postgresql://${POSTGRES_USER:-windmill}:${POSTGRES_PASSWORD}@db/${POSTGRES_DB:-windmill}
      - MODE=worker
      - WORKER_GROUP=default
      - NUM_WORKERS=3
      - TIMEOUT=99999
    depends_on:
      - windmill_server
    networks: [windmill-net]
    volumes:
      - windmill_logs:/tmp/windmill/logs
    deploy:
      resources:
        limits:
          memory: 2G

  # ─── Windmill reports 워커 (Playwright/Chromium 전용) ─────────
  windmill_worker_reports:
    image: ghcr.io/windmill-labs/windmill:main
    pull_policy: always
    restart: unless-stopped
    environment:
      - DATABASE_URL=postgresql://${POSTGRES_USER:-windmill}:${POSTGRES_PASSWORD}@db/${POSTGRES_DB:-windmill}
      - MODE=worker
      - WORKER_GROUP=reports
      - NUM_WORKERS=1
      - TIMEOUT=99999
    depends_on:
      - windmill_server
    networks: [windmill-net]
    volumes:
      - windmill_logs:/tmp/windmill/logs
    deploy:
      replicas: 2           # 병렬 Playwright 작업용 2개 인스턴스
      resources:
        limits:
          cpus: "2"
          memory: 4096M     # Chromium은 메모리 많이 사용

  # ─── Windmill LSP (에디터 자동완성) ───────────────────────────
  lsp:
    image: ghcr.io/windmill-labs/windmill-lsp:latest
    restart: unless-stopped
    ports:
      - "3001:3001"
    networks: [windmill-net]

  # ─── SearXNG 메타 검색 엔진 ────────────────────────────────────
  searxng_redis:
    image: docker.io/valkey/valkey:7-alpine
    command: valkey-server --save 30 1 --loglevel warning
    restart: unless-stopped
    networks: [windmill-net]
    volumes: [searxng_redis:/data]
    cap_drop: [ALL]
    cap_add: [SETGID, SETUID, DAC_OVERRIDE]

  searxng:
    image: docker.io/searxng/searxng:latest
    restart: unless-stopped
    ports:
      - "8080:8080"         # 디버깅용 (프로덕션에서 제거 가능)
    volumes:
      - ./searxng:/etc/searxng:rw
    environment:
      - SEARXNG_BASE_URL=http://searxng:8080/
      - SEARXNG_SECRET_KEY=${SEARXNG_SECRET_KEY}
    cap_drop: [ALL]
    cap_add: [CHOWN, SETGID, SETUID]
    depends_on: [searxng_redis]
    networks: [windmill-net]

  # ─── Crawl4AI 콘텐츠 추출 서비스 ──────────────────────────────
  crawl4ai:
    image: unclecode/crawl4ai:latest
    restart: unless-stopped
    ports:
      - "11235:11235"
    volumes:
      - /dev/shm:/dev/shm   # Chromium 성능에 중요
    shm_size: "1g"
    environment:
      - MAX_CONCURRENT_TASKS=${CRAWL4AI_MAX_CONCURRENT_TASKS:-5}
    networks: [windmill-net]
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:11235/health"]
      interval: 30s
      timeout: 10s
      retries: 3
    deploy:
      resources:
        limits:
          memory: 4G

networks:
  windmill-net:
    driver: bridge

volumes:
  windmill_db:
  windmill_logs:
  searxng_redis:
```

---

## 4. SearXNG 설정 (searxng/settings.yml)

```yaml
use_default_settings: true

server:
  port: 8080
  bind_address: "0.0.0.0"
  secret_key: ""         # .env의 SEARXNG_SECRET_KEY로 주입됨
  limiter: false         # 사설 인스턴스: 속도 제한 비활성화
  image_proxy: false     # 이미지 프록시 불필요

search:
  safe_search: 0         # 필터 없음 (리서치용)
  default_lang: "en"
  formats:
    - html
    - json               # API 접근에 필수 — 없으면 API 사용 불가

# 사용할 엔진 명시 (모두 기본 활성화)
engines:
  - name: duckduckgo
    engine: duckduckgo
    shortcut: ddg
    timeout: 4.0
    disabled: false

  - name: bing
    engine: bing
    shortcut: bi
    timeout: 4.0
    disabled: false

  - name: brave
    engine: brave
    shortcut: br
    timeout: 4.0
    disabled: false

  - name: google
    engine: google
    shortcut: g
    timeout: 5.0
    disabled: false

  - name: startpage
    engine: startpage
    shortcut: sp
    timeout: 5.0
    disabled: false

  - name: wikipedia
    engine: wikipedia
    shortcut: wp
    timeout: 3.0
    disabled: false

  - name: hackernews
    engine: hn
    shortcut: hn
    timeout: 4.0
    disabled: false

  - name: arxiv
    engine: arxiv
    shortcut: ax
    timeout: 5.0
    disabled: false

redis:
  url: redis://searxng_redis:6379/0
```

---

## 5. 초기 배포 절차

### 5.1 서버 준비 (Ubuntu 22.04 기준)

```bash
# Docker 설치
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# 프로젝트 디렉토리 생성
mkdir -p ~/windmill-project/searxng
cd ~/windmill-project

# .env 설정
cp .env.example .env
# .env 파일을 열어 비밀번호, 시크릿 키 설정
nano .env

# SearXNG secret_key 생성
openssl rand -hex 32
# → 출력값을 .env의 SEARXNG_SECRET_KEY에 입력
```

### 5.2 SearXNG 설정 파일 생성

```bash
# searxng/settings.yml 파일 생성 후 위의 설정 내용 붙여넣기
nano ~/windmill-project/searxng/settings.yml
```

### 5.3 스택 시작

```bash
cd ~/windmill-project
docker compose up -d

# 상태 확인
docker compose ps
docker compose logs windmill_server --tail=50
```

### 5.4 초기 로그인

- Windmill UI: `http://localhost:8000`
- 기본 계정: `admin@windmill.dev` / `changeme`
- **즉시 비밀번호 변경** (Settings → Account)

### 5.5 서비스 연결 확인

```bash
# SearXNG JSON API 테스트
curl "http://localhost:8080/search?q=test&format=json" | jq '.results | length'
# → 숫자가 나와야 함 (0 이상)

# Crawl4AI 헬스 체크
curl http://localhost:11235/health
# → {"status": "ok"}
```

---

## 6. Google Cloud 설정

### 6.1 프로젝트 및 API 활성화

```bash
# Google Cloud SDK 설치 후:
gcloud projects create windmill-research-YOURNAME
gcloud config set project windmill-research-YOURNAME
gcloud services enable gmail.googleapis.com sheets.googleapis.com
```

### 6.2 OAuth 2.0 자격증명 생성 (개인 Gmail 사용 시)

1. https://console.cloud.google.com → APIs & Services → Credentials
2. Create Credentials → OAuth client ID
3. Application type: **Web application**
4. Authorized redirect URIs 추가:
   - `http://localhost:8000/api/oauth/callback/gmail`
   - `http://localhost:8000/api/oauth/callback/gsheet`
5. Client ID와 Client Secret 복사

### 6.3 Windmill OAuth 설정

1. Windmill UI → Settings (관리자) → Instance → Auth/OAuth
2. 항목 추가:
   ```json
   {
     "gmail": {
       "client_id": "YOUR_CLIENT_ID",
       "client_secret": "YOUR_CLIENT_SECRET"
     },
     "gsheet": {
       "client_id": "YOUR_CLIENT_ID",
       "client_secret": "YOUR_CLIENT_SECRET"
     }
   }
   ```
3. Windmill UI → Resources → Add Resource → `gmail` 선택 → Google 계정 로그인
4. Windmill UI → Resources → Add Resource → `gsheet` 선택 → Google 계정 로그인

### 6.4 서비스 계정 설정 (Google Workspace 사용 시, 선택사항)

```bash
# 서비스 계정 생성
gcloud iam service-accounts create windmill-reporter \
  --display-name="Windmill Reporter"

# 키 생성 (JSON 파일)
gcloud iam service-accounts keys create ./service-account.json \
  --iam-account=windmill-reporter@windmill-research-YOURNAME.iam.gserviceaccount.com
```

**DWD 설정 (Workspace 관리자 콘솔에서):**
1. admin.google.com → Security → API Controls → Domain-wide delegation
2. Add new → Client ID (서비스 계정의 숫자 ID)
3. Scopes:
   - `https://www.googleapis.com/auth/gmail.send`
   - `https://www.googleapis.com/auth/spreadsheets`

**서비스 계정 키 → Windmill 시크릿으로 저장:**
```bash
# service-account.json 내용을 Windmill 시크릿에 저장
# Windmill UI → Variables → New Variable
# Path: u/admin/google_sa_key
# Value: (service-account.json 파일 전체 내용)
# Secret: ON
```

---

## 7. Windmill 변수/시크릿 설정

Windmill UI → Variables → New Variable 에서 모두 추가.

| 경로 | 값 | Secret | 용도 |
|---|---|---|---|
| `u/admin/openrouter_api_key` | `sk-or-v1-...` | ✅ | OpenRouter API 키 |
| `u/admin/searxng_url` | `http://searxng:8080` | ❌ | SearXNG 내부 URL |
| `u/admin/crawl4ai_url` | `http://crawl4ai:11235` | ❌ | Crawl4AI 내부 URL |
| `u/admin/google_sa_key` | `{전체 JSON}` | ✅ | 서비스 계정 키 (선택) |
| `u/admin/sheets_id` | `스프레드시트_ID` | ❌ | 기본 Sheets ID |
| `u/admin/report_recipient` | `team@company.com` | ❌ | 기본 수신 이메일 |

**Windmill Resources (OAuth 방식):**
- `u/admin/gmail_oauth` — Gmail OAuth 리소스 (유형: `gmail`)
- `u/admin/gsheets_oauth` — Google Sheets OAuth 리소스 (유형: `gsheet`)

---

## 8. 업데이트 절차

```bash
# 이미지 업데이트
cd ~/windmill-project
docker compose pull
docker compose up -d

# SearXNG 설정 변경 후 적용
docker compose restart searxng

# 로그 확인
docker compose logs -f windmill_worker --tail=100
```

---

## 9. 리소스 요구사항

| 서비스 | CPU | RAM |
|---|---|---|
| windmill_server | 0.5 core | 512MB |
| windmill_worker (×1) | 0.5 core | 512MB |
| windmill_worker_reports (×2) | 2 core | 4GB |
| db (PostgreSQL) | 0.5 core | 512MB |
| searxng | 0.5 core | 256MB |
| crawl4ai | 1 core | 4GB |
| lsp | 0.2 core | 256MB |
| **합계** | **~5 core** | **~10GB** |

**권장 서버 사양:** 8 vCPU, 16GB RAM, 50GB SSD
**최소 서버 사양:** 4 vCPU, 8GB RAM (crawl4ai 메모리 제한 조정 필요)
