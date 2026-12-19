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

interface SourceSummary {
  url: string;
  title: string;
  summary: string;
  relevance_score: number;
}

export async function main(
  query: string,
  extracted_sources: ExtractContentOutput,
  language: string = "Korean",
  model: string = "google/gemini-2.5-flash"
): Promise<{
  query: string;
  summaries: SourceSummary[];
}> {
  const apiKey = await wmill.getVariable("u/admin/openrouter_api_key");

  const sources = extracted_sources.extracted ?? [];

  if (sources.length === 0) {
    return { query, summaries: [] };
  }

  const summaries = await Promise.all(
    sources.map(async (source): Promise<SourceSummary> => {
      const { url, title, content } = source;

      if (!content || content.length < 100) {
        return {
          url,
          title,
          summary: content || "콘텐츠 없음",
          relevance_score: 0,
        };
      }

      const truncated = content.slice(0, 8000);

      const prompt = `Summarize the following web page content in relation to the search query.

Query: "${query}"
URL: ${url}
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
        const response = await fetch(
          "https://openrouter.ai/api/v1/chat/completions",
          {
            method: "POST",
            headers: {
              Authorization: `Bearer ${apiKey}`,
              "Content-Type": "application/json",
              "HTTP-Referer": "https://windmill.dev",
              "X-Title": "Windmill Research Pipeline",
            },
            body: JSON.stringify({
              model,
              messages: [
                {
                  role: "user",
                  content: prompt,
                },
              ],
              temperature: 0.1,
              max_tokens: 256,
            }),
            signal: AbortSignal.timeout(30000),
          }
        );

        if (!response.ok) {
          throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        const data = await response.json();
        const rawContent: string = data.choices[0].message.content;

        const match = rawContent.match(/\{[\s\S]*\}/);
        if (!match) {
          throw new Error("No JSON found in response");
        }

        const parsed = JSON.parse(match[0]) as {
          summary?: string;
          relevance_score?: number;
        };

        const relevance_score = Math.min(
          10,
          Math.max(0, parsed.relevance_score ?? 5)
        );

        return {
          url,
          title,
          summary: parsed.summary ?? content.slice(0, 300),
          relevance_score,
        };
      } catch (_err) {
        return {
          url,
          title,
          summary: content.slice(0, 300),
          relevance_score: 3,
        };
      }
    })
  );

  return {
    query,
    summaries: summaries.filter((s) => s.summary.length > 10),
  };
}
