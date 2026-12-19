import * as wmill from "windmill-client";

type GSheetsAuth = { token: string };

interface ReportOutput {
  title: string;
  executive_summary: string;
  key_findings: Array<{
    finding: string;
    significance: string;
    supporting_data: string;
    sources: number[];
  }>;
  sources: Array<{ id: number; title: string; url: string; date: string | null }>;
  metadata: {
    topic: string;
    model: string;
    run_id: string;
    generated_at: string;
  };
}

async function withRetry<T>(fn: () => Promise<T>, maxRetries = 3): Promise<T> {
  for (let attempt = 0; attempt < maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err: any) {
      const status = err?.status ?? 0;
      if ((status === 429 || status >= 500) && attempt < maxRetries - 1) {
        await new Promise((r) =>
          setTimeout(r, Math.min(1000 * 2 ** attempt + Math.random() * 500, 32000))
        );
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
): Promise<any> {
  const response = await fetch(url, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(30000),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    const e: any = new Error(`Sheets 오류 ${response.status}: ${JSON.stringify(err)}`);
    e.status = response.status;
    throw e;
  }

  return response.json();
}

async function ensureSheetTab(
  token: string,
  sheets_id: string,
  sheets_tab: string
): Promise<void> {
  const HEADERS = [
    "run_id", "날짜", "주제", "제목", "요약",
    "주요발견수", "소스수", "모델", "상태", "실행시간(초)",
  ];

  const info = await sheetsRequest(
    token,
    "GET",
    `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}?fields=sheets.properties`
  );
  const sheets = info.sheets as Array<{ properties: { title: string; sheetId: number } }>;
  const matchedSheet = sheets?.find((s) => s.properties?.title === sheets_tab);

  if (!matchedSheet) {
    await sheetsRequest(
      token,
      "POST",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}:batchUpdate`,
      { requests: [{ addSheet: { properties: { title: sheets_tab } } }] }
    );
    await sheetsRequest(
      token,
      "PUT",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(
        sheets_tab
      )}!A1:J1?valueInputOption=USER_ENTERED`,
      { values: [HEADERS] }
    );
    console.log(`시트 탭 '${sheets_tab}' 생성 및 헤더 추가 완료`);
    return;
  }

  // 탭이 존재할 때: A1이 헤더인지 확인
  const firstRowResp = await sheetsRequest(
    token,
    "GET",
    `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(
      sheets_tab
    )}!A1`
  );
  const a1Value = firstRowResp.values?.[0]?.[0];

  if (a1Value !== "run_id") {
    // 헤더 없음 — Row 1 위에 헤더 행 삽입 후 헤더 기록
    await sheetsRequest(
      token,
      "POST",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}:batchUpdate`,
      {
        requests: [{
          insertDimension: {
            range: {
              sheetId: matchedSheet.properties.sheetId,
              dimension: "ROWS",
              startIndex: 0,
              endIndex: 1,
            },
            inheritFromBefore: false,
          },
        }],
      }
    );
    await sheetsRequest(
      token,
      "PUT",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(
        sheets_tab
      )}!A1:J1?valueInputOption=USER_ENTERED`,
      { values: [HEADERS] }
    );
    console.log(`시트 탭 '${sheets_tab}'에 헤더 행 삽입 완료 (기존 데이터는 Row 2부터)`);
  }
}

async function checkDuplicate(
  token: string,
  sheets_id: string,
  sheets_tab: string,
  run_id: string
): Promise<boolean> {
  try {
    const url = `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(
      sheets_tab
    )}!A:A`;
    const data = await sheetsRequest(token, "GET", url);
    const values: string[][] = data.values ?? [];
    return values.some((row) => row[0] === run_id);
  } catch {
    return false;
  }
}

export async function main(
  sheets_id: string,
  sheets_tab: string = "Reports",
  report: ReportOutput,
  run_id: string,
  dry_run: boolean = false
): Promise<{
  status: "appended" | "skipped" | "duplicate";
  updated_range?: string;
  dry_run: boolean;
}> {
  if (dry_run) {
    console.log(`[dry_run] Sheets 기록 건너뜀. sheets_id: ${sheets_id}, tab: ${sheets_tab}`);
    return { status: "skipped", dry_run: true };
  }

  const gsheets_auth = await wmill.getResource("u/admin/gsheets_oauth") as GSheetsAuth;

  await ensureSheetTab(gsheets_auth.token, sheets_id, sheets_tab);

  const isDuplicate = await checkDuplicate(
    gsheets_auth.token,
    sheets_id,
    sheets_tab,
    run_id
  );

  if (isDuplicate) {
    console.log(`중복 run_id 감지: ${run_id} — 추가 건너뜀`);
    return { status: "duplicate", dry_run: false };
  }

  const today = new Date().toISOString().slice(0, 10);
  const elapsedSeconds = Math.round(
    (Date.now() - new Date(report.metadata.generated_at).getTime()) / 1000
  );

  const row = [
    run_id,
    today,
    report.metadata.topic,
    report.title,
    report.executive_summary,
    report.key_findings.length,
    report.sources.length,
    report.metadata.model,
    "completed",
    elapsedSeconds,
  ];

  const appendUrl = `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(
    sheets_tab
  )}!A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`;

  const result = await withRetry(() =>
    sheetsRequest(gsheets_auth.token, "POST", appendUrl, { values: [row] })
  );

  console.log(`Sheets 행 추가 완료. Range: ${result.updates?.updatedRange}`);
  return {
    status: "appended",
    updated_range: result.updates?.updatedRange,
    dry_run: false,
  };
}
