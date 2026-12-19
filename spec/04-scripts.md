# 스펙 04 — 스크립트 구현 코드

모든 스크립트는 TypeScript (Bun 런타임). Windmill 내 경로: `f/research_pipeline/`.

---

## 1. input_validator.ts

```typescript
import * as crypto from "crypto";

export async function main(
  topic: string,
  keywords: string[] = [],
  recipient_email: string,
  sheets_id: string
) {
  // 이메일 형식 검증
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  if (!emailRegex.test(recipient_email)) {
    return { is_valid: false, error_message: `유효하지 않은 이메일: ${recipient_email}` };
  }

  // 주제 검증
  const trimmedTopic = topic.trim();
  if (trimmedTopic.length < 3) {
    return { is_valid: false, error_message: "주제는 3자 이상이어야 합니다" };
  }
  if (trimmedTopic.length > 500) {
    return { is_valid: false, error_message: "주제는 500자 이하이어야 합니다" };
  }

  // Google Sheets ID 형식 검증 (대략적)
  if (!sheets_id || sheets_id.length < 20) {
    return { is_valid: false, error_message: `유효하지 않은 Google Sheets ID: ${sheets_id}` };
  }

  // run_id 생성 (멱등성용)
  const today = new Date().toISOString().split("T")[0];  // YYYY-MM-DD
  const hash = crypto
    .createHash("sha256")
    .update(trimmedTopic + today)
    .digest("hex");
  const run_id = hash.slice(0, 16);

  return {
    is_valid: true,
    normalized_topic: trimmedTopic.slice(0, 200),
    keywords: keywords.filter(k => k.trim().length > 0).map(k => k.trim()),
    run_id,
    created_at: new Date().toISOString(),
  };
}
```

---

## 2. query_generator.ts

```typescript
import * as wmill from "windmill-client";

export async function main(
  topic: string,
  keywords: string[] = [],
  num_queries: number = 4,
  language: string = "Korean",
  model: string = "google/gemini-2.5-flash"
) {
  const apiKey = await wmill.getVariable("u/admin/openrouter_api_key");

  const keywordHint = keywords.length > 0
    ? `\nFocus on these specific aspects: ${keywords.join(", ")}`
    : "";

  const prompt = `Generate exactly ${num_queries} specific web search queries for researching the following topic.
Topic: "${topic}"${keywordHint}

Requirements:
- Each query should explore a different angle (overview, trends, examples, challenges, future)
- Queries should be specific enough to return relevant results
- Mix English and ${language} queries for broader coverage
- Return ONLY a JSON array of strings, no explanation

Example format:
["query 1", "query 2", "query 3", "query 4"]`;

  const response = await fetch("https://openrouter.ai/api/v1/chat/completions", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model,
      messages: [{ role: "user", content: prompt }],
      temperature: 0.3,
      max_tokens: 512,
    }),
  });

  if (!response.ok) {
    const err = await response.json();
    throw new Error(`OpenRouter 오류 ${response.status}: ${JSON.stringify(err)}`);
  }

  const result = await response.json();
  const content = result.choices[0].message.content.trim();

  // JSON 배열 파싱
  const jsonMatch = content.match(/\[[\s\S]*\]/);
  if (!jsonMatch) {
    throw new Error(`쿼리 생성 실패: 유효한 JSON 배열이 없음. 응답: ${content}`);
  }

  let sub_queries: string[] = JSON.parse(jsonMatch[0]);
  sub_queries = sub_queries
    .filter(q => typeof q === "string" && q.trim().length > 0)
    .slice(0, num_queries);

  if (sub_queries.length === 0) {
    throw new Error("쿼리 생성 결과가 비어있음");
  }

  return { sub_queries, original_topic: topic };
}
```

---

## 3. search_web.ts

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
  max_results: number = 5
) {
  const searxngUrl = await wmill.getVariable("u/admin/searxng_url");

  const params = new URLSearchParams({
    q: query,
    format: "json",
    categories: "general",
    pageno: "1",
  });

  const response = await fetch(`${searxngUrl}/search?${params}`, {
    headers: { Accept: "application/json" },
    signal: AbortSignal.timeout(25000),
  });

  if (!response.ok) {
    throw new Error(`SearXNG 오류 ${response.status}: ${response.statusText}`);
  }

  const data = await response.json();
  const results = (data.results ?? []).slice(0, max_results);

  return {
    query: data.query,
    total_found: data.number_of_results ?? 0,
    results: results.map((r: SearXNGResult) => ({
      title: r.title ?? "",
      url: r.url,
      snippet: r.content ?? "",
      engine: r.engine ?? "",
      score: r.score ?? 0,
      date: r.publishedDate ?? null,
    })),
  };
}
```

---

## 4. extract_content.ts

계층별 fallback: fetch+Readability → Crawl4AI → 스니펫만 사용

```typescript
import * as wmill from "windmill-client";
import { Readability } from "@mozilla/readability";
import { JSDOM } from "jsdom";

interface SearchResult {
  url: string;
  title: string;
  snippet: string;
  score: number;
}

interface SearchWebOutput {
  results: SearchResult[];
}

async function extractWithFetch(url: string, maxChars: number): Promise<string | null> {
  try {
    const response = await fetch(url, {
      headers: {
        "User-Agent": "Mozilla/5.0 (compatible; WindmillBot/1.0; +https://windmill.dev)",
        Accept: "text/html,application/xhtml+xml",
      },
      signal: AbortSignal.timeout(12000),
      redirect: "follow",
    });

    if (!response.ok) return null;
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("text/html")) return null;

    const html = await response.text();
    const dom = new JSDOM(html, { url });
    const reader = new Readability(dom.window.document);
    const article = reader.parse();

    if (!article || !article.textContent) return null;
    return article.textContent.trim().slice(0, maxChars);
  } catch {
    return null;
  }
}

async function extractWithCrawl4AI(url: string, maxChars: number, crawl4aiUrl: string): Promise<string | null> {
  try {
    const response = await fetch(`${crawl4aiUrl}/crawl`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        urls: [url],
        browser_config: { type: "BrowserConfig", params: { headless: true } },
        crawler_config: {
          type: "CrawlerRunConfig",
          params: {
            cache_mode: "bypass",
            word_count_threshold: 20,
            remove_overlay_elements: true,
          },
        },
      }),
      signal: AbortSignal.timeout(50000),
    });

    if (!response.ok) return null;
    const data = await response.json();
    const markdown: string = data.results?.[0]?.markdown ?? "";
    if (!markdown) return null;
    return markdown.slice(0, maxChars);
  } catch {
    return null;
  }
}

export async function main(
  search_results: SearchWebOutput,
  max_per_source: number = 5000
) {
  const crawl4aiUrl = await wmill.getVariable("u/admin/crawl4ai_url");

  const results = search_results.results ?? [];
  const extracted = await Promise.all(
    results.map(async (r) => {
      // 계층 1: fetch + Readability
      let content = await extractWithFetch(r.url, max_per_source);
      let method: string = "fetch_readability";

      // 계층 2: Crawl4AI (JS 렌더링 필요 시)
      if (!content || content.length < 200) {
        content = await extractWithCrawl4AI(r.url, max_per_source, crawl4aiUrl);
        method = "crawl4ai";
      }

      // 계층 3: 스니펫만 사용
      if (!content || content.length < 100) {
        content = r.snippet;
        method = "snippet_only";
      }

      return {
        url: r.url,
        title: r.title,
        content: content ?? "",
        extraction_method: method,
        word_count: (content ?? "").split(/\s+/).length,
      };
    })
  );

  return { extracted: extracted.filter(e => e.content.length > 50) };
}
```

---

## 5. summarize_chunk.ts

```typescript
import * as wmill from "windmill-client";

interface ExtractedSource {
  url: string;
  title: string;
  content: string;
  extraction_method: string;
  word_count: number;
}

interface ExtractContentOutput {
  extracted: ExtractedSource[];
}

export async function main(
  query: string,
  extracted_sources: ExtractContentOutput,
  language: string = "Korean",
  model: string = "google/gemini-2.5-flash"
) {
  const apiKey = await wmill.getVariable("u/admin/openrouter_api_key");

  const sources = extracted_sources.extracted ?? [];
  if (sources.length === 0) {
    return { query, summaries: [] };
  }

  const summaries = await Promise.all(
    sources.map(async (source) => {
      if (!source.content || source.content.length < 100) {
        return {
          url: source.url,
          title: source.title,
          summary: source.content || "콘텐츠 없음",
          relevance_score: 0,
        };
      }

      // 소스 내용 300자로 제한 (비용 절감)
      const truncated = source.content.slice(0, 8000);
      const prompt = `Summarize the following web page content in relation to the search query.

Query: "${query}"
URL: ${source.url}
Content:
${truncated}

Instructions:
- Write a concise summary in ${language} (2-4 sentences, max 300 characters)
- Focus only on information relevant to the query
- Include specific facts, numbers, or dates if present
- Rate relevance to query from 0-10

Respond with JSON only:
{"summary": "...", "relevance_score": 7}`;

      try {
        const response = await fetch("https://openrouter.ai/api/v1/chat/completions", {
          method: "POST",
          headers: {
            Authorization: `Bearer ${apiKey}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            model,
            messages: [{ role: "user", content: prompt }],
            temperature: 0.1,
            max_tokens: 256,
          }),
          signal: AbortSignal.timeout(30000),
        });

        if (!response.ok) {
          return { url: source.url, title: source.title, summary: source.content.slice(0, 300), relevance_score: 5 };
        }

        const result = await response.json();
        const raw = result.choices[0].message.content.trim();
        const jsonMatch = raw.match(/\{[\s\S]*\}/);
        if (!jsonMatch) {
          return { url: source.url, title: source.title, summary: raw.slice(0, 300), relevance_score: 5 };
        }
        const parsed = JSON.parse(jsonMatch[0]);
        return {
          url: source.url,
          title: source.title,
          summary: parsed.summary ?? "",
          relevance_score: Math.min(10, Math.max(0, parsed.relevance_score ?? 5)),
        };
      } catch {
        return {
          url: source.url,
          title: source.title,
          summary: source.content.slice(0, 300),
          relevance_score: 3,
        };
      }
    })
  );

  return {
    query,
    summaries: summaries.filter(s => s.summary.length > 10),
  };
}
```

---

## 6. aggregate_summaries.ts

```typescript
interface Summary {
  url: string;
  title: string;
  summary: string;
  relevance_score: number;
}

interface LoopResult {
  step2c_summarize?: {
    query: string;
    summaries: Summary[];
  };
}

export async function main(
  loop_results: LoopResult[],
  topic: string
) {
  // 모든 루프 결과에서 요약 수집
  const allSummaries: Array<Summary & { query: string }> = [];
  const seenUrls = new Set<string>();

  for (const loopResult of (loop_results ?? [])) {
    const step = loopResult?.step2c_summarize;
    if (!step?.summaries) continue;

    for (const s of step.summaries) {
      if (!s.url || seenUrls.has(s.url)) continue;
      if (!s.summary || s.summary.length < 20) continue;
      seenUrls.add(s.url);
      allSummaries.push({ ...s, query: step.query ?? "" });
    }
  }

  // 관련성 점수로 정렬
  allSummaries.sort((a, b) => b.relevance_score - a.relevance_score);

  // 소스 번호 매기기
  const sources = allSummaries.map((s, i) => ({
    id: i + 1,
    title: s.title,
    url: s.url,
    date: null as string | null,
  }));

  // 컨텍스트 텍스트 생성 ([번호] 인용 포함)
  const contextParts = allSummaries.map((s, i) => {
    return `[${i + 1}] ${s.title}\nURL: ${s.url}\nSummary: ${s.summary}`;
  });

  const context_text = `Research Topic: ${topic}\n\n` +
    `Total Sources: ${allSummaries.length}\n\n` +
    contextParts.join("\n\n---\n\n");

  const token_estimate = Math.ceil(context_text.length / 4);

  return {
    context_text,
    sources,
    token_estimate,
    source_count: allSummaries.length,
  };
}
```

---

## 7. generate_report.ts

```typescript
import * as wmill from "windmill-client";

const REPORT_JSON_SCHEMA = {
  type: "json_schema",
  json_schema: {
    name: "research_report",
    strict: true,
    schema: {
      type: "object",
      properties: {
        title: { type: "string" },
        executive_summary: { type: "string" },
        report_markdown: { type: "string" },
        key_findings: {
          type: "array",
          items: {
            type: "object",
            properties: {
              finding: { type: "string" },
              significance: { type: "string", enum: ["high", "medium", "low"] },
              supporting_data: { type: "string" },
              sources: { type: "array", items: { type: "integer" } },
            },
            required: ["finding", "significance", "supporting_data", "sources"],
            additionalProperties: false,
          },
        },
        sources: {
          type: "array",
          items: {
            type: "object",
            properties: {
              id: { type: "integer" },
              title: { type: "string" },
              url: { type: "string" },
              date: { type: ["string", "null"] },
            },
            required: ["id", "title", "url", "date"],
            additionalProperties: false,
          },
        },
        metadata: {
          type: "object",
          properties: {
            topic: { type: "string" },
            keywords: { type: "array", items: { type: "string" } },
            search_result_count: { type: "integer" },
            generated_at: { type: "string" },
            model: { type: "string" },
            run_id: { type: "string" },
            dry_run: { type: "boolean" },
          },
          required: ["topic", "keywords", "search_result_count", "generated_at", "model", "run_id", "dry_run"],
          additionalProperties: false,
        },
      },
      required: ["title", "executive_summary", "report_markdown", "key_findings", "sources", "metadata"],
      additionalProperties: false,
    },
  },
};

export async function main(
  context_text: string,
  sources: Array<{ id: number; title: string; url: string; date: string | null }>,
  topic: string,
  keywords: string[] = [],
  run_id: string,
  language: string = "Korean",
  audience: string = "business stakeholders",
  model: string = "google/gemini-2.5-flash",
  dry_run: boolean = false
) {
  const apiKey = await wmill.getVariable("u/admin/openrouter_api_key");
  const today = new Date().toISOString();

  const systemPrompt = `You are an expert research analyst. Generate comprehensive, well-structured reports in Markdown.
Always cite sources using [N] notation inline and include a numbered References section.
Write the report in ${language}. Be factual and analytical.`;

  const userPrompt = `## Research Task
Topic: ${topic}
Keywords: ${keywords.join(", ") || "none"}
Date: ${today.split("T")[0]}
Audience: ${audience}

## Source Material
${context_text}

## Report Requirements
Generate a comprehensive research report with the following structure:
1. Executive Summary (3-5 bullet points, plain text)
2. Key Findings (2-4 major themes with H2 sections, cite sources as [1], [2], etc.)
3. Trend Analysis
4. Challenges and Risks
5. Conclusion
6. References (numbered list with URLs)

Additional requirements:
- Minimum 800 words
- Use Markdown formatting
- Only include information from the provided sources
- Flag if sources conflict with each other

Also provide:
- A concise title for the report
- A 3-sentence executive_summary in plain text (for email preview)
- key_findings array (top 3-5 most important findings)`;

  // 재시도 로직
  const retryableCodes = new Set([408, 429, 502, 503]);
  let lastError: Error | null = null;

  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const response = await fetch("https://openrouter.ai/api/v1/chat/completions", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${apiKey}`,
          "Content-Type": "application/json",
          "HTTP-Referer": "https://windmill.dev",
          "X-Title": "Windmill Research Pipeline",
        },
        body: JSON.stringify({
          models: [model, "anthropic/claude-sonnet-4", "openai/gpt-4.1-mini"],
          messages: [
            { role: "system", content: systemPrompt },
            { role: "user", content: userPrompt },
          ],
          temperature: 0.2,
          max_tokens: 4096,
          response_format: REPORT_JSON_SCHEMA,
        }),
        signal: AbortSignal.timeout(170000),
      });

      if (retryableCodes.has(response.status) && attempt < 2) {
        const delay = Math.min(1000 * 2 ** attempt + Math.random() * 1000, 30000);
        await new Promise(r => setTimeout(r, delay));
        continue;
      }

      if (!response.ok) {
        const err = await response.json();
        throw new Error(`OpenRouter 오류 ${response.status}: ${JSON.stringify(err)}`);
      }

      const result = await response.json();
      const content = result.choices[0].message.content;
      const report = typeof content === "string" ? JSON.parse(content) : content;

      // 메타데이터 덮어쓰기 (LLM 생성값보다 실제값 우선)
      report.metadata = {
        topic,
        keywords,
        search_result_count: sources.length,
        generated_at: today,
        model: result.model ?? model,
        run_id,
        dry_run,
      };

      // 소스 목록을 실제 수집한 것으로 교체
      report.sources = sources;

      return report;
    } catch (e) {
      lastError = e as Error;
      if (attempt < 2) {
        await new Promise(r => setTimeout(r, 5000 * (attempt + 1)));
      }
    }
  }

  throw lastError ?? new Error("보고서 생성 실패: 알 수 없는 오류");
}
```

---

## 8. send_gmail.ts

```typescript
import * as wmill from "windmill-client";

type GmailAuth = { token: string };

function markdownToHtml(md: string): string {
  return md
    .replace(/^### (.+)$/gm, "<h3>$1</h3>")
    .replace(/^## (.+)$/gm, "<h2>$1</h2>")
    .replace(/^# (.+)$/gm, "<h1>$1</h1>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`(.+?)`/g, "<code>$1</code>")
    .replace(/^\- (.+)$/gm, "<li>$1</li>")
    .replace(/\n\n/g, "</p><p>")
    .replace(/^(?!<[h|l|p])(.+)$/gm, "<p>$1</p>");
}

function buildEmailHtml(report: any, run_id: string): string {
  const today = new Date().toLocaleDateString("ko-KR", { year: "numeric", month: "long", day: "numeric" });
  const bodyHtml = markdownToHtml(report.report_markdown ?? "");

  const sourcesHtml = (report.sources ?? [])
    .map((s: any) => `<li>[${s.id}] <a href="${s.url}">${s.title}</a></li>`)
    .join("\n");

  return `<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><style>
  body { font-family: Arial, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; color: #333; }
  h1 { color: #1a73e8; border-bottom: 2px solid #1a73e8; padding-bottom: 10px; }
  h2 { color: #1a73e8; margin-top: 30px; }
  h3 { color: #333; }
  .summary-box { background: #f8f9fa; border-left: 4px solid #1a73e8; padding: 15px; margin: 20px 0; }
  .meta { color: #666; font-size: 12px; margin-top: 30px; border-top: 1px solid #ddd; padding-top: 10px; }
  a { color: #1a73e8; }
  code { background: #f1f3f4; padding: 2px 4px; border-radius: 3px; }
  li { margin-bottom: 5px; }
</style></head>
<body>
  <h1>${report.title ?? "자동화 리포트"}</h1>
  <p style="color: #666;">${today}</p>

  <div class="summary-box">
    <strong>요약</strong><br>
    ${report.executive_summary ?? ""}
  </div>

  ${bodyHtml}

  ${(report.sources ?? []).length > 0 ? `
  <h2>참조 소스</h2>
  <ol>${sourcesHtml}</ol>` : ""}

  <div class="meta">
    생성 모델: ${report.metadata?.model ?? "-"} &nbsp;|&nbsp;
    소스: ${(report.sources ?? []).length}개 &nbsp;|&nbsp;
    실행 ID: ${run_id}
  </div>
</body>
</html>`;
}

export async function main(
  gmail_auth: GmailAuth,
  to_email: string,
  report: any,
  run_id: string,
  dry_run: boolean = false
) {
  if (dry_run) {
    console.log(`[dry_run] Gmail 전송 건너뜀: ${to_email}`);
    return { status: "skipped", dry_run: true };
  }

  const subject = `[리포트] ${report.title ?? "자동화 리포트"} — ${new Date().toLocaleDateString("ko-KR")}`;
  const htmlBody = buildEmailHtml(report, run_id);
  const textBody = report.executive_summary ?? report.title ?? "리포트가 생성되었습니다.";

  // RFC-2822 MIME 메시지 빌드
  const boundary = `boundary_${Date.now()}`;
  const mimeMessage = [
    `From: me`,
    `To: ${to_email}`,
    `Subject: ${subject}`,
    `MIME-Version: 1.0`,
    `Content-Type: multipart/alternative; boundary="${boundary}"`,
    ``,
    `--${boundary}`,
    `Content-Type: text/plain; charset=UTF-8`,
    ``,
    textBody,
    ``,
    `--${boundary}`,
    `Content-Type: text/html; charset=UTF-8`,
    ``,
    htmlBody,
    ``,
    `--${boundary}--`,
  ].join("\r\n");

  // Base64Url 인코딩
  const encoded = btoa(unescape(encodeURIComponent(mimeMessage)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");

  // 재시도 로직
  for (let attempt = 0; attempt < 3; attempt++) {
    const response = await fetch(
      "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${gmail_auth.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ raw: encoded }),
      }
    );

    if (response.ok) {
      const data = await response.json();
      return { status: "sent", message_id: data.id, dry_run: false };
    }

    const status = response.status;
    if ((status === 429 || status >= 500) && attempt < 2) {
      const delay = Math.min(1000 * 2 ** attempt + Math.random() * 1000, 32000);
      await new Promise(r => setTimeout(r, delay));
      continue;
    }

    const err = await response.json();
    throw new Error(`Gmail 오류 ${status}: ${JSON.stringify(err)}`);
  }

  throw new Error("Gmail 전송 최대 재시도 초과");
}
```

---

## 9. append_sheets.ts

```typescript
import * as wmill from "windmill-client";

type GSheetsAuth = { token: string };

async function withRetry<T>(fn: () => Promise<T>, maxRetries = 3): Promise<T> {
  for (let attempt = 0; attempt < maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err: any) {
      const status = err?.status ?? 0;
      if ((status === 429 || status >= 500) && attempt < maxRetries - 1) {
        const delay = Math.min(1000 * 2 ** attempt + Math.random() * 500, 32000);
        await new Promise(r => setTimeout(r, delay));
      } else {
        throw err;
      }
    }
  }
  throw new Error("최대 재시도 초과");
}

async function sheetsRequest(
  token: string,
  method: string,
  url: string,
  body?: object
) {
  const response = await fetch(url, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
  });

  if (!response.ok) {
    const err = await response.json();
    const e: any = new Error(`Sheets 오류 ${response.status}: ${JSON.stringify(err)}`);
    e.status = response.status;
    throw e;
  }

  return response.json();
}

async function checkDuplicate(
  token: string,
  sheets_id: string,
  sheets_tab: string,
  run_id: string
): Promise<boolean> {
  try {
    const url = `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(sheets_tab)}!A:A`;
    const data = await sheetsRequest(token, "GET", url);
    const values: string[][] = data.values ?? [];
    return values.some(row => row[0] === run_id);
  } catch {
    return false;  // 확인 실패 시 추가 진행
  }
}

export async function main(
  gsheets_auth: GSheetsAuth,
  sheets_id: string,
  sheets_tab: string = "Reports",
  report: any,
  run_id: string,
  dry_run: boolean = false
) {
  if (dry_run) {
    console.log(`[dry_run] Sheets 기록 건너뜀: ${sheets_id}`);
    return { status: "skipped", dry_run: true };
  }

  const token = gsheets_auth.token;

  // 중복 확인
  const isDuplicate = await checkDuplicate(token, sheets_id, sheets_tab, run_id);
  if (isDuplicate) {
    console.log(`[duplicate] run_id=${run_id} 이미 존재함`);
    return { status: "duplicate", dry_run: false };
  }

  const today = new Date().toISOString().split("T")[0];
  const keyFindingsCount = (report.key_findings ?? []).length;
  const sourceCount = (report.sources ?? []).length;
  const executionTime = Math.round(
    (new Date().getTime() - new Date(report.metadata?.generated_at ?? Date.now()).getTime()) / 1000
  );

  const row = [
    run_id,
    today,
    report.metadata?.topic ?? "",
    report.title ?? "",
    report.executive_summary ?? "",
    keyFindingsCount,
    sourceCount,
    report.metadata?.model ?? "",
    "completed",
    executionTime,
  ];

  const appendUrl = `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(sheets_tab)}!A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`;

  const result = await withRetry(() =>
    sheetsRequest(token, "POST", appendUrl, { values: [row] })
  );

  return {
    status: "appended",
    updated_range: result.updates?.updatedRange,
    dry_run: false,
  };
}
```

---

## 10. notify_error.ts (Error Handler)

```typescript
import * as wmill from "windmill-client";

type GmailAuth = { token: string };

export async function main(
  gmail_auth: GmailAuth,
  step_path: string,
  error_message: string,
  job_id: string,
  is_flow: boolean,
  workspace_id: string
) {
  const adminEmail = await wmill.getVariable("u/admin/report_recipient");
  const sheetsId = await wmill.getVariable("u/admin/sheets_id");
  const today = new Date().toISOString();

  // 에러 알림 이메일 전송
  const subject = `[ERROR] Research Pipeline 실패 — ${new Date().toLocaleDateString("ko-KR")}`;
  const htmlBody = `<!DOCTYPE html>
<html><body style="font-family: Arial, sans-serif; padding: 20px;">
  <h2 style="color: #d32f2f;">파이프라인 실패 알림</h2>
  <table style="border-collapse: collapse; width: 100%;">
    <tr><th style="text-align:left; padding: 8px; background:#ffebee;">항목</th><th style="text-align:left; padding: 8px; background:#ffebee;">내용</th></tr>
    <tr><td style="padding:8px;border:1px solid #eee;">실패 시간</td><td style="padding:8px;border:1px solid #eee;">${today}</td></tr>
    <tr><td style="padding:8px;border:1px solid #eee;">실패 스텝</td><td style="padding:8px;border:1px solid #eee;">${step_path}</td></tr>
    <tr><td style="padding:8px;border:1px solid #eee;">에러 메시지</td><td style="padding:8px;border:1px solid #eee;">${error_message}</td></tr>
    <tr><td style="padding:8px;border:1px solid #eee;">Job ID</td><td style="padding:8px;border:1px solid #eee;">${job_id}</td></tr>
    <tr><td style="padding:8px;border:1px solid #eee;">워크스페이스</td><td style="padding:8px;border:1px solid #eee;">${workspace_id}</td></tr>
  </table>
</body></html>`;

  const mimeMessage = [
    `To: ${adminEmail}`,
    `Subject: ${subject}`,
    `MIME-Version: 1.0`,
    `Content-Type: text/html; charset=UTF-8`,
    ``,
    htmlBody,
  ].join("\r\n");

  const encoded = btoa(unescape(encodeURIComponent(mimeMessage)))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

  try {
    await fetch("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${gmail_auth.token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ raw: encoded }),
    });
  } catch (e) {
    console.error("에러 알림 이메일 전송 실패:", e);
  }

  // Errors 탭에 로그 기록
  if (sheetsId) {
    try {
      const gsheets = await wmill.getResource("u/admin/gsheets_oauth") as { token: string };
      const row = [today, "(unknown)", step_path, error_message, job_id];
      await fetch(
        `https://sheets.googleapis.com/v4/spreadsheets/${sheetsId}/values/Errors!A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${gsheets.token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ values: [row] }),
        }
      );
    } catch (e) {
      console.error("Sheets 에러 로그 기록 실패:", e);
    }
  }

  return { notified: true, error_logged: !!sheetsId };
}
```

---

## 11. 패키지 의존성 참조

스크립트별 필요한 npm 패키지 (Windmill에서 `import "npm:..."` 형식으로 사용):

| 스크립트 | 패키지 |
|---|---|
| extract_content.ts | `@mozilla/readability`, `jsdom` |
| (선택) 마크다운 변환 | `marked` |

Windmill Bun 런타임에서 import 예시:
```typescript
import { Readability } from "npm:@mozilla/readability";
import { JSDOM } from "npm:jsdom";
import { marked } from "npm:marked";
```

---

## 12. Worker Group Tag 설정

| 스크립트 | Worker Tag | 이유 |
|---|---|---|
| 기본 스크립트 (1-9번) | 없음 (default) | HTTP, 데이터 처리 |
| Playwright 직접 사용 시 | `chromium` | reports 워커 그룹 필요 |

**주의:** `extract_content.ts`는 Crawl4AI에 REST 요청을 보내는 방식이므로 기본 워커에서 실행 가능. Playwright를 직접 import하는 경우에만 `chromium` 태그 필요.
