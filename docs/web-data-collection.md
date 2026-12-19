# 웹 데이터 수집 방법 완전 가이드

## 개요

이 프로젝트에서 사용자가 설정한 검색 주제/키워드로 웹 데이터를 수집하는 방법을 정리합니다.

---

## 1. Search API 비교

### 최우선 추천: Tavily

LLM 파이프라인 전용으로 설계된 검색 API.

**특징:**
- `/search` — 기본/고급 웹 검색 (관련성 점수 포함)
- `/extract` — URL에서 전체 페이지 내용 추출
- `/research` — 에이전틱 딥 리서치 (멀티스텝, 동적)
- LangChain, MCP 서버 네이티브 지원
- LLM에 바로 주입 가능한 정제된 텍스트 반환
- SOC 2 Type II, GDPR 준수

**요금:**
| 플랜 | 크레딧/월 | 가격 | 비용/크레딧 |
|---|---|---|---|
| Researcher (무료) | 1,000 | $0 | — |
| Project | 4,000 | $30/월 | $0.0075 |
| Bootstrap | 15,000 | $100/월 | $0.0067 |
| Startup | 38,000 | $220/월 | $0.0058 |
| Pay-as-you-go | — | $0.008/크레딧 | — |

크레딧 비용: 기본 검색 = 1, 고급 검색 = 2, Extract(5개 URL) = 1-2

**TypeScript 예제:**
```typescript
import { tavily } from "@tavily/core";

const client = tavily({ apiKey: process.env.TAVILY_API_KEY! });

// 기본 검색
const searchResult = await client.search("AI 자동화 트렌드 2026", {
  searchDepth: "advanced",      // "basic" (1크레딧) or "advanced" (2크레딧)
  maxResults: 10,
  includeRawContent: false,
  topic: "general",
});
// searchResult.results[i].title, .url, .content, .score

// URL에서 전체 내용 추출
const extractResult = await client.extract([
  "https://example.com/article",
]);
// extractResult.results[i].url, .rawContent
```

**Python 예제:**
```python
from tavily import TavilyClient

client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])

result = client.search(
    "AI 규제 유럽 2026",
    search_depth="advanced",
    max_results=10,
    include_raw_content=False,
)
for r in result["results"]:
    print(r["title"], r["url"], r["score"])
```

---

### Serper.dev

빠른 Google SERP API, 대량 처리에 비용 경쟁력.

**특징:**
- 엔드포인트: Search, News, Images, Maps, Places, Videos, Scholar
- 평균 응답 시간: ~2.87s
- 2,500 무료 쿼리 (체험)

**요금:** ~$0.001/쿼리 (대량), 체험 후 무료 티어 없음

```typescript
import axios from "axios";

async function serperSearch(query: string, type: "search" | "news" = "search") {
  const response = await axios.post(
    `https://google.serper.dev/${type}`,
    { q: query, num: 10, gl: "us", hl: "en" },
    {
      headers: {
        "X-API-KEY": process.env.SERPER_API_KEY!,
        "Content-Type": "application/json",
      },
    }
  );
  return response.data;
}
```

---

### Brave Search API

독립 검색 인덱스(300억+ 페이지), 프라이버시 우선.

**요금:**
| 플랜 | 1K 요청당 가격 | RPM |
|---|---|---|
| Free AI | $0 (2,000/월) | 1 req/sec |
| Base AI | $5/1K | 20 req/sec |
| Pro AI | $9/1K | 50 req/sec |

```typescript
async function braveSearch(query: string) {
  const response = await axios.get("https://api.search.brave.com/res/v1/web/search", {
    headers: {
      "X-Subscription-Token": process.env.BRAVE_API_KEY!,
    },
    params: {
      q: query,
      count: 10,
      freshness: "pw",    // "pd"=일, "pm"=월, "py"=년
    },
  });
  return response.data.web.results;
}
```

---

### SerpAPI

가장 오래된 SERP API (2016~), 20+ 엔진 지원.

**요금:** 무료 250건/월, $25/월부터 (1,000건)
**장점:** Google, Bing, Yahoo, DuckDuckGo, Amazon, YouTube 등 지원

```typescript
import { getJson } from "serpapi";

const result = await getJson({
  engine: "google",
  q: "AI 트렌드 2026",
  api_key: process.env.SERPAPI_KEY!,
  num: 10,
});
```

---

### API 비교 요약

| API | 무료 티어 | 1K 요청 비용 | LLM 최적화 | 추천 용도 |
|---|---|---|---|---|
| **Tavily** | 1,000/월 | $7.50~$8.00 | 최고 | AI 파이프라인 |
| **Serper** | 2,500 (체험) | $0.30~$1.00 | 보통 | 대량 SERP |
| **Brave** | 2,000/월 | $5~$9 | 좋음 | 프라이버시 |
| **SerpAPI** | 250/월 | $25~$50 | 보통 | 멀티 엔진 |
| **GDELT** | 무료 무제한 | $0 | 낮음 | 뉴스 무료 |
| **RSS** | 무료 | $0 | 낮음 | 특정 소스 |

---

## 2. 뉴스 API

### NewsAPI.org

**주의:** 무료 티어는 개발 전용 (비상업적), 기사 24시간 지연

```typescript
async function newsApiSearch(keywords: string, fromDate: string) {
  const response = await axios.get("https://newsapi.org/v2/everything", {
    params: {
      q: keywords,
      from: fromDate,          // "2026-05-01"
      sortBy: "relevancy",
      language: "ko",          // 또는 "en"
      pageSize: 100,
    },
    headers: { "X-Api-Key": process.env.NEWSAPI_KEY! },
  });
  return response.data.articles;
}
```

**요금:** 무료(개발용/100req/일), $149/월(Developer), $449/월(Business)

---

### GDELT Project (무료, API 키 불필요)

100+ 언어, 수만 개 뉴스 소스. 15분마다 업데이트. **완전 무료**.

```typescript
async function gdeltSearch(query: string, timespan = "1d") {
  const response = await axios.get("https://api.gdeltproject.org/api/v2/doc/doc", {
    params: {
      query,
      mode: "ArtList",
      maxrecords: 250,
      timespan,          // "1d", "1w", "1m", "3m"
      format: "json",
      sort: "DateDesc",
    },
  });
  return response.data.articles ?? [];
}
```

---

### RSS 피드 집계

무료, API 키 불필요. `npm install rss-parser`

```typescript
import Parser from "rss-parser";

const parser = new Parser();

async function aggregateFeeds(feedUrls: string[]) {
  const results = await Promise.allSettled(
    feedUrls.map(url => parser.parseURL(url))
  );
  
  return results
    .filter((r): r is PromiseFulfilledResult<any> => r.status === "fulfilled")
    .flatMap(r => r.value.items)
    .sort((a: any, b: any) => 
      new Date(b.pubDate).getTime() - new Date(a.pubDate).getTime()
    );
}

const EXAMPLE_FEEDS = [
  "https://feeds.bbci.co.uk/news/rss.xml",
  "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
  "https://techcrunch.com/feed/",
];
```

---

## 3. 웹 스크래핑 (폴백)

### Playwright (동적 콘텐츠 권장)

Windmill에서는 `chromium` 워커 그룹으로 Playwright 사용 가능.

```typescript
import { chromium } from "playwright";

async function scrapeWithPlaywright(url: string): Promise<string> {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  
  // 불필요한 리소스 차단 (속도 향상)
  await page.route("**/*.{png,jpg,gif,css,font}", route => route.abort());
  
  await page.goto(url, { waitUntil: "networkidle", timeout: 30000 });
  
  const content = await page.evaluate(() => {
    const selectors = ["article", "main", "[role='main']", ".content"];
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el) return (el as HTMLElement).innerText;
    }
    return document.body.innerText;
  });
  
  await browser.close();
  return content;
}
```

### Axios + Cheerio (정적 콘텐츠)

`npm install axios cheerio @mozilla/readability jsdom`

```typescript
import axios from "axios";
import { Readability } from "@mozilla/readability";
import { JSDOM } from "jsdom";

async function scrapeWithReadability(url: string) {
  const response = await axios.get(url, {
    headers: { "User-Agent": "Mozilla/5.0 (compatible; ResearchBot/1.0)" },
    timeout: 15000,
  });
  
  const dom = new JSDOM(response.data, { url });
  const reader = new Readability(dom.window.document);
  const article = reader.parse();
  
  return {
    title: article?.title ?? "",
    content: article?.textContent?.replace(/\s+/g, " ").trim() ?? "",
  };
}
```

### 레이트 리미팅 (윤리적 스크래핑)

```typescript
import pLimit from "p-limit";

const limit = pLimit(3);  // 동시 최대 3개 요청

async function rateLimitedScrape(urls: string[], delayMs = 1000) {
  const results = [];
  for (const url of urls) {
    const result = await limit(async () => {
      const content = await scrapeWithReadability(url);
      await new Promise(r => setTimeout(r, delayMs));  // 예의 있는 딜레이
      return { url, ...content };
    });
    results.push(result);
  }
  return results;
}
```

**윤리적 스크래핑 체크리스트:**
- robots.txt 확인 및 준수
- 요청 간 최소 1-2초 딜레이
- 결과 캐싱 (반복 요청 방지)
- 로그인 필요 / 페이월 콘텐츠 스크래핑 금지

---

## 4. 콘텐츠 처리

### LLM용 텍스트 정제

```typescript
function structureForLLM(articles: any[], maxCharsPerArticle = 3000): string {
  return articles
    .slice(0, 20)  // 최대 20개 소스
    .map((a, i) => `[SOURCE ${i + 1}]
Title: ${a.title}
URL: ${a.url}
Content:
${a.content.slice(0, maxCharsPerArticle)}
${"=".repeat(60)}`)
    .join("\n\n");
}
```

### 중복 제거

```typescript
function deduplicateByUrl(articles: any[]) {
  const seen = new Set<string>();
  return articles.filter(a => {
    const normalized = a.url.replace(/[?#].*$/, "").replace(/\/$/, "");
    if (seen.has(normalized)) return false;
    seen.add(normalized);
    return true;
  });
}
```

### 관련성 필터링

```typescript
function filterRelevant(articles: any[], keywords: string[], minWords = 100) {
  return articles.filter(a => {
    if (a.content.split(/\s+/).length < minWords) return false;
    const lowerText = a.content.toLowerCase();
    return keywords.some(kw => lowerText.includes(kw.toLowerCase()));
  });
}
```

---

## 5. Windmill 병렬 검색 패턴

### 플로우 구조

```
Step 1: [Script] 검색 쿼리 생성
  → ["쿼리1", "쿼리2", "쿼리3", ...]

Step 2: [For-Each Loop, parallel=true, parallelism=5]
  → 각 반복: search_single_query(keyword)
  → 반환: { keyword, results: [...] }

Step 3: [Script] 모든 결과 통합 및 중복 제거

Step 4: [Script] LLM 보고서 생성
```

### Step 1: 쿼리 생성기

```typescript
export async function main(
  topic: string,
  additionalKeywords: string[]
): Promise<string[]> {
  const queries = [
    topic,
    `${topic} 최신 트렌드`,
    `${topic} 2026`,
    ...additionalKeywords.map(kw => `${topic} ${kw}`),
  ];
  return [...new Set(queries)];
}
```

### Step 2: 단일 쿼리 검색 (병렬 실행)

```typescript
import { tavily } from "@tavily/core";

export async function main(
  keyword: string,      // flow_input.iter.value
  tavilyApiKey: string  // Windmill 리소스에서 주입
) {
  const client = tavily({ apiKey: tavilyApiKey });
  const response = await client.search(keyword, {
    searchDepth: "basic",
    maxResults: 10,
  });
  return {
    keyword,
    results: response.results.map(r => ({
      title: r.title, url: r.url, content: r.content, score: r.score,
    })),
  };
}
```

### Step 3: 결과 통합

```typescript
export async function main(searchBatches: any[]) {
  const all = searchBatches.flatMap(b => b.results ?? []);
  const seen = new Set<string>();
  const deduped = all.filter(r => {
    const key = r.url.replace(/[?#].*/, "").toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return deduped
    .sort((a: any, b: any) => (b.score ?? 0) - (a.score ?? 0))
    .slice(0, 50);
}
```

---

## 6. 비용 예측 (50 보고서/일 기준)

검색 5회/보고서 = 250 검색/일 = 7,500/월

| API | 월 비용 |
|---|---|
| Tavily Bootstrap ($100/월 = 15,000크레딧) | $100 |
| Serper (~$0.50/1K) | ~$4 |
| GDELT + RSS | $0 |

**권장: Tavily Bootstrap ($100/월) + GDELT/RSS 보완 = $100/월**

---

## 7. 권장 아키텍처

```
[사용자 주제 + 키워드 입력]
      ↓
[Step 1: 쿼리 빌더]
  → N개 검색 쿼리 변형 생성

[Step 2: For-Each, max_parallel=5]
  → tavily_search(쿼리) 병렬 실행

[Step 3: 소스 보강 - Branch All]
  Branch A: gdelt_search(주제) [무료]
  Branch B: rss_aggregate(관련 피드) [무료]

[Step 4: 병합 + 중복 제거]
  → 관련성 점수순 Top 20-30개

[Step 5: LLM 보고서 생성]
  → Claude/Gemini로 인용 포함 구조화 보고서

[Step 6: 전달]
  → Gmail / Google Sheets
```

---

## 공식 리소스

- Tavily 문서: https://docs.tavily.com
- Serper.dev: https://serper.dev/api-key
- Brave Search API: https://api.search.brave.com/app/documentation/web-search/get-started
- SerpAPI: https://serpapi.com/manage-api-key
- NewsAPI: https://newsapi.org/docs
- GDELT API: https://www.gdeltproject.org/data.html
- RSS Parser: https://github.com/rbren/rss-parser
