# 신규 PC 설치 가이드

이 가이드를 따라 하면 새로운 Windows PC에서 Research Pipeline을 완전히 설치할 수 있습니다.

---

## 목차

1. [시스템 요구사항](#1-시스템-요구사항)
2. [사전 준비 — 가져올 값 목록](#2-사전-준비--가져올-값-목록)
3. [설치 순서](#3-설치-순서)
4. [서비스 접속 주소](#4-서비스-접속-주소)
5. [문제 해결](#5-문제-해결)

---

## 1. 시스템 요구사항

| 항목 | 최소 | 권장 |
|------|------|------|
| OS | Windows 10 21H2 | Windows 11 |
| RAM | 16GB | 32GB |
| CPU | 4코어 | 8코어 이상 |
| 저장공간 | 20GB 여유 | 50GB 이상 |
| Docker Desktop | 4.20+ (WSL2 필수) | 최신 버전 |
| Python | 3.7+ | 3.11+ |
| Git | 최신 버전 | — |

> **WSL2 필수**: Crawl4AI 컨테이너가 `/dev/shm` 공유 메모리를 사용하므로 Docker Desktop의 WSL2 백엔드가 반드시 활성화되어야 합니다.

---

## 2. 사전 준비 — 가져올 값 목록

설치 전에 아래 값들을 미리 준비해두세요.

### 직접 설정하는 값 (새로 만들기)

| 값 | 설명 | 예시 |
|----|------|------|
| `POSTGRES_PASSWORD` | PostgreSQL 비밀번호 (직접 설정) | `MyDB_Pass2026!` |
| `SEARXNG_SECRET_KEY` | SearXNG 비밀 키 (자동 생성 가능) | 64자리 랜덤 문자열 |
| Windmill 관리자 비밀번호 | Windmill 첫 실행 시 직접 설정 | `WM_Admin2026!` |

`SEARXNG_SECRET_KEY` 생성 방법:
```
python -c "import secrets; print(secrets.token_hex(32))"
```

### Google Cloud에서 가져올 값

기존 구글 계정의 OAuth 앱을 그대로 사용하는 경우 — `client_secret_*.json` 파일에 모두 있습니다:

| 값 | 위치 |
|----|------|
| `GOOGLE_CLIENT_ID` | `client_secret_*.json` 파일 내 `client_id` |
| `GOOGLE_CLIENT_SECRET` | `client_secret_*.json` 파일 내 `client_secret` |

새 구글 계정으로 설정하는 경우:
1. [Google Cloud Console](https://console.cloud.google.com/) 접속
2. 새 프로젝트 생성 (또는 기존 프로젝트 선택)
3. **APIs & Services → Library** 에서 아래 2개 API 활성화:
   - `Gmail API`
   - `Google Sheets API`
4. **APIs & Services → Credentials → + CREATE CREDENTIALS → OAuth 2.0 Client ID** 클릭
5. Application type: **Web application** 선택
6. Authorized redirect URIs에 아래 2개 추가:
   ```
   http://localhost:8000/api/oauth/callback/gmail
   http://localhost:8000/api/oauth/callback/gsheet
   ```
7. 생성 후 `client_id`와 `client_secret` 복사

### OpenRouter에서 가져올 값

| 값 | 위치 |
|----|------|
| `openrouter_api_key` | [openrouter.ai/keys](https://openrouter.ai/keys) 에서 발급 |

### Google Sheets에서 가져올 값

| 값 | 위치 |
|----|------|
| `sheets_id` | Sheets URL: `docs.google.com/spreadsheets/d/`**[이 부분]**`/edit` |

> 보고서를 기록할 Google Sheets 파일을 미리 만들어두세요.  
> 파이프라인 실행 시 "Reports" 탭을 자동으로 생성합니다.

---

## 3. 설치 순서

### 3-1. 코드 받기

```
git clone <저장소 URL>
cd windmill
```

### 3-2. 환경 파일 설정

`.env.example`을 복사하여 `.env`를 만들고, 값을 채웁니다:

```
copy .env.example .env
```

`.env` 파일을 메모장 등으로 열어 아래 항목을 실제 값으로 교체합니다:

```
POSTGRES_PASSWORD=강력한_비밀번호_입력
SEARXNG_SECRET_KEY=생성한_64자리_키_입력
GOOGLE_CLIENT_ID=Google_Cloud에서_복사한_값
GOOGLE_CLIENT_SECRET=Google_Cloud에서_복사한_값
WM_ADMIN_EMAIL=나중에_설정할_Windmill_이메일
WM_ADMIN_PASSWORD=나중에_설정할_Windmill_비밀번호
```

> `.env` 파일은 절대 git에 커밋하지 마세요. (`.gitignore`에 이미 등록됨)

### 3-3. Docker 서비스 시작

```
docker compose up -d
```

9개 컨테이너가 모두 기동됩니다. 약 1~2분 소요됩니다.

정상 기동 확인:
```
docker compose ps
```
모든 서비스 State가 `running` (healthy) 이어야 합니다.

### 3-4. Windmill 관리자 계정 생성 (최초 1회)

1. 브라우저에서 [http://localhost:8000](http://localhost:8000) 접속
2. 초기 설정 화면이 나타나면 이메일과 비밀번호 입력
   - `.env`의 `WM_ADMIN_EMAIL`, `WM_ADMIN_PASSWORD`와 동일하게 설정
3. 로그인 완료 확인

### 3-5. 파이프라인 자동 설치

아래 스크립트를 실행하면 Instance OAuth 등록, Variables 5개, 스크립트 10개, 플로우 1개가 자동으로 설치됩니다:

```
python setup_windmill.py
```

입력 요청 항목:
- Windmill 관리자 이메일 / 비밀번호
- OpenRouter API Key
- Google Sheets ID
- 보고서 수신 이메일

> **Instance OAuth (.env의 GOOGLE_CLIENT_ID/SECRET)** 도 이 단계에서 자동으로 등록됩니다.  
> `.env`에 값이 없으면 스크립트 실행 후 Windmill → Instance Settings → OAuth 에서 수동 등록하세요.

### 3-6. Gmail / Google Sheets OAuth 인증 (브라우저)

브라우저에서 아래 2개 URL에 순서대로 접속하여 Google 계정으로 로그인 후 동의합니다:

**Gmail 인증:**
```
http://localhost:8000/api/oauth/connect/gmail?workspace_id=admins
```

**Google Sheets 인증:**
```
http://localhost:8000/api/oauth/connect/gsheets?workspace_id=admins
```

> "이 앱은 Google에서 확인하지 않았습니다" 경고가 나타나면:
> **고급** 클릭 → **(안전하지 않음) localhost:8000으로 이동** 클릭

### 3-7. OAuth 리소스 생성

브라우저 동의를 완료한 **직후** 아래 스크립트를 실행합니다:

```
python setup_oauth_resources.py
```

이 스크립트가 하는 일:
- Windmill DB에서 OAuth 토큰을 읽어
- Gmail 및 Google Sheets 리소스를 자동으로 생성합니다

> **왜 이 스크립트가 필요한가?**  
> Windmill CE(무료 버전)의 알려진 버그로 인해, 브라우저 OAuth 동의를 완료해도  
> 리소스가 자동으로 생성되지 않습니다. 이 스크립트가 그 과정을 자동화합니다.

### 3-8. 테스트 실행

1. [http://localhost:8000](http://localhost:8000) → **Flows** → `main_flow` → **Run**
2. 입력값:
   ```
   topic: 테스트 주제 입력
   recipient_email: 수신할 이메일
   sheets_id: Google Sheets ID
   dry_run: true  ← 처음에는 반드시 true로 테스트
   ```
3. 성공 확인 후 `dry_run: false`로 실제 실행

---

## 4. 서비스 접속 주소

| 서비스 | 외부 접속 주소 | 용도 |
|--------|--------------|------|
| Windmill | http://localhost:8000 | 파이프라인 실행 및 관리 |
| SearXNG | http://localhost:8080 | 웹 검색 엔진 (내부 전용) |
| Crawl4AI | http://localhost:11235 | 콘텐츠 추출 서비스 (내부 전용) |
| Windmill LSP | http://localhost:3001 | 코드 에디터 자동완성 (내부 전용) |

---

## 5. 문제 해결

### 서비스가 시작되지 않는 경우
```
docker compose logs <서비스명>
```
예: `docker compose logs windmill_server`

### OAuth 토큰이 만료된 경우 (1시간마다 갱신 필요)
```
python setup_oauth_resources.py
```
같은 스크립트를 다시 실행하면 자동으로 갱신됩니다.

> **토큰 만료 증상**: 파이프라인 실행 시 Gmail 또는 Sheets 단계에서 401 오류 발생

### Windmill 로그인 토큰 만료 시
Windmill 토큰도 만료될 수 있습니다. 브라우저에서 재로그인하면 됩니다.

### Docker WSL2 오류 발생 시
Docker Desktop → Settings → General → **Use the WSL 2 based engine** 활성화 후 재시작

### 포트 충돌 발생 시
다른 프로그램이 8000, 8080, 11235, 3001 포트를 사용 중인 경우 `docker-compose.yml`에서 포트 변경:
```yaml
ports:
  - "8001:8000"  # 8001로 변경
```

---

## 요약 체크리스트

- [ ] Docker Desktop (WSL2 활성화) 설치
- [ ] Python 3.7+ 설치
- [ ] `git clone` 완료
- [ ] `.env` 파일 작성 완료 (6개 항목)
- [ ] `docker compose up -d` 실행 및 서비스 정상 기동
- [ ] Windmill 관리자 계정 생성 (브라우저)
- [ ] `python setup_windmill.py` 실행
- [ ] Gmail OAuth 브라우저 동의
- [ ] Google Sheets OAuth 브라우저 동의
- [ ] `python setup_oauth_resources.py` 실행
- [ ] `dry_run: true` 테스트 실행 성공
- [ ] `dry_run: false` 실제 실행 성공
