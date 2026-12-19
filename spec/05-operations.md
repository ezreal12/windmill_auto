# 스펙 05 — 운영 가이드

## 1. 초기 셋업 체크리스트

### 인프라

- [ ] Docker + Docker Compose 설치 완료
- [ ] `docker-compose.yml` 배포 완료 (`docker compose up -d`)
- [ ] `.env` 파일 설정 완료 (비밀번호, 시크릿 키)
- [ ] `searxng/settings.yml` 생성 완료
- [ ] 모든 서비스 healthy 확인 (`docker compose ps`)
- [ ] SearXNG JSON API 응답 확인 (`curl http://localhost:8080/search?q=test&format=json`)
- [ ] Crawl4AI 헬스 확인 (`curl http://localhost:11235/health`)

### Google Cloud

- [ ] 프로젝트 생성 및 Gmail API, Sheets API 활성화
- [ ] OAuth 2.0 클라이언트 ID 생성 (Web Application)
- [ ] Redirect URI 추가 (`http://서버IP:8000/api/oauth/callback/gmail` 등)
- [ ] (Workspace 사용 시) 서비스 계정 생성 및 DWD 설정

### Windmill 설정

- [ ] 초기 관리자 비밀번호 변경
- [ ] OAuth 설정 (Instance Settings → Auth/OAuth → gmail, gsheet 추가)
- [ ] Gmail OAuth 리소스 생성 (`u/admin/gmail_oauth`)
- [ ] Google Sheets OAuth 리소스 생성 (`u/admin/gsheets_oauth`)
- [ ] 변수 설정 (아래 목록 참조)

### Windmill 변수 설정 목록

| 경로 | Secret | 값 |
|---|---|---|
| `u/admin/openrouter_api_key` | ✅ | `sk-or-v1-...` |
| `u/admin/searxng_url` | ❌ | `http://searxng:8080` |
| `u/admin/crawl4ai_url` | ❌ | `http://crawl4ai:11235` |
| `u/admin/sheets_id` | ❌ | 스프레드시트 ID |
| `u/admin/report_recipient` | ❌ | 관리자 이메일 |
| `u/admin/google_sa_key` | ✅ | SA JSON 전체 (선택사항) |

### Google Sheets 초기화

수동으로 스프레드시트 탭 생성 후 헤더 추가 (또는 첫 실행 시 자동 생성되도록 스크립트 수정):

**Reports 탭 헤더 (A1:J1):**
```
run_id | 날짜 | 주제 | 보고서 제목 | 요약 | 주요발견 수 | 소스 수 | 모델 | 상태 | 실행시간(초)
```

**Errors 탭 헤더 (A1:E1):**
```
날짜시간 | run_id | 실패 스텝 | 에러 메시지 | job_id
```

---

## 2. 스크립트 배포 절차

### Windmill UI를 통한 배포

1. Windmill UI → Scripts → New Script
2. 경로 입력: `f/research_pipeline/input_validator`
3. 언어: TypeScript (Bun)
4. 코드 붙여넣기 (스펙 04 참조)
5. Save
6. 위 과정을 10개 스크립트 모두 반복

### Flow 배포

1. Windmill UI → Flows → New Flow
2. YAML 편집기 탭 선택
3. 스펙 03의 YAML 내용 붙여넣기
4. Save

### Git 동기화 (Enterprise Edition 또는 수동)

```bash
# 로컬 windmill CLI 사용 시
wmill pull --workspace <workspace_id>
wmill push f/research_pipeline/
```

---

## 3. 테스트 절차

### dry_run으로 전체 파이프라인 테스트

Windmill UI → Flow 선택 → Run:

```json
{
  "topic": "테스트: Claude AI 최신 기능",
  "recipient_email": "본인이메일@example.com",
  "sheets_id": "YOUR_SHEETS_ID",
  "num_sub_queries": 2,
  "dry_run": true
}
```

**dry_run 체크 포인트:**
- Step 0~4: 정상 실행 (검색, 추출, 보고서 생성)
- Step 5: "skipped" 상태 반환 (실제 전송/기록 없음)
- 실행 로그에서 각 스텝 출력 확인

### 개별 스크립트 테스트

각 스크립트를 Windmill UI에서 개별 실행하여 입출력 검증.

**SearXNG 테스트:**
```json
{ "query": "AI trends 2026", "max_results": 3 }
```

**Crawl4AI 테스트:**
```bash
curl -X POST http://localhost:11235/crawl \
  -H "Content-Type: application/json" \
  -d '{"urls": ["https://example.com"], "browser_config": {"type": "BrowserConfig", "params": {"headless": true}}, "crawler_config": {"type": "CrawlerRunConfig", "params": {"cache_mode": "bypass"}}}'
```

---

## 4. 스케쥴 관리

### 스케쥴 생성

Windmill UI → Schedules → New Schedule:

```
Flow: f/research_pipeline/main_flow
CRON: 0 9 * * 1-5    (평일 오전 9시)
Arguments:
  topic: "AI 자동화 주간 동향"
  recipient_email: team@company.com
  sheets_id: YOUR_SHEETS_ID
  num_sub_queries: 4
  dry_run: false
```

### 스케쥴 일시 정지/재개

- Windmill UI → Schedules → 토글 스위치로 활성화/비활성화

### 수동 즉시 실행

- Windmill UI → Schedules → Run Now 버튼

---

## 5. 모니터링

### 실행 이력 확인

Windmill UI → Runs → 날짜/상태 필터로 조회

**주요 확인 지표:**
- 성공률: Completed / Total
- 평균 실행 시간: 정상적으로 30-90초 예상
- 자주 실패하는 스텝 파악

### Google Sheets로 모니터링

Reports 탭에서 직접 결과 확인. 상태 컬럼 필터링:
- `completed` — 정상
- 비어있음 — 진행 중 또는 오류

Errors 탭에서 실패 이력 확인.

### 서비스 상태 모니터링

```bash
# 전체 서비스 상태
docker compose ps

# 개별 서비스 로그
docker compose logs windmill_server --tail=100
docker compose logs windmill_worker --tail=100
docker compose logs crawl4ai --tail=50
docker compose logs searxng --tail=50

# 실시간 로그
docker compose logs -f windmill_worker
```

---

## 6. 비용 관리

### OpenRouter 사용량 확인

- https://openrouter.ai/account → Usage 탭
- 일별/월별 사용량 및 비용 확인

### 비용 절감 전략

| 전략 | 예상 절감 |
|---|---|
| `gemini-2.5-flash` 우선 사용 | claude-sonnet-4 대비 ~85% 절감 |
| `num_sub_queries: 2-3` 축소 | 쿼리당 ~$0.002 절감 |
| `max_results_per_query: 3` 축소 | 추출/요약 비용 감소 |
| 월 실행 횟수 제한 (스케쥴 조정) | 선형 비용 감소 |

### 월 비용 시뮬레이션

| 실행 빈도 | 모델 | 월 비용 |
|---|---|---|
| 매일 1회 (30회/월) | gemini-2.5-flash | ~$0.24/월 |
| 매일 1회 (30회/월) | claude-sonnet-4 | ~$1.20/월 |
| 평일 1회 (22회/월) | gemini-2.5-flash | ~$0.18/월 |

---

## 7. 트러블슈팅

### SearXNG가 JSON 응답 없음 (빈 결과)

**증상:** `format=json` 요청에 HTML 응답 반환

**원인:** `settings.yml`에 `json` 형식 미설정

**해결:**
```bash
# searxng/settings.yml 확인
cat searxng/settings.yml | grep -A5 "formats"

# formats 섹션이 없거나 json이 없으면 추가
# 그 후 재시작
docker compose restart searxng
```

---

### Crawl4AI가 페이지를 제대로 추출 못함

**증상:** 마크다운이 비어있거나 `word_count: 0`

**원인 1:** JS 렌더링 필요한 페이지인데 설정 부족

**원인 2:** 메모리 부족으로 Chromium 크래시

**해결:**
```bash
# Crawl4AI 메모리 로그 확인
docker compose logs crawl4ai --tail=50

# shm_size 증가 (docker-compose.yml 수정)
# shm_size: "2g"

# 재시작
docker compose up -d crawl4ai
```

---

### OpenRouter 429 에러 (속도 제한)

**증상:** `OpenRouter 오류 429`

**원인:** 병렬 LLM 요청이 너무 많음

**해결:**
1. `parallelism` 값 낮추기 (4 → 2)
2. 요약 스텝(Step 2c) 모델을 더 저렴한 것으로 변경
3. OpenRouter 계정에서 RPM 한도 확인

---

### Gmail 403 에러 (권한 거부)

**증상:** `Gmail 오류 403: Forbidden`

**원인 (개인 Gmail):** OAuth 토큰이 만료되었거나 스코프 불충분

**원인 (Workspace):** DWD 설정 미완료

**해결 (개인 Gmail):**
1. Windmill UI → Resources → `gmail_oauth` → 재인증
2. Google Cloud Console → OAuth 동의 화면 → 스코프에 `gmail.send` 포함 확인

**해결 (Workspace DWD):**
1. Google Admin Console → Security → API Controls → Domain-wide delegation
2. 서비스 계정 클라이언트 ID 등록 확인
3. 스코프 `https://www.googleapis.com/auth/gmail.send` 등록 확인
4. DWD 적용까지 최대 24시간 대기

---

### Google Sheets 403 에러 (시트 접근 거부)

**증상:** `Sheets 오류 403: The caller does not have permission`

**원인:** 서비스 계정에 스프레드시트 공유 미설정

**해결:**
1. Google Sheets → 공유 버튼
2. 서비스 계정 이메일 (`windmill-reporter@PROJECT.iam.gserviceaccount.com`) 추가
3. 편집자 권한 부여

---

### Step 4 보고서 생성 JSON 파싱 실패

**증상:** `JSON.parse 오류` 또는 `유효한 JSON 배열이 없음`

**원인:** LLM이 structured output 스키마를 무시하고 마크다운 응답

**해결:**
1. Fallback 모델 목록 확인 (`models` 배열의 순서)
2. `response_format`을 지원하지 않는 모델 제거
3. `gemini-2.5-flash` 또는 `claude-sonnet-4`로 고정

---

### 파이프라인이 10분 이상 걸림

**증상:** 타임아웃 또는 매우 느린 실행

**원인 체크:**
1. Crawl4AI가 JS 렌더링을 너무 많이 시도함
2. SearXNG 업스트림 엔진 차단 (Google IP 블록)
3. OpenRouter 응답 지연

**해결:**
```bash
# SearXNG 검색 직접 테스트 (속도 확인)
time curl "http://localhost:8080/search?q=test&format=json" | jq '.results | length'

# Crawl4AI 요청 직접 테스트
time curl -X POST http://localhost:11235/crawl -H "Content-Type: application/json" \
  -d '{"urls": ["https://news.ycombinator.com"], "browser_config": {"type": "BrowserConfig", "params": {"headless": true}}, "crawler_config": {"type": "CrawlerRunConfig", "params": {"cache_mode": "bypass"}}}'
```

---

## 8. 백업 및 복구

### Windmill 데이터 백업 (PostgreSQL)

```bash
# 백업
docker compose exec db pg_dump -U windmill windmill > backup_$(date +%Y%m%d).sql

# 복구
docker compose exec -T db psql -U windmill windmill < backup_20260519.sql
```

### 스크립트 코드 백업

Windmill UI → Settings → Export Workspace → JSON 다운로드

또는 각 스크립트 코드를 스펙 04 파일 기준으로 버전 관리.

---

## 9. 보안 체크리스트

- [ ] `.env` 파일 git 제외 (`.gitignore`에 추가)
- [ ] PostgreSQL 기본 비밀번호 변경
- [ ] SearXNG `secret_key` 랜덤 생성
- [ ] Windmill 관리자 비밀번호 변경
- [ ] OpenRouter API 키: 최소 권한 (월 한도 설정)
- [ ] Gmail 스코프: `gmail.send`만 사용
- [ ] Sheets 스코프: `spreadsheets` (읽기+쓰기)
- [ ] 서비스 계정 키 JSON을 Windmill Secret으로 저장 (파일시스템 X)
- [ ] SearXNG 외부 포트 8080: 프로덕션에서 방화벽으로 차단 (내부 접근만)
- [ ] Crawl4AI 외부 포트 11235: 프로덕션에서 방화벽으로 차단

```bash
# UFW 방화벽 (Ubuntu) 설정 예시
sudo ufw allow 8000/tcp   # Windmill UI만 외부 허용
sudo ufw deny 8080/tcp    # SearXNG 외부 차단
sudo ufw deny 11235/tcp   # Crawl4AI 외부 차단
sudo ufw allow 22/tcp     # SSH
sudo ufw enable
```

---

## 10. 서비스 URL 참조

| 서비스 | 내부 URL (컨테이너 간) | 외부 URL (브라우저) |
|---|---|---|
| Windmill UI | - | `http://서버IP:8000` |
| SearXNG | `http://searxng:8080` | `http://서버IP:8080` |
| Crawl4AI | `http://crawl4ai:11235` | `http://서버IP:11235` |
| LSP | `http://lsp:3001` | `http://서버IP:3001` |
| PostgreSQL | `db:5432` | 외부 노출 없음 |

**중요:** Windmill 스크립트 내에서 SearXNG와 Crawl4AI는 반드시 내부 URL (`searxng:8080`, `crawl4ai:11235`) 사용.
