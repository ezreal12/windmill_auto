# 무료 자체 호스팅 웹 크롤링 도구 완전 가이드

## 도구 비교 요약

| 도구 | 라이선스 | 자체 호스팅 | 속도 제한 | JS 렌더링 | Docker | RAM | LLM 출력 |
|---|---|---|---|---|---|---|---|
| **Crawl4AI** | Apache 2.0 | Yes | 무제한 | Yes | 1개 | 1-4GB | 최우수 |
| **Firecrawl OSS** | AGPL-3.0 | Yes | 무제한 | Yes | 5개 | 8-12GB | 우수 |
| **Playwright (native)** | MIT | Yes (Windmill 내장) | 무제한 | Yes (풀) | 없음 | 200-500MB/탭 | 수동 처리 필요 |
| **Browserless OSS** | GPL (비상업) | Yes | 무제한 | Yes | 1개 | 1-4GB | 수동 처리 필요 |
| **spider-rs** | MIT | Yes (바이너리) | 무제한 | 선택적 | 없음 | <100MB | No |
| **Jina Reader** | 독점 | No (호스팅만) | 20-100 RPM | Yes (클라우드) | N/A | N/A | Yes |
| **curl_cffi** | MIT | Yes (라이브러리) | 무제한 | No | 없음 | <50MB | No |

---

## 1. Crawl4AI (최우선 추천)

Apache 2.0, Python, GitHub 58k+ Star. LLM-ready 마크다운 출력. Playwright 기반 내장 비동기 FastAPI 서버.

### Docker Compose

```yaml
services:
  crawl4ai:
    image: unclecode/crawl4ai:latest
    restart: unless-stopped
    ports:
      - "11235:11235"
    volumes:
      - /dev/shm:/dev/shm    # Chromium 성능에 중요
    shm_size: "1g"
    environment:
      - MAX_CONCURRENT_TASKS=5
    deploy:
      resources:
        limits:
          memory: 4G
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:11235/health"]
      interval: 30s
      timeout: 10s
      retries: 3
```

### API 엔드포인트

| 엔드포인트 | 메서드 | 용도 |
|---|---|---|
| `/crawl` | POST | 동기 크롤 |
| `/crawl/stream` | POST | NDJSON 스트리밍 |
| `/md` | POST | 마크다운 추출 |
| `/html` | POST | 전처리된 HTML |
| `/screenshot` | POST | 전체 페이지 PNG |
| `/pdf` | POST | PDF 생성 |
| `/health` | GET | 헬스 체크 |
| `/playground` | GET | 대화형 테스트 UI |

### TypeScript (Windmill)

```typescript
// Worker Group Tag: 없음 (기본 워커) - REST API 호출
export async function main(url: string) {
  const res = await fetch("http://crawl4ai:11235/crawl", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      urls: [url],
      browser_config: { type: "BrowserConfig", params: { headless: true } },
      crawler_config: {
        type: "CrawlerRunConfig",
        params: {
          cache_mode: "bypass",
          word_count_threshold: 10,
          remove_overlay_elements: true,
        }
      }
    })
  });
  const data = await res.json();
  return data.results[0].markdown;
}
```

### Python (Windmill)

```python
# requirements: httpx
import httpx, asyncio

async def main(url: str):
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post("http://crawl4ai:11235/crawl", json={
            "urls": [url],
            "browser_config": {"type": "BrowserConfig", "params": {"headless": True}},
            "crawler_config": {"type": "CrawlerRunConfig", "params": {
                "cache_mode": "bypass",
                "word_count_threshold": 10
            }}
        })
    result = r.json()
    return result["results"][0]["markdown"]
```

### 여러 URL 병렬 크롤

```python
# requirements: httpx
import httpx, asyncio

async def crawl_one(client: httpx.AsyncClient, url: str) -> dict:
    try:
        r = await client.post("http://crawl4ai:11235/crawl", json={
            "urls": [url],
            "browser_config": {"type": "BrowserConfig", "params": {"headless": True}},
            "crawler_config": {"type": "CrawlerRunConfig", "params": {"cache_mode": "bypass"}}
        }, timeout=60)
        data = r.json()
        return {"url": url, "markdown": data["results"][0]["markdown"], "error": None}
    except Exception as e:
        return {"url": url, "markdown": None, "error": str(e)}

def main(urls: list[str]) -> list[dict]:
    async def _run():
        async with httpx.AsyncClient() as client:
            tasks = [crawl_one(client, url) for url in urls]
            return await asyncio.gather(*tasks)
    return asyncio.run(_run())
```

**장점:** 가장 간단한 REST API, 내장 작업 큐, Prometheus 메트릭, 대화형 플레이그라운드, 멀티 아키 지원
**단점:** 이미지 1.4GB, 동시 세션당 1-4GB RAM 필요

---

## 2. Firecrawl OSS

AGPL-3.0, TypeScript/Node.js. 클라우드 서비스와 동일한 API. 자체 호스팅 시 무제한.

### Docker Compose

```bash
git clone https://github.com/mendableai/firecrawl
cd firecrawl
cp apps/api/.env.example apps/api/.env
# .env 편집 (BULL_AUTH_KEY 변경)
docker compose build && docker compose up -d
```

핵심 .env 설정:
```bash
PORT=3002
HOST=0.0.0.0
USE_DB_AUTHENTICATION=false   # Supabase 불필요
BULL_AUTH_KEY=CHANGEME        # 반드시 변경
NUM_WORKERS_PER_QUEUE=8
```

### TypeScript (Windmill)

```typescript
// npm: @mendable/firecrawl-js
import FirecrawlApp from "@mendable/firecrawl-js";

export async function main(url: string) {
  const app = new FirecrawlApp({
    apiKey: "any-key",  // USE_DB_AUTHENTICATION=false 시 무시됨
    apiUrl: "http://firecrawl-api:3002"
  });
  const result = await app.scrapeUrl(url, { formats: ["markdown"] });
  if (!result.success) throw new Error(result.error);
  return result.markdown;
}
```

### Python (Windmill)

```python
# requirements: firecrawl-py
from firecrawl import Firecrawl

def main(url: str) -> str:
    app = Firecrawl(api_key="any", api_url="http://firecrawl-api:3002")
    result = app.scrape(url, formats=["markdown"])
    return result.markdown

def crawl_site(root_url: str, limit: int = 50) -> list:
    app = Firecrawl(api_key="any", api_url="http://firecrawl-api:3002")
    return app.crawl(root_url, limit=limit, scrape_options={"formats": ["markdown"]})
```

**장점:** 클라우드 서비스와 동일한 API, 깔끔한 SDK, `/map` 엔드포인트로 사이트 구조 탐색
**단점:** 5개 Docker 서비스 필요, 최소 8GB RAM, AGPL 라이선스

---

## 3. Playwright in Windmill (내장)

Windmill의 `reports` 워커 그룹에 Chromium 사전 설치. 추가 인프라 불필요.

### 활성화

docker-compose.yml에서 `windmill_worker_reports` 서비스 활성화:
```yaml
windmill_worker_reports:
  image: ghcr.io/windmill-labs/windmill:main
  restart: unless-stopped
  environment:
    - DATABASE_URL=postgresql://windmill:windmill@db/windmill
    - MODE=worker
    - WORKER_GROUP=reports    # reports 그룹 가입
    - NUM_WORKERS=1
    - TIMEOUT=99999
  deploy:
    resources:
      limits:
        memory: 4096M
```

### TypeScript (Worker Tag: chromium)

```typescript
import { chromium } from "playwright";

export async function main(url: string) {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: [
      "--no-sandbox",
      "--single-process",     // 컨테이너에서 필수
      "--no-zygote",
      "--disable-setuid-sandbox",
      "--disable-dev-shm-usage",
      "--disable-gpu",
    ],
  });

  try {
    const context = await browser.newContext({
      userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    });
    // 이미지/폰트 차단으로 속도 향상
    await context.route("**/*.{png,jpg,jpeg,gif,svg,ico,woff,woff2}", r => r.abort());
    
    const page = await context.newPage();
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
    
    const title = await page.title();
    const text = await page.evaluate(() => document.body.innerText);
    return { title, text: text.substring(0, 50000) };
  } finally {
    await browser.close();
  }
}
```

### 봇 탐지 우회 (Stealth 모드)

```typescript
// Worker Tag: chromium
export async function main(url: string) {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--no-zygote"],
  });

  const context = await browser.newContext({
    userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    viewport: { width: 1366, height: 768 },
    locale: "ko-KR",
    timezoneId: "Asia/Seoul",
  });

  // 자동화 지문 마스킹
  await context.addInitScript(() => {
    Object.defineProperty(navigator, "webdriver", { get: () => undefined });
    Object.defineProperty(navigator, "plugins", { get: () => [1, 2, 3, 4, 5] });
  });

  const page = await context.newPage();
  await page.waitForTimeout(Math.floor(Math.random() * 2000) + 1000);  // 인간 행동 모사
  await page.goto(url, { waitUntil: "networkidle" });
  const content = await page.content();
  
  await browser.close();
  return content;
}
```

**장점:** 추가 인프라 없음, 풀 브라우저 기능 (쿠키, 세션, 폼), 표준 Playwright 코드
**단점:** 느림 (브라우저 오버헤드), 메모리 집약적

---

## 4. Browserless OSS

GPL (비상업 무료), Chromium을 WebSocket으로 노출. Playwright가 원격으로 연결.

```yaml
services:
  browserless:
    image: ghcr.io/browserless/chromium:latest
    restart: unless-stopped
    ports:
      - "3000:3000"
    environment:
      TOKEN: "browserless-secret-token"
      CONCURRENT: "10"
      QUEUE_LENGTH: "20"
      TIMEOUT: "30000"
    deploy:
      resources:
        limits:
          memory: 4G
          cpus: "2"
```

### TypeScript (Windmill) - WebSocket 연결

```typescript
// Worker Tag: 없음 (원격 브라우저 사용)
import { chromium } from "playwright-core";

export async function main(url: string) {
  const browser = await chromium.connect({
    wsEndpoint: "ws://browserless:3000/chromium/playwright?token=browserless-secret-token",
  });
  const page = await browser.newPage();
  await page.goto(url, { waitUntil: "networkidle" });
  const content = await page.innerText("body");
  await browser.close();
  return content;
}
```

### REST API만 사용 (라이브러리 불필요)

```typescript
export async function main(url: string) {
  const res = await fetch(
    `http://browserless:3000/content?token=browserless-secret-token&url=${encodeURIComponent(url)}`
  );
  return await res.text();  // 렌더링된 HTML 반환
}
```

**장점:** Windmill 워커에서 브라우저 분리, 내장 큐 관리, Puppeteer/Playwright/Selenium 동시 지원
**단점:** 오픈소스는 비상업 전용 (GPL), WS 연결 지연

---

## 5. curl_cffi (Python - 경량 안티봇 HTTP 클라이언트)

Chrome TLS 지문 모방으로 많은 안티봇 우회. 브라우저 없이 정적 페이지 스크래핑.

```python
# requirements: curl_cffi beautifulsoup4 lxml

from curl_cffi import requests
from bs4 import BeautifulSoup

def main(url: str) -> str:
    # Chrome 124 TLS 지문 모방 - 대부분의 TLS 지문 검사 우회
    response = requests.get(
        url,
        impersonate="chrome124",
        headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        timeout=30
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "lxml")
    # 불필요한 요소 제거
    for tag in soup.find_all(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)
```

병렬 스크래핑:
```python
# requirements: curl_cffi
from curl_cffi.requests import AsyncSession
import asyncio

def main(urls: list[str]) -> list[dict]:
    async def _run():
        async with AsyncSession() as session:
            tasks = [session.get(url, impersonate="chrome124") for url in urls]
            responses = await asyncio.gather(*tasks, return_exceptions=True)
        return [
            {"url": urls[i], "html": r.text if not isinstance(r, Exception) else None,
             "error": str(r) if isinstance(r, Exception) else None}
            for i, r in enumerate(responses)
        ]
    return asyncio.run(_run())
```

**장점:** 극히 낮은 리소스 사용 (<50MB), Cloudflare 우회, HTTP/2+3 지원, 완전 로컬
**단점:** JavaScript 렌더링 불가 (SPA 실패), 복잡한 세션/로그인 불가

---

## 6. Jina Reader (r.jina.ai) - 간편하지만 제한 있음

**주의:** 자체 호스팅 불가 (클라우드 서비스). API 키 없으면 20 RPM 제한.

```typescript
export async function main(url: string, jinaApiKey?: string) {
  const headers: Record<string, string> = {
    "Accept": "text/plain",
    "X-Return-Format": "markdown",
  };
  if (jinaApiKey) headers["Authorization"] = `Bearer ${jinaApiKey}`;
  
  const res = await fetch(`https://r.jina.ai/${url}`, { headers });
  if (!res.ok) throw new Error(`Jina Reader 오류: ${res.status}`);
  return await res.text();
}
```

| 티어 | 속도 제한 |
|---|---|
| API 키 없음 | **20 RPM** |
| 무료 API 키 | **100 RPM** |
| 유료 | 500+ RPM |

**대량 자동화에는 부적합.** 테스트나 가끔 사용에만 적합.

---

## 7. 권장 Windmill 아키텍처

```yaml
# Windmill docker-compose.yml에 추가

services:
  # 계층 1: 정적 HTML (사이드카 불필요)
  # → curl_cffi를 Python 스크립트에서 직접 import

  # 계층 2: LLM-ready 마크다운 추출
  crawl4ai:
    image: unclecode/crawl4ai:latest
    restart: unless-stopped
    ports:
      - "11235:11235"
    volumes:
      - /dev/shm:/dev/shm
    shm_size: "1g"
    environment:
      - MAX_CONCURRENT_TASKS=5
    deploy:
      resources:
        limits:
          memory: 4G

  # 계층 3: 원격 브라우저 풀 (워커 분리)
  browserless:
    image: ghcr.io/browserless/chromium:latest
    restart: unless-stopped
    ports:
      - "3000:3000"
    environment:
      TOKEN: "browserless-secret"
      CONCURRENT: "5"
    deploy:
      resources:
        limits:
          memory: 4G
          cpus: "2"

  # 계층 4: Windmill 네이티브 Playwright
  # → windmill_worker_reports 활성화 (기존 docker-compose.yml 수정)
```

---

## 접근 방식 결정 흐름

```
정적 HTML 페이지인가?
  YES → curl_cffi (Python) - 가장 빠름, 오버헤드 없음
  NO  ↓
JavaScript 실행 필요한가?
  YES → LLM 파이프라인용인가?
    YES → Crawl4AI REST API (최고 마크다운 품질)
    NO  → Playwright (Windmill chromium 태그) 또는 Browserless WS
  NO  ↓
간단한 URL → 마크다운 변환인가?
  YES → 20 req/분 미만 → Jina Reader
         20 req/분 초과 → Crawl4AI

Google 검색 직접 스크래핑?
  → 절대 하지 말 것 (ToS 위반)
  → 대신: SearXNG 사용 (엔진 중 Google 포함)
```

---

## 비용 제로 완전 무료 스택 요약

| 필요 | 솔루션 | 비용 |
|---|---|---|
| LLM-ready 마크다운 | Crawl4AI REST API | 무료 (인프라만) |
| 정적 페이지 크롤링 | curl_cffi (Python) | 무료 (라이브러리) |
| JS 렌더링 복잡한 페이지 | Playwright (chromium 태그) | 무료 (인프라만) |
| 원격 브라우저 풀 | Browserless OSS | 무료 (비상업) |
| 전체 사이트 크롤링 | Firecrawl OSS 또는 Crawl4AI | 무료 (인프라만) |
| 고속 정적 크롤링 | spider-rs (Rust) | 무료 |
