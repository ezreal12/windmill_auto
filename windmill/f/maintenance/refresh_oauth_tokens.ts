import * as wmill from "windmill-client";

export async function main(): Promise<{
  gmail_refreshed: boolean;
  gsheets_refreshed: boolean;
  refreshed_at: string;
}> {
  const clientId = await wmill.getVariable("u/admin/google_client_id");
  const clientSecret = await wmill.getVariable("u/admin/google_client_secret");
  const gmailRefreshToken = await wmill.getVariable("u/admin/gmail_refresh_token");
  const gsheetsRefreshToken = await wmill.getVariable("u/admin/gsheets_refresh_token");

  async function exchangeRefreshToken(refreshToken: string): Promise<string> {
    const resp = await fetch("https://oauth2.googleapis.com/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        client_id: clientId,
        client_secret: clientSecret,
        refresh_token: refreshToken,
        grant_type: "refresh_token",
      }).toString(),
      signal: AbortSignal.timeout(20000),
    });
    if (!resp.ok) {
      const errText = await resp.text();
      throw new Error(`OAuth 토큰 갱신 실패 (${resp.status}): ${errText}`);
    }
    const data = await resp.json();
    return data.access_token as string;
  }

  const [gmailToken, gsheetsToken] = await Promise.all([
    exchangeRefreshToken(gmailRefreshToken),
    exchangeRefreshToken(gsheetsRefreshToken),
  ]);

  // Windmill 내부 REST API로 리소스 직접 업데이트 (wmill.setResource 대신)
  const baseUrl = process.env["BASE_INTERNAL_URL"] ?? "http://windmill_server:8000";
  const wmToken = process.env["WM_TOKEN"] ?? "";
  const workspace = process.env["WM_WORKSPACE"] ?? "admins";

  async function updateResource(path: string, value: Record<string, unknown>): Promise<void> {
    const encoded = path.split("/").map(encodeURIComponent).join("%2F");
    const resp = await fetch(`${baseUrl}/api/w/${workspace}/resources/update/${encoded}`, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${wmToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ value }),
      signal: AbortSignal.timeout(15000),
    });
    if (!resp.ok) {
      throw new Error(`리소스 업데이트 실패 (${path}): ${resp.status} ${await resp.text()}`);
    }
  }

  await Promise.all([
    updateResource("u/admin/gmail_oauth", {
      token: gmailToken,
      refresh_token: gmailRefreshToken,
      client_id: clientId,
      client_secret: clientSecret,
    }),
    updateResource("u/admin/gsheets_oauth", {
      token: gsheetsToken,
      refresh_token: gsheetsRefreshToken,
      client_id: clientId,
      client_secret: clientSecret,
    }),
  ]);

  const refreshedAt = new Date().toISOString();
  console.log(`[OAuth 자동 갱신 완료] ${refreshedAt}`);
  console.log(`  gmail:   ${gmailToken.slice(0, 20)}...`);
  console.log(`  gsheets: ${gsheetsToken.slice(0, 20)}...`);

  return {
    gmail_refreshed: true,
    gsheets_refreshed: true,
    refreshed_at: refreshedAt,
  };
}
