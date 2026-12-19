import * as wmill from "windmill-client";

interface SearchResult {
  url: string;
  title: string;
  snippet: string;
  score: number;
}

interface SearchWebOutput {
  results: SearchResult[];
}

interface ExtractedSource {
  url: string;
  title: string;
  content: string;
  extraction_method: "fetch_text" | "crawl4ai" | "snippet";
  word_count: number;
}

function stripHtml(html: string): string {
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<nav[\s\S]*?<\/nav>/gi, " ")
    .replace(/<header[\s\S]*?<\/header>/gi, " ")
    .replace(/<footer[\s\S]*?<\/footer>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#039;/g, "'")
    .replace(/\s{2,}/g, " ")
    .trim();
}

async function extractWithFetch(
  url: string,
  maxChars: number
): Promise<string | null> {
  try {
    const response = await fetch(url, {
      headers: {
        "User-Agent":
          "Mozilla/5.0 (compatible; WindmillBot/1.0; +https://windmill.dev)",
      },
      signal: AbortSignal.timeout(12000),
    });

    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("text/html")) {
      return null;
    }

    const html = await response.text();
    const text = stripHtml(html);

    if (text.length < 200) {
      return null;
    }

    return text.slice(0, maxChars);
  } catch {
    return null;
  }
}

async function extractWithCrawl4AI(
  url: string,
  maxChars: number,
  crawl4aiUrl: string
): Promise<string | null> {
  try {
    const response = await fetch(`${crawl4aiUrl}/crawl`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        urls: [url],
        browser_config: {
          type: "BrowserConfig",
          params: { headless: true },
        },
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

    const data = await response.json();
    const markdown: string | undefined = data.results?.[0]?.markdown;

    if (!markdown) {
      return null;
    }

    return markdown.slice(0, maxChars);
  } catch {
    return null;
  }
}

export async function main(
  search_results: SearchWebOutput,
  max_per_source: number = 5000
): Promise<{ extracted: ExtractedSource[] }> {
  const crawl4aiUrl = await wmill.getVariable("u/admin/crawl4ai_url");

  const rawResults: SearchResult[] = search_results.results ?? [];

  const extracted: (ExtractedSource | null)[] = await Promise.all(
    rawResults.map(async (r: SearchResult): Promise<ExtractedSource | null> => {
      let content: string | null = null;
      let extraction_method: "fetch_text" | "crawl4ai" | "snippet";

      content = await extractWithFetch(r.url, max_per_source);
      if (content && content.length >= 200) {
        extraction_method = "fetch_text";
      } else {
        content = await extractWithCrawl4AI(r.url, max_per_source, crawl4aiUrl);
        if (content && content.length >= 100) {
          extraction_method = "crawl4ai";
        } else {
          content = r.snippet || r.title || "";
          extraction_method = "snippet";
        }
      }

      const word_count = content.split(/\s+/).filter((w) => w.length > 0).length;

      if (content.length <= 30) {
        return null;
      }

      return {
        url: r.url,
        title: r.title,
        content,
        extraction_method,
        word_count,
      };
    })
  );

  return {
    extracted: extracted.filter((e): e is ExtractedSource => e !== null),
  };
}
