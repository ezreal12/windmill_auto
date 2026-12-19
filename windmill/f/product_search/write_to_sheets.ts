import * as wmill from "windmill-client";

interface NaverShoppingItem {
  rank: number;
  title: string;
  image: string;
  lprice: number;
  mallName: string;
  brand: string;
  link: string;
  productId: string;
}

type GSheetsAuth = { token: string };

const HEADERS = ["순위", "상품명", "썸네일", "최저가(원)", "판매처", "브랜드", "상품URL", "검색일"];

function normalizeTabName(keyword: string): string {
  const sanitized = keyword.replace(/[!*?\[\]:\/\\]/g, "_").slice(0, 100);
  if (!sanitized.trim()) {
    const d = new Date();
    return `search_${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
  }
  return sanitized;
}

async function sheetsRequest(token: string, method: string, url: string, body?: object): Promise<any> {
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
    const errBody = await response.json().catch(() => ({}));
    const e: any = new Error(`Sheets 오류 ${response.status}: ${JSON.stringify(errBody)}`);
    e.status = response.status;
    throw e;
  }
  return response.json();
}

async function withRetry<T>(fn: () => Promise<T>, maxRetries = 3): Promise<T> {
  for (let attempt = 0; attempt < maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err: any) {
      const status = err?.status ?? 0;
      if ((status === 429 || status >= 500) && attempt < maxRetries - 1) {
        await new Promise(r => setTimeout(r, Math.min(1000 * 2 ** attempt + Math.random() * 500, 32000)));
      } else {
        throw err;
      }
    }
  }
  throw new Error("최대 재시도 초과");
}

async function ensureSheetTab(token: string, sheets_id: string, tab_name: string): Promise<number> {
  const info = await sheetsRequest(token, "GET",
    `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}?fields=sheets.properties`);
  const sheets = info.sheets as Array<{ properties: { title: string; sheetId: number } }>;
  const match = sheets?.find(s => s.properties?.title === tab_name);

  if (!match) {
    const res = await sheetsRequest(token, "POST",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}:batchUpdate`,
      { requests: [{ addSheet: { properties: { title: tab_name } } }] });
    const newSheetId: number = res.replies?.[0]?.addSheet?.properties?.sheetId ?? 0;
    await sheetsRequest(token, "PUT",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(tab_name)}!A1:H1?valueInputOption=USER_ENTERED`,
      { values: [HEADERS] });
    return newSheetId;
  }

  const sheetId = match.properties.sheetId;
  const firstRow = await sheetsRequest(token, "GET",
    `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(tab_name)}!A1`);
  const a1 = firstRow.values?.[0]?.[0];
  if (a1 !== "순위") {
    await sheetsRequest(token, "POST",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}:batchUpdate`,
      { requests: [{ insertDimension: { range: { sheetId, dimension: "ROWS", startIndex: 0, endIndex: 1 }, inheritFromBefore: false } }] });
    await sheetsRequest(token, "PUT",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(tab_name)}!A1:H1?valueInputOption=USER_ENTERED`,
      { values: [HEADERS] });
  }
  return sheetId;
}

export async function main(
  keyword: string,
  products: NaverShoppingItem[],
  sheets_id: string,
  dry_run: boolean = false
): Promise<{ status: "appended" | "skipped"; written_rows: number; dry_run: boolean; tab_name: string }> {
  const tab_name = normalizeTabName(keyword);

  if (dry_run) {
    console.log(`[dry_run] Sheets 기록 건너뜀. sheets_id: ${sheets_id}, tab: ${tab_name}, items: ${products.length}`);
    return { status: "skipped", written_rows: 0, dry_run: true, tab_name };
  }

  const gsheets_auth = await wmill.getResource("u/admin/gsheets_oauth") as GSheetsAuth;
  const token = gsheets_auth.token;

  const sheetId = await ensureSheetTab(token, sheets_id, tab_name);

  const today = new Date().toISOString().slice(0, 10);
  const rows = products.map(item => [
    item.rank,
    item.title,
    item.image ? `=IMAGE("${item.image}")` : "",
    item.lprice,
    item.mallName,
    item.brand,
    item.link,
    today,
  ]);

  const appendUrl = `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}/values/${encodeURIComponent(tab_name)}!A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`;
  await withRetry(() => sheetsRequest(token, "POST", appendUrl, { values: rows }));

  try {
    await sheetsRequest(token, "POST",
      `https://sheets.googleapis.com/v4/spreadsheets/${sheets_id}:batchUpdate`,
      {
        requests: [{
          updateDimensionProperties: {
            range: { sheetId, dimension: "ROWS", startIndex: 1, endIndex: 1 + products.length },
            properties: { pixelSize: 100 },
            fields: "pixelSize",
          }
        }]
      });
  } catch (e) {
    console.warn("행 높이 설정 실패 (무시):", e);
  }

  return { status: "appended", written_rows: products.length, dry_run: false, tab_name };
}
