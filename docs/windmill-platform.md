# Windmill 플랫폼 완전 기술 레퍼런스

## 1. Windmill이란?

Windmill(windmill.dev)은 빠른 오픈소스 워크플로우 엔진 및 개발자 플랫폼입니다.
- Retool, n8n, Airflow, Prefect, Kestra, Temporal의 대안
- TypeScript, Python, Go, Bash, SQL 등 표준 언어로 스크립트 작성
- 모든 스크립트 → API 엔드포인트 + 트리거 가능한 잡 + 자동 생성 UI 폼
- 라이선스: AGPLv3 오픈소스 (Enterprise Edition은 SAML/SCIM, 감사 로그, Git 동기화 추가)

---

## 2. 핵심 개념

### Scripts
- 최소 단위. `main` 함수를 가진 단일 파일
- 타입 어노테이션에서 JSON Schema 자동 생성 → UI 폼 자동 렌더링
- 내용 해시로 버전 관리 (불변)
- 지원 언어: TypeScript(Bun/Deno), Python, Go, PHP, Bash, SQL, Rust, C#, R, Ruby

### Flows
- 스크립트들의 DAG (방향성 비순환 그래프)
- 시각적 편집기 또는 YAML (OpenFlow 명세)로 구성
- 각 스텝 출력은 JavaScript 표현식(Input Transforms)으로 다음 스텝에 전달

### Flows 제어 구조
- **For Loop**: 배열 반복, 병렬 실행 지원
- **Branch One**: 조건부 분기 (JS 조건식)
- **Branch All**: 모든 브랜치 병렬 실행
- **While Loop**: 조건 충족 시까지 반복
- **Error Handler**: 스텝 실패 시 실행되는 전용 스크립트
- **Retry**: 스텝별 재시도 설정 (고정/지수 백오프)
- **Suspend/Approval**: 사람의 승인 대기 (Human-in-the-loop)
- **Sleep**: 고정 시간 대기 (워커 해제)
- **Cache**: 스텝 결과 N초간 캐시
- **Early Stop**: 조건 충족 시 플로우 중단

### Resources (리소스)
- 써드파티 서비스의 자격증명/설정을 저장하는 구조화된 JSON 객체
- 각 리소스는 "Resource Type"으로 스키마 정의 (gmail, gsheets, postgresql 등)
- 저장 시 암호화, 실행 시 주입
- OAuth 토큰 자동 관리

### Variables & Secrets
- 재사용 가능한 값의 키-값 저장소
- 모든 변수는 워크스페이스별 대칭 키로 암호화
- Secret 변수: 로그와 UI에서 마스킹

### Schedules
- CRON 기반 스크립트/플로우 예약 실행
- 시각적 빌더 또는 raw CRON 표현식
- Error Handler / Recovery Handler 지원
- Trigger Script 패턴: 마지막 실행 이후 새 데이터만 처리

---

## 3. 스크립트 작성

### TypeScript (Bun - 권장)

```typescript
import * as wmill from "windmill-client";

export async function main(
  search_query: string,
  max_results: number = 10,
  api_key: string,
  tags: string[] = []
): Promise<{ results: string[]; count: number }> {
  const resp = await fetch(
    `https://api.example.com/search?q=${encodeURIComponent(search_query)}&limit=${max_results}`,
    { headers: { Authorization: `Bearer ${api_key}` } }
  );
  const data = await resp.json();
  return { results: data.items, count: data.items.length };
}
```

npm 패키지 직접 import: `import axios from "npm:axios"` (락파일 자동 생성)

### Python

```python
import wmill
import requests

def main(
    search_topic: str,
    keywords: list[str],
    max_pages: int = 5
) -> dict:
    api_key = wmill.get_variable("u/admin/serpapi_key")
    results = []
    for keyword in keywords:
        resp = requests.get(
            "https://serpapi.com/search",
            params={"q": f"{search_topic} {keyword}", "api_key": api_key}
        )
        results.extend(resp.json().get("organic_results", []))
    return {"results": results, "total": len(results)}
```

---

## 4. 파라미터/입력 처리

main 함수의 타입 어노테이션에서 자동 생성됨:

| Python/TS 타입 | Windmill UI |
|---|---|
| `string` | 텍스트 입력 |
| `number`, `integer` | 숫자 입력 |
| `boolean` | 체크박스 |
| `"opt1" \| "opt2"` | 드롭다운 |
| `string[]` | 다중 값 입력 |
| `Gmail` (Resource Type) | 리소스 선택기 |
| `Optional` (with default) | 선택적 필드 |

### Resource 타입 (Python TypedDict)
```python
from typing import TypedDict

class Gmail(TypedDict):
    token: str

def main(gmail_auth: Gmail, to_email: str, subject: str, body: str):
    ...
```

---

## 5. 스케쥴링

```
cron 예시:
- */15 * * * *     : 15분마다
- 0 8 * * 1-5      : 평일 오전 8시
- 0 0 * * *        : 매일 자정
- 0 9 * * 1        : 매주 월요일 오전 9시
```

생성 방법:
1. 스크립트/플로우 Settings → Schedule enabled 토글 → CRON + 인수 설정
2. 메뉴 → Schedules → New Schedule → 스크립트/플로우 선택

---

## 6. 리소스 타입 (Gmail, Google Sheets)

### OAuth 설정 (자체 호스팅)
1. Google Cloud 프로젝트 생성 → Gmail API, Sheets API 활성화
2. OAuth 2.0 자격증명 (Web Application) 생성
3. Authorized Redirect URL: `https://<windmill-domain>/api/oauth/callback/gmail`
4. Windmill Instance Settings → Auth/OAuth → OAuth 클라이언트 ID + Secret 등록
5. 사용자가 Google 계정으로 로그인 → 토큰 자동 리소스로 저장

### Gmail 전송 스크립트 (TypeScript)
```typescript
export async function main(
  gmail_auth: { token: string },
  to_email: string,
  subject: string,
  message: string,
  user_id: string = "me"
) {
  const token = gmail_auth.token;
  const text = `From: <${user_id}>\nTo: <${to_email}>\nSubject: ${subject}\n\r ${message}`;
  const encoded = btoa(unescape(encodeURIComponent(text)))
    .replace(/\+/g, '-').replace(/\//g, '_');
  
  await fetch(`https://gmail.googleapis.com/gmail/v1/users/${user_id}/messages/send`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json"
    },
    body: JSON.stringify({ raw: encoded }),
  });
}
```

### Google Sheets 행 추가 (TypeScript)
```typescript
export async function main(
  gsheets_auth: { token: string },
  spreadsheet_id: string,
  sheet_name: string,
  rows: any[][]
) {
  await fetch(
    `https://sheets.googleapis.com/v4/spreadsheets/${spreadsheet_id}/values/${sheet_name}:append?valueInputOption=USER_ENTERED`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${gsheets_auth.token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ values: rows }),
    }
  );
}
```

---

## 7. 플로우 Input Transforms 참조 문법

| 참조 대상 | 문법 |
|---|---|
| 이전 스텝 결과 | `results.step_id.field` |
| 플로우 입력 | `flow_input.my_param` |
| 변수 | `variable("u/admin/my_key")` |
| 리소스 | `resource("u/admin/my_gmail")` |
| 루프 반복값 | `flow_input.iter.value` |
| 루프 인덱스 | `flow_input.iter.index` |

---

## 8. 시크릿/변수 저장 및 조회

### TypeScript
```typescript
import { getVariable, setVariable } from "windmill-client";
const apiKey = await getVariable("u/admin/openai_api_key");
await setVariable("u/admin/last_run_count", "42");
```

### Python
```python
import wmill
api_key = wmill.get_variable("u/admin/openai_api_key")
wmill.set_variable("u/admin/last_run_count", "42")

# 리소스 조회
gmail = wmill.get_resource("u/admin/my_gmail")
# {"token": "ya29...."}
```

### 컨텍스트 변수 (모든 잡에 자동 주입)
- `WM_TOKEN` — 현재 잡의 임시 인증 토큰
- `WM_WORKSPACE` — 워크스페이스 ID
- `BASE_INTERNAL_URL` — Windmill API 기본 URL
- `WM_JOB_ID` — 현재 잡 ID

### 상태 유지 (Trigger Script 패턴)
```typescript
// 마지막 실행 이후 처리된 항목 추적
const lastState = await wmill.getState() ?? { last_seen_ids: [] };
// ... 처리 후 ...
await wmill.setState({ last_seen_ids: [...newIds] });
```

---

## 9. 병렬 For Loop (핵심 성능 기법)

```yaml
id: parallel_search
value:
  type: forloopflow
  iterator:
    type: javascript
    expr: "results.query_generator.sub_queries"
  skip_failures: true
  parallel: true
  parallelism: 4        # 동시 최대 4개 실행
  modules:
    - id: search_one
      value:
        type: script
        path: f/research/search_web
      retry:
        constant: { attempts: 3, seconds: 5 }
      timeout: 30
      input_transforms:
        query:
          type: javascript
          expr: "flow_input.iter.value"
```

---

## 10. 에러 처리

### 스텝별 재시도
```yaml
retry:
  constant:
    attempts: 3
    seconds: 5
  exponential:
    attempts: 2
    multiplier: 2
    seconds: 3
```

### continue_on_error (선택적 스텝)
```yaml
continue_on_error: true
# 다음 스텝에서: results.step_id.error 존재 여부 확인
```

### Early Stop (입력 검증 실패)
```yaml
stop_after_if:
  expr: "results.validator.is_valid === false"
  error_message: "유효하지 않은 입력"
```

### 플로우 레벨 에러 핸들러
```yaml
failure_module: f/research/notify_error
# 오류 정보: {step_path, error_message, job_id, is_flow, workspace_id}
```

---

## 11. 배포 옵션

### Windmill Cloud
- app.windmill.dev (US/EU 리전)
- 무료: 1,000 실행/월, 워크스페이스 3개
- Gmail/Sheets OAuth 사전 구성됨

### 자체 호스팅 (Docker Compose)
```bash
curl -o docker-compose.yml https://raw.githubusercontent.com/windmill-labs/windmill/main/docker-compose.yml
curl -o .env https://raw.githubusercontent.com/windmill-labs/windmill/main/.env
docker compose up -d
```
구성: Windmill 서버 + 워커 + PostgreSQL + Caddy
최소 사양: 2 vCPU, 4GB RAM
기본 로그인: admin@windmill.dev / changeme

### Kubernetes
```bash
helm repo add windmill https://windmill-labs.github.io/windmill-helm-charts/
helm install windmill windmill/windmill -f values.yaml
```

---

## 12. 프로젝트에 필요한 스크립트 구조

```
f/
├── research_pipeline/
│   ├── input_validator.ts          # 입력 검증 및 정규화
│   ├── query_generator.ts          # LLM: 주제에서 검색 쿼리 생성
│   ├── search_web.ts               # 검색 API 호출 (Tavily/Serper)
│   ├── extract_content.ts          # HTML 정제 및 텍스트 추출
│   ├── summarize_chunk.ts          # LLM: 소스 요약
│   ├── aggregate_summaries.ts      # 모든 요약 통합
│   ├── generate_report.ts          # LLM: 최종 보고서 JSON 생성
│   ├── send_gmail.ts               # Gmail API 전송
│   ├── append_sheets.ts            # Google Sheets 행 추가
│   └── notify_error.ts             # 에러 알림
└── schedules/
    └── weekly_report.schedule.yaml
```

---

## 공식 리소스

- 문서: https://docs.windmill.dev
- Hub (사전 제작 스크립트): https://hub.windmill.dev
- GitHub: https://github.com/windmill-labs/windmill
- 자체 호스팅: https://docs.windmill.dev/docs/advanced/self_host
- 스케쥴링: https://docs.windmill.dev/docs/core_concepts/scheduling
- 리소스/시크릿: https://docs.windmill.dev/docs/core_concepts/variables_and_secrets
- AI Agent 스텝: https://docs.windmill.dev/docs/core_concepts/ai_agents
- OAuth 설정: https://docs.windmill.dev/docs/misc/setup_oauth
- 플로우 아키텍처: https://docs.windmill.dev/docs/flows/architecture
