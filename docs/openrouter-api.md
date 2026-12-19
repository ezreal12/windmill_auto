# OpenRouter API: 완전 기술 레퍼런스

## 1. OpenRouter란?

OpenRouter는 단일 OpenAI 호환 API 엔드포인트로 500+ 모델에 접근할 수 있는 LLM 게이트웨이입니다.
- 제공사: OpenAI, Anthropic, Google, Meta, Mistral, DeepSeek 등 60+ 공급자
- 단일 API 키로 모든 모델 사용 가능
- 자동 fallback, 통합 청구, 프롬프트 캐싱 지원

**아키텍처:**
```
앱 → OpenRouter (https://openrouter.ai/api/v1) → 각 LLM Provider → 응답 반환
```

---

## 2. 인증

```
Authorization: Bearer <YOUR_OPENROUTER_API_KEY>
```

선택적 헤더 (OpenRouter 랭킹 향상):
```
HTTP-Referer: https://yourapp.com
X-OpenRouter-Title: Your App Name
```

---

## 3. API 엔드포인트

**Base URL:** `https://openrouter.ai/api/v1`

| 엔드포인트 | 메서드 | 용도 |
|---|---|---|
| `/chat/completions` | POST | 채팅 응답 생성 (주 엔드포인트) |
| `/models` | GET | 사용 가능한 모델 목록 |
| `/generation?id=<gen_id>` | GET | 특정 생성의 토큰 수/비용 조회 |

### Chat Completions 주요 파라미터

| 파라미터 | 타입 | 기본값 | 설명 |
|---|---|---|---|
| `model` | string | 필수 | 모델 ID |
| `messages` | array | 필수 | 대화 메시지 배열 |
| `temperature` | float | 1.0 | 무작위성 (0.0-2.0) |
| `max_tokens` | int | — | 최대 출력 토큰 수 |
| `stream` | bool | false | SSE 스트리밍 활성화 |
| `response_format` | object | — | 구조화된 JSON 출력 |
| `models` | array | — | Fallback 모델 목록 |

---

## 4. 주요 모델 목록

### 무료 모델 (50 req/day, 20 RPM 제한)
| 모델 | 컨텍스트 | 특징 |
|---|---|---|
| `openai/gpt-oss-120b:free` | 131K | OpenAI 117B MoE |
| `nvidia/nemotron-3-super-120b:free` | 1M | NVIDIA 120B, 강력한 추론 |
| `google/gemma-4-26b-a4b-it:free` | 256K | Google 26B, 멀티모달 |

### 유료 모델 (보고서 생성에 추천)
| 모델 | 컨텍스트 | 입력 $/1M | 출력 $/1M | 특징 |
|---|---|---|---|---|
| `anthropic/claude-sonnet-4` | 200K | ~$3 | ~$15 | 최고 품질, 구조화 출력 |
| `anthropic/claude-opus-4` | 200K | ~$15 | ~$75 | 최고 지능 |
| `google/gemini-2.5-pro-preview` | 1M | $1.25 | $10 | 대용량 컨텍스트 |
| `google/gemini-2.5-flash` | 1M | $0.30 | $2.50 | 빠르고 저렴, **보고서 생성 추천** |
| `openai/gpt-4.1` | 128K | $2 | $8 | 안정적, 명령 준수 |
| `openai/gpt-4.1-mini` | 128K | $0.40 | $1.60 | 저렴, 성능 우수 |
| `deepseek/deepseek-v3` | 128K | $0.32 | $1.28 | 오픈소스, 인기 |

**보고서 생성 추천 설정:**
```json
{
  "models": [
    "google/gemini-2.5-flash",
    "anthropic/claude-sonnet-4",
    "openai/gpt-4.1-mini"
  ],
  "temperature": 0.2,
  "max_tokens": 4096
}
```

---

## 5. 코드 예제

### TypeScript - fetch 사용

```typescript
const OPENROUTER_API_KEY = process.env.OPENROUTER_API_KEY!;
const BASE_URL = "https://openrouter.ai/api/v1";

async function generateReport(data: string): Promise<string> {
  const response = await fetch(`${BASE_URL}/chat/completions`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${OPENROUTER_API_KEY}`,
      "Content-Type": "application/json",
      "HTTP-Referer": "https://yourapp.com",
      "X-OpenRouter-Title": "Windmill Automation",
    },
    body: JSON.stringify({
      model: "anthropic/claude-sonnet-4",
      messages: [
        {
          role: "system",
          content: "You are an expert data analyst. Generate concise, structured reports from collected web data.",
        },
        {
          role: "user",
          content: `Analyze the following data and generate a structured report:\n\n${data}`,
        },
      ],
      temperature: 0.3,
      max_tokens: 4096,
    }),
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(`OpenRouter error ${response.status}: ${JSON.stringify(error)}`);
  }

  const result = await response.json();
  return result.choices[0].message.content;
}
```

### TypeScript - OpenAI SDK (drop-in 교체)

```typescript
// npm install openai
import OpenAI from "openai";

const client = new OpenAI({
  baseURL: "https://openrouter.ai/api/v1",
  apiKey: process.env.OPENROUTER_API_KEY!,
  defaultHeaders: {
    "HTTP-Referer": "https://yourapp.com",
    "X-OpenRouter-Title": "Windmill Automation",
  },
});

const response = await client.chat.completions.create({
  model: "google/gemini-2.5-flash",
  messages: [
    { role: "system", content: "You are a report generation assistant." },
    { role: "user", content: "Generate a summary report from this data..." },
  ],
  temperature: 0.2,
  max_tokens: 2048,
});

console.log(response.choices[0].message.content);
```

### Python - OpenAI SDK (추천)

```python
# pip install openai
import os
from openai import OpenAI

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
    default_headers={
        "HTTP-Referer": "https://yourapp.com",
        "X-OpenRouter-Title": "Windmill Automation",
    },
)

response = client.chat.completions.create(
    model="anthropic/claude-sonnet-4",
    messages=[
        {"role": "system", "content": "You generate structured reports."},
        {"role": "user", "content": "Report on this data: ..."},
    ],
    temperature=0.3,
    max_tokens=4096,
)

print(response.choices[0].message.content)
```

---

## 6. 요금 및 제한

| 티어 | 일일 요청 | RPM | 비고 |
|---|---|---|---|
| 무료 (크레딧 없음) | 50 | 20 | 무료 모델만 |
| Pay-as-you-go | 제한 없음 | 높음 | 5.5% 플랫폼 수수료 |

**보고서 생성 비용 예시** (입력 2K + 출력 1K 토큰):
| 모델 | 예상 비용 |
|---|---|
| `gemini-2.5-flash` | ~$0.003 |
| `gpt-4.1-mini` | ~$0.002 |
| `claude-sonnet-4` | ~$0.021 |

---

## 7. 보고서 생성 프롬프트 템플릿

### 시스템 프롬프트
```
You are an expert business intelligence analyst. Your job is to analyze raw collected data and generate clear, structured reports. Follow these rules:

1. Extract only factual, verifiable insights from the provided data
2. Organize findings under clear headings
3. Quantify findings with numbers when data is available
4. Flag data gaps or inconsistencies explicitly
5. End with 3-5 actionable recommendations
6. Use professional, concise language — no padding or filler text
```

### 사용자 프롬프트 템플릿
```
Analyze the following collected web data and generate a structured report.

## Source Data
{collected_data}

## Report Requirements
- Title: {report_title}
- Date range covered: {date_range}
- Target audience: {audience}
- Focus areas: {focus_areas}

Generate the report with the following sections:
1. Executive Summary (2-3 sentences)
2. Key Findings (bullet points with data)
3. Trend Analysis
4. Notable Anomalies or Gaps
5. Recommendations (3-5 actionable items)
6. Data Quality Notes
```

**프롬프트 핵심 원칙:**
- 보고서용 temperature: 0.1~0.3 (일관성 위해 낮게)
- 출력 형식 명시: "Use markdown headers", "Return JSON"
- 할루시네이션 방지: "Only report what is explicitly present in the data"

---

## 8. 구조화된 JSON 출력 (Structured Output)

```python
REPORT_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "web_data_report",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "generated_at": {"type": "string"},
                "executive_summary": {"type": "string"},
                "key_findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "finding": {"type": "string"},
                            "significance": {"type": "string", "enum": ["high", "medium", "low"]},
                            "supporting_data": {"type": "string"}
                        },
                        "required": ["finding", "significance", "supporting_data"],
                        "additionalProperties": False
                    }
                },
                "trends": {"type": "array", "items": {"type": "string"}},
                "anomalies": {"type": "array", "items": {"type": "string"}},
                "recommendations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                            "rationale": {"type": "string"}
                        },
                        "required": ["action", "priority", "rationale"],
                        "additionalProperties": False
                    }
                },
                "data_quality_score": {"type": "number"}
            },
            "required": ["title", "generated_at", "executive_summary", "key_findings",
                        "trends", "anomalies", "recommendations", "data_quality_score"],
            "additionalProperties": False
        }
    }
}
```

---

## 9. 에러 처리 및 재시도 전략

### 에러 코드
| 코드 | 의미 | 조치 |
|---|---|---|
| 400 | 잘못된 요청 | 수정 후 재시도 없음 |
| 401 | 인증 실패 | API 키 확인 |
| 402 | 크레딧 부족 | 크레딧 충전 |
| 408 | 요청 타임아웃 | Exponential backoff 재시도 |
| 429 | 요청 제한 | Exponential backoff 재시도 |
| 502 | 모델/공급자 오류 | Backoff 재시도 또는 모델 변경 |

### Python 재시도 로직

```python
import time
import random

RETRYABLE_CODES = {408, 429, 502, 503}

def call_openrouter_with_retry(messages, model="anthropic/claude-sonnet-4",
                                max_retries=4, base_delay=1.0):
    for attempt in range(max_retries + 1):
        response = requests.post(
            f"{BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                     "Content-Type": "application/json"},
            json={"model": model, "messages": messages},
            timeout=120,
        )

        if response.status_code == 200:
            return response.json()

        if response.status_code not in RETRYABLE_CODES or attempt == max_retries:
            raise RuntimeError(f"OpenRouter error {response.status_code}: {response.json()}")

        delay = min(base_delay * (2 ** attempt) + random.uniform(0, 1), 30.0)
        time.sleep(delay)
```

---

## 10. 긴 데이터 처리 전략

**전략 1: Chunk + Map-Reduce**
```python
def generate_report_from_long_data(data: str, chunk_size: int = 50_000) -> str:
    chunks = [data[i:i+chunk_size*4] for i in range(0, len(data), chunk_size*4)]

    # Phase 1: 각 청크 요약
    summaries = []
    for chunk in chunks:
        summary = call_openrouter(messages=[
            {"role": "system", "content": "Extract key facts. Be concise."},
            {"role": "user", "content": chunk},
        ], model="google/gemini-2.5-flash", max_tokens=1024)
        summaries.append(summary["choices"][0]["message"]["content"])

    # Phase 2: 최종 보고서 생성
    combined = "\n\n---\n\n".join(summaries)
    return call_openrouter(messages=[
        {"role": "system", "content": "Generate unified structured report."},
        {"role": "user", "content": combined},
    ], model="anthropic/claude-sonnet-4", max_tokens=4096)
```

**전략 2: 1M 컨텍스트 모델 사용** - `google/gemini-2.5-flash`는 1M 토큰 지원

---

## 공식 리소스

- 퀵스타트: https://openrouter.ai/docs/quickstart
- API 레퍼런스: https://openrouter.ai/docs/api/reference/overview
- 모델 브라우저: https://openrouter.ai/models
- 무료 모델: https://openrouter.ai/collections/free-models
- 요금: https://openrouter.ai/pricing
