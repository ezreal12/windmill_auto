import * as wmill from "windmill-client";

export async function main(
  topic: string,
  keywords: string[] = [],
  num_queries: number = 4,
  language: string = "Korean",
  model: string = "google/gemini-2.5-flash"
): Promise<{
  sub_queries: string[];
  original_topic: string;
}> {
  const apiKey = await wmill.getVariable("u/admin/openrouter_api_key");

  const keywordSection =
    keywords.length > 0
      ? `\nFocus on these specific aspects: ${keywords.join(", ")}`
      : "";

  const prompt =
    `Generate exactly ${num_queries} specific web search queries for researching the following topic.` +
    keywordSection +
    `\n\nTopic: ${topic}` +
    `\n\nRequirements:` +
    `\n- Each query must cover a different angle or subtopic.` +
    `\n- Mix English and ${language} queries.` +
    `\n- Return ONLY a JSON array of strings with no additional text, explanation, or markdown.` +
    `\n\nExample format: ["query one", "query two", "query three", "query four"]`;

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
    signal: AbortSignal.timeout(30000),
  });

  if (!response.ok) {
    const errorBody = await response.text();
    throw new Error(
      `OpenRouter API 요청 실패: ${response.status} ${response.statusText} - ${errorBody}`
    );
  }

  const data = (await response.json()) as {
    choices: { message: { content: string } }[];
  };

  const rawContent = data.choices?.[0]?.message?.content?.trim();
  if (!rawContent) {
    throw new Error("OpenRouter 응답에서 content를 찾을 수 없습니다.");
  }

  const arrayMatch = rawContent.match(/\[[\s\S]*\]/);
  if (!arrayMatch) {
    throw new Error(
      `응답에서 JSON 배열을 추출할 수 없습니다. 원본 응답: ${rawContent}`
    );
  }

  const parsed: unknown = JSON.parse(arrayMatch[0]);
  if (!Array.isArray(parsed)) {
    throw new Error("파싱된 값이 배열이 아닙니다.");
  }

  const sub_queries: string[] = (parsed as unknown[])
    .filter((item): item is string => typeof item === "string")
    .slice(0, num_queries);

  if (sub_queries.length === 0) {
    throw new Error("유효한 검색 쿼리가 생성되지 않았습니다.");
  }

  return { sub_queries, original_topic: topic };
}
