import * as wmill from "windmill-client";

interface SearchResult {
  title: string;
  url: string;
  snippet: string;
  engine: string;
  score: number;
  date: string | null;
}

export async function main(
  query: string,
  max_results: number = 5
): Promise<{
  query: string;
  total_found: number;
  results: SearchResult[];
}> {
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
    throw new Error(
      `SearXNG request failed: ${response.status} ${response.statusText}`
    );
  }

  const data = await response.json();

  const rawResults: any[] = (data.results ?? []).slice(0, max_results);

  const results: SearchResult[] = rawResults.map((r: any) => ({
    title: r.title ?? "",
    url: r.url ?? "",
    snippet: r.content ?? "",
    engine: Array.isArray(r.engines) ? r.engines[0] ?? "" : r.engine ?? "",
    score: typeof r.score === "number" ? r.score : 0,
    date: r.publishedDate ?? null,
  }));

  return {
    query: data.query ?? query,
    total_found: data.number_of_results ?? 0,
    results,
  };
}
