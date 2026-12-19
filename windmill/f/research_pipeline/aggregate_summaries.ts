interface SourceSummary {
  url: string;
  title: string;
  summary: string;
  relevance_score: number;
}

interface LoopIterationResult {
  query: string;
  summaries: SourceSummary[];
}

interface AggregatedSource {
  id: number;
  title: string;
  url: string;
  date: string | null;
}

export async function main(
  loop_results: LoopIterationResult[],
  topic: string
): Promise<{
  context_text: string;
  sources: AggregatedSource[];
  token_estimate: number;
  source_count: number;
}> {
  const results = loop_results ?? [];

  const seenUrls = new Set<string>();
  const allSummaries: SourceSummary[] = [];

  for (const result of results) {
    const summaries = result.summaries ?? [];
    for (const s of summaries) {
      if (!s.summary || s.summary.length < 20) continue;
      if (seenUrls.has(s.url)) continue;
      seenUrls.add(s.url);
      allSummaries.push(s);
    }
  }

  allSummaries.sort((a, b) => b.relevance_score - a.relevance_score);

  const sources: AggregatedSource[] = allSummaries.map((s, idx) => ({
    id: idx + 1,
    title: s.title,
    url: s.url,
    date: null,
  }));

  const sourceCount = allSummaries.length;

  if (sourceCount === 0) {
    throw new Error("수집된 소스가 없습니다");
  }

  const contextLines: string[] = [
    `Research Topic: ${topic}`,
    "",
    `Total Sources: ${sourceCount}`,
    "",
  ];

  for (let i = 0; i < allSummaries.length; i++) {
    const s = allSummaries[i];
    contextLines.push(`[${i + 1}] ${s.title}`);
    contextLines.push(`URL: ${s.url}`);
    contextLines.push(`Summary: ${s.summary}`);
    contextLines.push("");
    contextLines.push("---");
    contextLines.push("");
  }

  const context_text = contextLines.join("\n");
  const token_estimate = Math.ceil(context_text.length / 4);

  return {
    context_text,
    sources,
    token_estimate,
    source_count: sourceCount,
  };
}
