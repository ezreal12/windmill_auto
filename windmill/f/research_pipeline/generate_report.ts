import * as wmill from "windmill-client";

interface ReportSource {
  id: number;
  title: string;
  url: string;
  date: string | null;
}

interface KeyFinding {
  finding: string;
  significance: "high" | "medium" | "low";
  supporting_data: string;
  sources: number[];
}

interface ReportOutput {
  title: string;
  executive_summary: string;
  report_markdown: string;
  key_findings: KeyFinding[];
  sources: ReportSource[];
  metadata: {
    topic: string;
    keywords: string[];
    search_result_count: number;
    generated_at: string;
    model: string;
    run_id: string;
    dry_run: boolean;
  };
}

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
          required: [
            "topic",
            "keywords",
            "search_result_count",
            "generated_at",
            "model",
            "run_id",
            "dry_run",
          ],
          additionalProperties: false,
        },
      },
      required: [
        "title",
        "executive_summary",
        "report_markdown",
        "key_findings",
        "sources",
        "metadata",
      ],
      additionalProperties: false,
    },
  },
} as const;

export async function main(
  context_text: string,
  sources: ReportSource[],
  topic: string,
  keywords: string[] = [],
  run_id: string,
  language: string = "Korean",
  audience: string = "business stakeholders",
  model: string = "google/gemini-2.5-flash",
  dry_run: boolean = false
): Promise<ReportOutput> {
  const apiKey = await wmill.getVariable("u/admin/openrouter_api_key");

  const systemPrompt = `You are an expert research analyst. Generate comprehensive, well-structured reports in Markdown. Always cite sources using [N] notation inline and include a numbered References section. Write the report in ${language}.`;

  const today = new Date().toISOString().split("T")[0];
  const keywordsStr =
    keywords.length > 0 ? keywords.join(", ") : "(none specified)";

  const userPrompt = `Generate a comprehensive research report based on the following information.

Topic: ${topic}
Keywords: ${keywordsStr}
Date: ${today}
Target Audience: ${audience}

Research Context:
${context_text}

Report Requirements:
- Write a minimum of 800 words
- Structure the report with the following sections:
  1. Executive Summary
  2. Key Findings
  3. Trend Analysis
  4. Challenges and Risks
  5. Conclusion
  6. References
- Cite sources inline using [1], [2], etc. notation
- Each key finding must reference at least one source number
- Classify each key finding significance as "high", "medium", or "low"
- The references section must list all cited sources with their URLs
- Output must be valid JSON matching the required schema`;

  const retryableCodes = new Set([408, 429, 502, 503]);
  let lastError: Error = new Error("Unknown error");

  for (let attempt = 0; attempt < 3; attempt++) {
    let response: Response;

    try {
      response = await fetch(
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
            models: [model, "anthropic/claude-sonnet-4", "openai/gpt-4.1-mini"],
            messages: [
              { role: "system", content: systemPrompt },
              { role: "user", content: userPrompt },
            ],
            temperature: 0.2,
            max_tokens: 8192,
            response_format: REPORT_JSON_SCHEMA,
          }),
          signal: AbortSignal.timeout(170000),
        }
      );
    } catch (err) {
      lastError = err instanceof Error ? err : new Error(String(err));
      if (attempt < 2) {
        const delay = Math.min(
          1000 * 2 ** attempt + Math.random() * 1000,
          30000
        );
        await new Promise((r) => setTimeout(r, delay));
        continue;
      }
      break;
    }

    if (!response.ok) {
      lastError = new Error(`HTTP ${response.status}: ${response.statusText}`);
      if (retryableCodes.has(response.status) && attempt < 2) {
        const delay = Math.min(
          1000 * 2 ** attempt + Math.random() * 1000,
          30000
        );
        await new Promise((r) => setTimeout(r, delay));
        continue;
      }
      throw lastError;
    }

    const data = await response.json();
    const rawContent: string | object = data.choices[0].message.content;

    let parsed: ReportOutput;
    if (typeof rawContent === "object" && rawContent !== null) {
      parsed = rawContent as ReportOutput;
    } else {
      const str = rawContent as string;
      // Strip markdown code fences if present
      const stripped = str.replace(/^```(?:json)?\s*/i, "").replace(/\s*```\s*$/, "").trim();
      // Try to extract the outermost JSON object
      const start = stripped.indexOf("{");
      const end = stripped.lastIndexOf("}");
      if (start === -1 || end === -1) throw new Error("No JSON object found in LLM response");
      const jsonStr = stripped.slice(start, end + 1);
      parsed = JSON.parse(jsonStr) as ReportOutput;
    }

    parsed.metadata = {
      ...parsed.metadata,
      topic,
      keywords,
      search_result_count: sources.length,
      generated_at: new Date().toISOString(),
      model: (data.model as string | undefined) ?? model,
      run_id,
      dry_run,
    };

    parsed.sources = sources;

    return parsed;
  }

  throw lastError;
}
