# Windmill 웹 크롤링 & 브라우저 자동화 완전 가이드

## 아키텍처 개요

Windmill의 웹 스크래핑은 3개 계층으로 구성:

1. **경량 HTTP 스크래핑** — TypeScript Bun의 네이티브 `fetch()`, 추가 인프라 불필요
2. **풀 브라우저 자동화** — `reports` 워커 그룹에서 Playwright/Puppeteer + Chromium
3. **검색 집약** — SearXNG 사이드카로 비용 없는 무제한 검색

---

## 1. Docker Compose 전체 설정

```yaml
version: "3.7"

services:
  db:
    image: postgres:16
    restart: unless-stopped
    environment:
      POSTGRES_DB: windmill
      POSTGRES_USER: windmill
      POSTGRES_PASSWORD: windmill
    volumes:
      - db_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U windmill"]
      interval: 10s
      timeout: 5s
      retries: 5

  windmill_server:
    image: ghcr.io/windmill-labs/windmill:main
    pull_policy: always
    restart: unless-stopped
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=postgresql://windmill:windmill@db/windmill
      - MODE=server
      - BASE_URL=http://localhost:8000
    depends_on:
      db:
        condition: service_healthy
    volumes:
      - worker_logs:/tmp/windmill/logs

  # 일반 스크립트용 기본 워커
  windmill_worker:
    image: ghcr.io/windmill-labs/windmill:main
    pull_policy: always
    restart: unless-stopped
    environment:
      - DATABASE_URL=postgresql://windmill:windmill@db/windmill
      - MODE=worker
      - WORKER_GROUP=default
      - NUM_WORKERS=3
      - TIMEOUT=99999    # 스크래핑 작업은 시간이 오래 걸림
    depends_on:
      - windmill_server
    volumes:
      - worker_logs:/tmp/windmill/logs

  # Playwright/Chromium 전용 워커 (브라우저 자동화)
  windmill_worker_reports:
    image: ghcr.io/windmill-labs/windmill:main
    pull_policy: always
    restart: unless-stopped
    environment:
      - DATABASE_URL=postgresql://windmill:windmill@db/windmill
      - MODE=worker
      - WORKER_GROUP=reports
      - NUM_WORKERS=1
      - TIMEOUT=99999
    depends_on:
      - windmill_server
    volumes:
      - worker_logs:/tmp/windmill/logs
    deploy:
      replicas: 2      # 복수 인스턴스로 병렬 처리
      resources:
        limits:
          cpus: "2"
          memory: 4096M  # Chromium은 메모리 많이 사용

  # SearXNG - 자체 호스팅 메타 검색 엔진
  searxng:
    image: searxng/searxng:latest
    restart: unless-stopped
    ports:
      - "8080:8080"
    environment:
      - SEARXNG_BASE_URL=http://searxng:8080
    volumes:
      - ./searxng:/etc/searxng
    cap_drop: [ALL]
    cap_add: [CHOWN, SETGID, SETUID]

  redis:
    image: redis:7-alpine
    restart: unless-stopped
    volumes:
      - redis_data:/data

  lsp:
    image: ghcr.io/windmill-labs/windmill-lsp:latest
    restart: unless-stopped
    ports:
      - "3001:3001"

volumes:
  db_data:
  worker_logs:
  redis_data:
```

### SearXNG 설정 (./searxng/settings.yml)

```yaml
use_default_settings: true

server:
  port: 8080
  bind_address: "0.0.0.0"
  secret_key: "여기에-32자-랜덤-문자열-입력"
  limiter: false    # 사설 인스턴스에서 속도 제한 비활성화

search:
  safe_search: 0
  default_lang: "en"
  formats:
    - html
    - json          # API 접근에 필수

engines:
  - name: duckduckgo
    engine: duckduckgo
    shortcut: ddg
    timeout: 3.0
  - name: bing
    engine: bing
    shortcut: bi
    timeout: 3.0
  - name: brave
    engine: brave
    shortcut: br
    timeout: 3.0
  - name: google
    engine: google
    shortcut: g
    timeout: 3.0
  - name: startpage
    engine: startpage
    shortcut: sp
    timeout: 4.0
  - name: wikipedia
    engine: wikipedia
    shortcut: wp
    timeout: 2.0
  - name: arxiv
    engine: arxiv
    shortcut: ax
    timeout: 4.0
  - name: hackernews
    engine: hn
    shortcut: hn
    timeout: 3.0
```

### Playwright 워커 커스텀 Dockerfile

Community Edition에서 Playwright를 사용하려면 커스텀 이미지 빌드:

```dockerfile
FROM ghcr.io/windmill-labs/windmill:main

RUN apt-get update && apt-get install -y \
    chromium chromium-driver fonts-liberation \
    libasound2 libatk-bridge2.0-0 libatk1.0-0 \
    libcups2 libdbus-1-3 libdrm2 libgbm1 \
    libgtk-3-0 libnspr4 libnss3 libxcomposite1 \
    libxdamage1 libxrandr2 xdg-utils \
    --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

CMD ["windmill"]
```

---

## 2. Playwright 스크립트 (TypeScript Bun)

**중요:** 모든 Playwright 스크립트는 Worker Group Tag를 `chromium`으로 설정해야 `reports` 워커 그룹에서 실행됨.

### 기본 페이지 스크래퍼

```typescript
// Worker Group Tag: chromium
import { chromium } from "playwright";

export async function main(url: string) {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: [
      "--no-sandbox",
      "--single-process",   // 컨테이너 환경에서 필수
      "--no-zygote",
      "--disable-setuid-sandbox",
      "--disable-dev-shm-usage",
      "--disable-gpu",
    ],
  });

  try {
    const context = await browser.newContext({
      userAgent: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    });

    // 이미지/폰트 차단으로 속도 향상
    await context.route("**/*.{png,jpg,jpeg,gif,webp,svg,ico,woff,woff2}", route => route.abort());

    const page = await context.newPage();
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForTimeout(1000);

    const title = await page.title();
    const text = await page.evaluate(() => document.body.innerText);
    const links = await page.evaluate(() =>
      Array.from(document.querySelectorAll("a[href]"))
        .map(a => (a as HTMLAnchorElement).href)
        .filter(href => href.startsWith("http"))
    );

    return { title, text: text.substring(0, 50000), links };
  } finally {
    await browser.close();
  }
}
```

### JavaScript 렌더링 SPA 스크래퍼

```typescript
// Worker Group Tag: chromium
import { chromium } from "playwright";

export async function main(url: string, waitForSelector?: string, waitMs: number = 2000) {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox", "--single-process", "--no-zygote",
           "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
  });

  try {
    const page = await browser.newPage();
    await page.goto(url, { waitUntil: "networkidle", timeout: 45000 });

    if (waitForSelector) {
      await page.waitForSelector(waitForSelector, { timeout: 15000 });
    } else {
      await page.waitForTimeout(waitMs);
    }

    const html = await page.content();
    const title = await page.title();
    return { html, title };
  } finally {
    await browser.close();
  }
}
```

---

## 3. 경량 HTTP 스크래핑 (브라우저 불필요)

정적 페이지에는 Bun의 네이티브 `fetch()` 사용. 기본 워커에서 실행 — Chromium 불필요, 훨씬 빠름.

### 범용 기사 추출기 (Readability + JSDOM)

```typescript
// Worker Group Tag: 없음 (기본 워커)
import { Readability } from "@mozilla/readability";
import { JSDOM } from "jsdom";

export async function main(url: string) {
  const response = await fetch(url, {
    headers: {
      "User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
      Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      "Accept-Language": "en-US,en;q=0.5",
    },
    redirect: "follow",
  });

  if (!response.ok) throw new Error(`HTTP ${response.status}`);

  const html = await response.text();
  const dom = new JSDOM(html, { url });
  const reader = new Readability(dom.window.document);
  const article = reader.parse();

  if (!article) throw new Error(`콘텐츠 파싱 실패: ${url}`);

  return {
    title: article.title,
    textContent: article.textContent.trim(),
    excerpt: article.excerpt ?? "",
    byline: article.byline ?? "",
    siteName: article.siteName ?? "",
    length: article.length,
  };
}
```

### 병렬 URL 가져오기 (Bun Promise.all)

```typescript
type FetchResult = { url: string; status: number; title: string | null; text: string; error: string | null };

async function fetchPage(url: string): Promise<FetchResult> {
  try {
    const res = await fetch(url, {
      headers: { "User-Agent": "Mozilla/5.0 (compatible; WindmillBot/1.0)" },
      signal: AbortSignal.timeout(15000),
    });
    const html = await res.text();
    const title = html.match(/<title[^>]*>([^<]+)<\/title>/i)?.[1]?.trim() ?? null;
    const text = html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    return { url, status: res.status, title, text: text.substring(0, 5000), error: null };
  } catch (err) {
    return { url, status: 0, title: null, text: "", error: String(err) };
  }
}

export async function main(urls: string[], concurrency: number = 5) {
  const results: FetchResult[] = [];
  for (let i = 0; i < urls.length; i += concurrency) {
    const batch = urls.slice(i, i + concurrency);
    const batchResults = await Promise.all(batch.map(fetchPage));
    results.push(...batchResults);
    if (i + concurrency < urls.length) {
      await new Promise(r => setTimeout(r, 500));  // 예의 있는 딜레이
    }
  }
  return results;
}
```

---

## 4. Windmill For-Each 병렬 크롤링 패턴

Windmill Flow에서 대규모 병렬 크롤링 설정:

```
Step 1: URL 목록 생성 (TypeScript Bun)
   → 반환: string[] (크롤할 URL 배열)

Step 2: FOR-EACH 루프
   ├── Run in Parallel: TRUE
   ├── Parallelism: 10  (동시 최대 10개)
   └── Step 2a: 단일 URL 스크래핑
         Input: iter.value (현재 URL)
         Tag: (HTTP면 없음, 브라우저면 "chromium")

Step 3: 결과 집약 (TypeScript Bun)
   Input: results.2 (모든 루프 결과)
```

### Step 1: URL 생성기

```typescript
export async function main(baseUrl: string, maxPages: number = 50): Promise<string[]> {
  const urls: string[] = [];
  for (let page = 1; page <= maxPages; page++) {
    urls.push(`${baseUrl}?page=${page}`);
  }
  return urls;
}
```

### Step 2a: 단일 URL 스크래퍼 (루프 본체)

```typescript
import { Readability } from "@mozilla/readability";
import { JSDOM } from "jsdom";

export async function main(url: string) {
  const res = await fetch(url, {
    headers: { "User-Agent": "Mozilla/5.0 (compatible; WindmillBot/1.0)" },
    signal: AbortSignal.timeout(20000),
  });
  if (!res.ok) throw new Error(`${res.status} for ${url}`);

  const html = await res.text();
  const dom = new JSDOM(html, { url });
  const article = new Readability(dom.window.document).parse();

  return {
    url,
    title: article?.title ?? "",
    text: (article?.textContent ?? "").substring(0, 10000),
    fetchedAt: new Date().toISOString(),
  };
}
```

---

## 5. SearXNG + 콘텐츠 추출 통합 패턴

```typescript
// 검색 → URL 추출 → 콘텐츠 가져오기를 하나의 스크립트에서 처리
import { Readability } from "@mozilla/readability";
import { JSDOM } from "jsdom";

async function searchSearXNG(query: string): Promise<string[]> {
  const res = await fetch(
    `http://searxng:8080/search?q=${encodeURIComponent(query)}&format=json&engines=duckduckgo,bing&safesearch=0`,
    { signal: AbortSignal.timeout(10000) }
  );
  const data = await res.json() as { results: { url: string }[] };
  return data.results.slice(0, 10).map(r => r.url);
}

async function extractContent(url: string): Promise<string> {
  try {
    const res = await fetch(url, {
      headers: { "User-Agent": "Mozilla/5.0 (compatible; WindmillBot/1.0)" },
      signal: AbortSignal.timeout(15000),
    });
    const html = await res.text();
    const dom = new JSDOM(html, { url });
    const article = new Readability(dom.window.document).parse();
    return article?.textContent?.trim().substring(0, 5000) ?? "";
  } catch {
    return "";
  }
}

export async function main(query: string) {
  const urls = await searchSearXNG(query);
  const contents = await Promise.all(
    urls.map(async url => ({ url, content: await extractContent(url) }))
  );
  return contents.filter(c => c.content.length > 100);
}
```

---

## 6. DuckDuckGo HTML 직접 스크래핑 (SearXNG 없이도 가능)

```typescript
import * as cheerio from "cheerio";

export async function main(query: string, maxResults: number = 20) {
  const response = await fetch("https://html.duckduckgo.com/html/", {
    method: "POST",
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
      "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:120.0) Gecko/20100101 Firefox/120.0",
      Accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
      "Accept-Language": "en-US,en;q=0.5",
      Origin: "https://html.duckduckgo.com",
      Referer: "https://html.duckduckgo.com/",
    },
    body: new URLSearchParams({ q: query, b: "" }),
  });

  const html = await response.text();
  const $ = cheerio.load(html);
  const results: { title: string; url: string; snippet: string }[] = [];

  $("#links .result").each((_i, el) => {
    if (results.length >= maxResults) return false;
    const titleEl = $(el).find(".result__title a");
    const snippetEl = $(el).find(".result__snippet");
    const title = titleEl.text().trim();
    const snippet = snippetEl.text().trim();
    const rawHref = titleEl.attr("href") ?? "";
    let url = rawHref;
    try {
      const parsed = new URL(rawHref, "https://html.duckduckgo.com");
      url = parsed.searchParams.get("uddg") ?? rawHref;
    } catch { /* 무시 */ }
    if (title && url) results.push({ title, url, snippet });
  });

  return results;
}
```

---

## 7. duckduckgo-search Python 라이브러리

SearXNG 없이도 DuckDuckGo 내부 API 활용 가능:

```python
# requirements: duckduckgo-search

from duckduckgo_search import DDGS

def main(
    query: str,
    max_results: int = 20,
    region: str = "wt-wt",
    time_limit: str = None,   # "d" | "w" | "m" | "y"
    search_type: str = "text", # "text" | "news" | "images"
) -> list[dict]:
    with DDGS() as ddgs:
        if search_type == "news":
            results = list(ddgs.news(
                keywords=query, region=region, safesearch="off",
                timelimit=time_limit, max_results=max_results,
            ))
        else:
            results = list(ddgs.text(
                keywords=query, region=region, safesearch="off",
                timelimit=time_limit, max_results=max_results,
            ))

    return [
        {
            "title": r.get("title", ""),
            "url": r.get("href", r.get("url", "")),
            "snippet": r.get("body", r.get("excerpt", "")),
            "published": r.get("date", ""),
        }
        for r in results
    ]
```

---

## 8. RSS 피드 집약 (완전 무료, 무제한)

```typescript
export async function main(feedUrls: string[]) {
  const results = await Promise.all(
    feedUrls.map(async (feedUrl) => {
      try {
        const res = await fetch(feedUrl, {
          headers: { "User-Agent": "WindmillBot/1.0 (RSS Reader)" },
          signal: AbortSignal.timeout(10000),
        });
        const xml = await res.text();
        const items: any[] = [];
        const itemRegex = /<item[^>]*>([\s\S]*?)<\/item>/gi;
        let match;
        while ((match = itemRegex.exec(xml)) !== null) {
          const item = match[1];
          const title = item.match(/<title[^>]*><!\[CDATA\[(.*?)\]\]>|<title[^>]*>(.*?)<\/title>/)?.[1] ?? "";
          const link = item.match(/<link[^>]*>(.*?)<\/link>/)?.[1] ?? "";
          const pubDate = item.match(/<pubDate>(.*?)<\/pubDate>/)?.[1] ?? "";
          if (title) items.push({ title, link, pubDate, source: feedUrl });
        }
        return items;
      } catch { return []; }
    })
  );

  return results.flat()
    .sort((a, b) => new Date(b.pubDate).getTime() - new Date(a.pubDate).getTime());
}
```

---

## 9. 접근 방식 선택 기준

```
정적 페이지 (기사, 블로그, 문서)
→ fetch() + Readability.js (기본 워커)
   - 가장 빠름: 브라우저 오버헤드 없음
   - 웹 페이지의 약 70%에서 작동

JavaScript 렌더링 콘텐츠 (React/Vue SPA, 동적 로딩)
→ Playwright (reports 워커 그룹, chromium 태그)
   - JS 실행 필요
   - fetch()보다 5-10배 느림
   - 컨테이너에서 --single-process + --no-zygote 필수

검색 (크롤할 URL 찾기)
→ SearXNG 사이드카 (http://searxng:8080/search?format=json)
   - 비용 없음, 제한 없음
   - DuckDuckGo + Bing + Brave + Google 집약

다수 URL 병렬 크롤링
→ Windmill For-Each 루프 (Run in Parallel: true)
   - Parallelism: 5~20 (대상 사이트에 따라 조절)
   - Skip Failure: true (내결함성)

뉴스/블로그 콘텐츠
→ RSS/Atom 피드 집약
   - 완전 무료, ToS 문제 없음
   - 대부분의 뉴스 사이트, 블로그가 RSS 제공

구글 검색 직접 스크래핑
→ 절대 하지 말 것 (ToS 위반, 봇 감지, IP 차단)
→ 대신: SearXNG로 Google 우회 (엔진 중 하나로 포함)
```

---

## 10. 워커 그룹 전략

```
default (NUM_WORKERS=3):
  → HTTP fetch 스크립트, Python, 데이터 처리
  → 빠른 시작, 경량

reports (NUM_WORKERS=1, 4GB RAM):
  → "chromium" 태그의 Playwright/Puppeteer 작업
  → CPU/RAM 집약적, 제한된 병렬성

native (NATIVE_MODE=true):
  → 고빈도 경량 트리거
  → SQL, 간단한 웹훅, 소규모 변환
```

---

## 비용 없는 완전 무료 스택 요약

| 필요 | 솔루션 | 비용 |
|---|---|---|
| 검색 쿼리 | 자체 호스팅 SearXNG (`http://searxng:8080`) | 무료 |
| 정적 페이지 콘텐츠 | `fetch()` + Readability (Bun 스크립트) | 무료 |
| JS 렌더링 페이지 | Playwright (reports 워커 그룹) | 무료 (인프라만) |
| 병렬 크롤링 | Windmill For-Each 루프 | 무료 |
| 뉴스/블로그 | RSS 집약 | 무료, 무제한 |
| DuckDuckGo 검색 | `duckduckgo-search` PyPI 또는 HTML 스크래핑 | 무료 |
