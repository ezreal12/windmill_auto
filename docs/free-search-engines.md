# 무료/자체 호스팅 웹 검색 엔진 가이드

## 핵심 결론

| 옵션 | 유형 | 무료/무제한 | API 품질 | Windmill 적합성 | 비고 |
|---|---|---|---|---|---|
| **SearXNG (자체 호스팅)** | 메타 검색 | 완전 무제한 | 우수 (JSON API) | **최고 추천** | Windmill과 함께 배포 |
| **YaCy (자체 호스팅)** | P2P 크롤 | 완전 무제한 | 좋음 | 좋음 | 특정 도메인 크롤링에 적합 |
| **HN Algolia API** | HN 검색 | 무제한 무료 | 우수 | 우수 | 기술/스타트업 콘텐츠만 |
| **Wikipedia API** | 지식 검색 | 무제한 무료 | 좋음 | 우수 | 백과사전 콘텐츠만 |
| **GitHub Search API** | 코드/저장소 | 30 req/분 (인증) | 좋음 | 좋음 | 무료 계정으로 충분 |
| **Reddit .json** | 소셜 | ~60 req/분 | 불안정 | 보통 | User-Agent 필수 |
| **Brave Search API** | 웹 검색 | 2,000/월 무료 | 매우 좋음 | 보통 | 독립 인덱스, 제한 있음 |
| **Whoogle** | Google 프록시 | 무제한 | JSON API 없음 | 부적합 | HTML만 반환 |

---

## 1. SearXNG (최우선 추천)

GPL-3 라이선스, 70~230+ 업스트림 엔진 동시 쿼리, 추적 없음, 자체 호스팅 시 무제한.

### API 사용법

**중요 전제조건:** JSON 형식은 기본값으로 비활성화 — `settings.yml`에서 반드시 활성화 필요:
```yaml
search:
  formats:
    - html
    - json    # 이게 없으면 API 사용 불가
```

**API 파라미터:**
| 파라미터 | 필수 | 설명 |
|---|---|---|
| `q` | 필수 | 검색 쿼리 |
| `format` | 필수 | `json`, `csv`, `rss` |
| `categories` | 선택 | `general`, `news`, `videos`, `science`, `social media` |
| `engines` | 선택 | `google,bing,duckduckgo` 또는 빈값(전체) |
| `language` | 선택 | `en`, `ko` 등 ISO 639-1 |
| `time_range` | 선택 | `day`, `month`, `year` |
| `pageno` | 선택 | 페이지 번호 (기본 1) |

**JSON 응답 구조:**
```json
{
  "query": "검색어",
  "number_of_results": 47,
  "results": [
    {
      "url": "https://example.com",
      "title": "제목",
      "content": "스니펫...",
      "engine": "google",
      "score": 0.95,
      "publishedDate": "2024-01-15T00:00:00"
    }
  ],
  "answers": [],
  "corrections": []
}
```

### 자체 호스팅 속도 제한

자체 호스팅 인스턴스에는 **속도 제한 없음**. `settings.yml`에서 `limiter: false` 설정.
실제 제약은 Google, Bing 등 업스트림이 서버 IP를 차단하는 것 — 여러 엔진을 동시에 사용하면 분산됨.

---

### Docker Compose 설정

#### settings.yml (./searxng/settings.yml 생성)
```yaml
use_default_settings: true

server:
  secret_key: "여기에-64자-랜덤-문자열-입력"
  limiter: false       # 사설 인스턴스에서 속도 제한 비활성화
  image_proxy: true

search:
  formats:
    - html
    - json             # API 접근에 필수
  safe_search: 0
  autocomplete: ""

redis:
  url: redis://redis:6379/0
```

#### SearXNG 단독 docker-compose.yml
```yaml
version: "3.8"

services:
  redis:
    image: docker.io/valkey/valkey:7-alpine
    command: valkey-server --save 30 1 --loglevel warning
    restart: unless-stopped
    networks: [searxng]
    volumes: [searxng-redis:/data]
    cap_drop: [ALL]
    cap_add: [SETGID, SETUID, DAC_OVERRIDE]

  searxng:
    image: docker.io/searxng/searxng:latest
    restart: unless-stopped
    networks: [searxng]
    ports: ["8080:8080"]
    volumes:
      - ./searxng:/etc/searxng:rw
    environment:
      - SEARXNG_BASE_URL=http://localhost:8080/
    cap_drop: [ALL]
    cap_add: [CHOWN, SETGID, SETUID]
    depends_on: [redis]

networks:
  searxng:

volumes:
  searxng-redis:
```

#### SearXNG + Windmill 통합 docker-compose.yml
```yaml
version: "3.8"

services:
  # ─── SearXNG ──────────────────────────────────────────
  redis:
    image: docker.io/valkey/valkey:7-alpine
    command: valkey-server --save 30 1 --loglevel warning
    restart: unless-stopped
    networks: [windmill-net]
    volumes: [searxng-redis:/data]
    cap_drop: [ALL]
    cap_add: [SETGID, SETUID, DAC_OVERRIDE]

  searxng:
    image: docker.io/searxng/searxng:latest
    restart: unless-stopped
    networks: [windmill-net]
    ports: ["8080:8080"]   # 디버깅용, 프로덕션에서는 제거 가능
    volumes:
      - ./searxng:/etc/searxng:rw
    environment:
      - SEARXNG_BASE_URL=http://searxng:8080/
    cap_drop: [ALL]
    cap_add: [CHOWN, SETGID, SETUID]
    depends_on: [redis]

  # ─── Windmill ─────────────────────────────────────────
  db:
    image: postgres:16
    restart: unless-stopped
    environment:
      POSTGRES_PASSWORD: windmill
      POSTGRES_DB: windmill
    networks: [windmill-net]
    volumes: [windmill-db:/var/lib/postgresql/data]

  windmill_server:
    image: ghcr.io/windmill-labs/windmill:main
    restart: unless-stopped
    networks: [windmill-net]
    ports: ["8000:8000"]
    environment:
      - DATABASE_URL=postgresql://postgres:windmill@db/windmill
      - MODE=server
    depends_on: [db]

  windmill_worker:
    image: ghcr.io/windmill-labs/windmill:main
    restart: unless-stopped
    networks: [windmill-net]
    environment:
      - DATABASE_URL=postgresql://postgres:windmill@db/windmill
      - MODE=worker
      - WORKER_GROUP=default
    depends_on: [windmill_server]

networks:
  windmill-net:

volumes:
  searxng-redis:
  windmill-db:
```

같은 네트워크에서 Windmill 워커가 `http://searxng:8080`으로 직접 접근.

---

### Windmill 변수 설정

Windmill UI → Variables → New Variable:
- Path: `u/admin/searxng_url`
- Value: `http://searxng:8080` (동일 Compose) 또는 `http://서버IP:8080`

---

### TypeScript - SearXNG 호출

```typescript
import * as wmill from "windmill-client";

interface SearXNGResult {
  url: string;
  title: string;
  content: string;
  engine: string;
  score?: number;
  publishedDate?: string;
}

export async function main(
  query: string,
  categories: string = "general",
  engines: string = "",         // "google,bing,duckduckgo" 또는 빈값(전체)
  pageno: number = 1,
  time_range: string = "",      // "day" | "month" | "year" | ""
  max_results: number = 10
) {
  const searxngUrl = await wmill.getVariable("u/admin/searxng_url");

  const params = new URLSearchParams({
    q: query,
    format: "json",
    categories,
    pageno: String(pageno),
  });
  if (engines) params.set("engines", engines);
  if (time_range) params.set("time_range", time_range);

  const response = await fetch(`${searxngUrl}/search?${params}`, {
    headers: { "Accept": "application/json" },
  });

  if (!response.ok) {
    throw new Error(`SearXNG 오류: ${response.status} ${response.statusText}`);
  }

  const data = await response.json();

  return {
    query: data.query,
    total_found: data.number_of_results,
    results: data.results.slice(0, max_results).map((r: SearXNGResult) => ({
      title: r.title,
      url: r.url,
      snippet: r.content,
      engine: r.engine,
      score: r.score ?? 0,
      date: r.publishedDate ?? null,
    })),
    answers: data.answers,
  };
}
```

### Python - SearXNG 호출

```python
import wmill
import httpx

def main(
    query: str,
    categories: str = "general",
    engines: str = "",
    pageno: int = 1,
    time_range: str = "",
    max_results: int = 10,
):
    searxng_url = wmill.get_variable("u/admin/searxng_url")

    params = {
        "q": query,
        "format": "json",
        "categories": categories,
        "pageno": pageno,
    }
    if engines:
        params["engines"] = engines
    if time_range:
        params["time_range"] = time_range

    with httpx.Client(timeout=15.0) as client:
        resp = client.get(
            f"{searxng_url}/search",
            params=params,
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()

    results = data.get("results", [])[:max_results]
    return {
        "query": data.get("query"),
        "total_found": data.get("number_of_results", 0),
        "results": [
            {
                "title": r.get("title"),
                "url": r.get("url"),
                "snippet": r.get("content"),
                "engine": r.get("engine"),
                "score": r.get("score", 0),
                "date": r.get("publishedDate"),
            }
            for r in results
        ],
    }
```

### Python - 멀티 페이지 비동기 검색

```python
import asyncio
import httpx
import wmill

async def fetch_page(client: httpx.AsyncClient, base_url: str, query: str, page: int) -> list:
    try:
        resp = await client.get(
            f"{base_url}/search",
            params={"q": query, "format": "json", "pageno": page},
            timeout=15
        )
        resp.raise_for_status()
        return resp.json().get("results", [])
    except Exception as e:
        print(f"페이지 {page} 실패: {e}")
        return []

def main(query: str, max_pages: int = 3, max_results: int = 30):
    searxng_url = wmill.get_variable("u/admin/searxng_url")

    async def _run():
        async with httpx.AsyncClient() as client:
            tasks = [fetch_page(client, searxng_url, query, p) for p in range(1, max_pages + 1)]
            pages = await asyncio.gather(*tasks)

        all_results = []
        seen_urls = set()
        for page in pages:
            for r in page:
                if r.get("url") not in seen_urls:
                    seen_urls.add(r["url"])
                    all_results.append(r)

        all_results.sort(key=lambda x: x.get("score", 0), reverse=True)
        return all_results[:max_results]

    results = asyncio.run(_run())
    return {
        "query": query,
        "results": [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")} for r in results]
    }
```

---

## 2. 무료 특수 목적 API (API 키 불필요)

### HackerNews Algolia API (무제한 무료)

```typescript
export async function main(
  query: string,
  type: "story" | "comment" | "show_hn" | "ask_hn" = "story",
  min_points: number = 5,
  sort: "relevance" | "date" = "relevance",
  max_results: number = 20
) {
  const endpoint = sort === "date"
    ? "https://hn.algolia.com/api/v1/search_by_date"
    : "https://hn.algolia.com/api/v1/search";

  const params = new URLSearchParams({
    query,
    tags: type,
    hitsPerPage: String(max_results),
    numericFilters: `points>${min_points}`,
  });

  const resp = await fetch(`${endpoint}?${params}`);
  const data = await resp.json();

  return data.hits.map((h: any) => ({
    title: h.title,
    url: h.url,
    hn_url: `https://news.ycombinator.com/item?id=${h.objectID}`,
    points: h.points,
    comments: h.num_comments,
    author: h.author,
    created_at: h.created_at,
  }));
}
```

### Wikipedia API (무제한 무료)

```typescript
export async function main(query: string, limit: number = 5, language: string = "ko") {
  const params = new URLSearchParams({
    action: "query",
    list: "search",
    srsearch: query,
    srlimit: String(limit),
    format: "json",
    utf8: "1",
  });

  const resp = await fetch(
    `https://${language}.wikipedia.org/w/api.php?${params}`,
    { headers: { "User-Agent": "Windmill-Automation/1.0" } }
  );
  const data = await resp.json();

  return data.query?.search?.map((r: any) => ({
    title: r.title,
    url: `https://${language}.wikipedia.org/wiki/${encodeURIComponent(r.title)}`,
    snippet: r.snippet.replace(/<[^>]+>/g, ""),
    wordcount: r.wordcount,
  })) ?? [];
}
```

### Reddit 검색 (.json)

```typescript
export async function main(query: string, subreddit: string = "", sort: string = "relevance") {
  const base = subreddit
    ? `https://www.reddit.com/r/${subreddit}/search.json`
    : "https://www.reddit.com/search.json";

  const params = new URLSearchParams({
    q: query, sort, limit: "20",
    ...(subreddit ? { restrict_sr: "1" } : {}),
  });

  const resp = await fetch(`${base}?${params}`, {
    headers: { "User-Agent": "Windmill-Automation/1.0", Accept: "application/json" },
  });

  if (resp.status === 429) throw new Error("Reddit 속도 제한");
  const data = await resp.json();

  return data.data?.children?.map((c: any) => ({
    title: c.data.title,
    url: `https://reddit.com${c.data.permalink}`,
    external_url: c.data.url,
    score: c.data.score,
    subreddit: c.data.subreddit,
  })) ?? [];
}
```

---

## 3. 운영 참고사항

1. **JSON 형식 활성화** — `settings.yml`에서 필수 (기본값은 비활성)
2. **`limiter: false`** — 사설 인스턴스에서 설정
3. **업스트림 차단** — Google이 서버 IP를 차단하면 Bing, DuckDuckGo, Brave 등 다른 엔진으로 분산
4. **Docker 네트워크** — 동일 Compose에서 `http://searxng:8080`으로 직접 접근 (포트 노출 불필요)
5. **DuckDuckGo Instant API** — 전체 검색 결과가 아닌 지식 패널만 반환 (자동화에 부적합)

---

## 공식 리소스

- SearXNG 문서: https://docs.searxng.org
- SearXNG GitHub: https://github.com/searxng/searxng
- SearXNG Search API: https://docs.searxng.org/dev/search_api.html
- SearXNG Docker: https://docs.searxng.org/admin/installation-docker.html
- HN Algolia API: https://hn.algolia.com/api
- Wikipedia API: https://www.mediawiki.org/wiki/API:Main_page
