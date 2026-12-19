import * as wmill from "windmill-client";

type GmailAuth = { token: string };

function buildErrorEmailHtml(
  step_path: string,
  error_message: string,
  job_id: string,
  workspace_id: string
): string {
  const dateStr = new Date().toLocaleDateString("ko-KR", {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
  const timeStr = new Date().toLocaleTimeString("ko-KR");

  return `<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <title>파이프라인 오류 알림</title>
</head>
<body style="font-family:sans-serif;max-width:700px;margin:0 auto;padding:24px;color:#202124;">
  <div style="background:#d93025;color:#fff;padding:20px 28px;border-radius:8px 8px 0 0;">
    <h1 style="margin:0;font-size:20px;">파이프라인 오류 알림</h1>
    <p style="margin:6px 0 0;opacity:0.85;font-size:13px;">${dateStr} ${timeStr}</p>
  </div>

  <div style="border:1px solid #e0e0e0;border-top:none;padding:24px 28px;border-radius:0 0 8px 8px;">
    <p style="margin:0 0 20px;color:#5f6368;">Research Pipeline에서 오류가 발생했습니다. 아래 세부 정보를 확인하세요.</p>

    <table style="width:100%;border-collapse:collapse;font-size:14px;">
      <tbody>
        <tr style="background:#fce8e6;">
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-weight:bold;width:140px;color:#d93025;">실패 스텝</td>
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-family:monospace;">${step_path}</td>
        </tr>
        <tr>
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-weight:bold;background:#f8f9fa;">오류 메시지</td>
          <td style="padding:10px 14px;border:1px solid #e0e0e0;color:#d93025;word-break:break-all;">${error_message}</td>
        </tr>
        <tr style="background:#f8f9fa;">
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-weight:bold;">Job ID</td>
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-family:monospace;">${job_id}</td>
        </tr>
        <tr>
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-weight:bold;background:#f8f9fa;">Workspace</td>
          <td style="padding:10px 14px;border:1px solid #e0e0e0;font-family:monospace;">${workspace_id}</td>
        </tr>
      </tbody>
    </table>

    <div style="margin-top:24px;padding:12px 16px;background:#f8f9fa;border-radius:4px;font-size:12px;color:#5f6368;">
      <p style="margin:0;">이 메시지는 Windmill Research Pipeline Error Handler가 자동 발송했습니다.</p>
    </div>
  </div>
</body>
</html>`;
}

function buildMimeMessage(
  to_email: string,
  subject: string,
  textBody: string,
  htmlBody: string
): string {
  const boundary = `boundary_err_${Date.now()}`;
  return [
    `From: me`,
    `To: ${to_email}`,
    `Subject: ${subject}`,
    `MIME-Version: 1.0`,
    `Content-Type: multipart/alternative; boundary="${boundary}"`,
    ``,
    `--${boundary}`,
    `Content-Type: text/plain; charset="UTF-8"`,
    `Content-Transfer-Encoding: 7bit`,
    ``,
    textBody,
    ``,
    `--${boundary}`,
    `Content-Type: text/html; charset="UTF-8"`,
    `Content-Transfer-Encoding: 7bit`,
    ``,
    htmlBody,
    ``,
    `--${boundary}--`,
  ].join("\r\n");
}

export async function main(
  gmail_auth: GmailAuth,
  step_path: string,
  error_message: string,
  job_id: string,
  is_flow: boolean,
  workspace_id: string
): Promise<{ notified: boolean; error_logged: boolean }> {
  let notified = false;
  let error_logged = false;

  // 1. 관리자 이메일 및 Sheets ID 조회
  const adminEmail = await wmill.getVariable("u/admin/report_recipient");
  const sheetsId = await wmill.getVariable("u/admin/sheets_id");

  // 2. 에러 알림 이메일 전송
  try {
    const dateStr = new Date().toLocaleDateString("ko-KR");
    const subject = `[파이프라인 오류] ${step_path} — ${dateStr}`;
    const htmlBody = buildErrorEmailHtml(step_path, error_message, job_id, workspace_id);
    const textBody = `파이프라인 오류 발생\n\n실패 스텝: ${step_path}\n오류 메시지: ${error_message}\nJob ID: ${job_id}\nWorkspace: ${workspace_id}`;

    const mimeMessage = buildMimeMessage(adminEmail, subject, textBody, htmlBody);
    const encoded = btoa(unescape(encodeURIComponent(mimeMessage)))
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");

    const response = await fetch(
      "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${gmail_auth.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ raw: encoded }),
        signal: AbortSignal.timeout(30000),
      }
    );

    if (response.ok) {
      const data = await response.json();
      console.log(`에러 알림 이메일 전송 성공. Message ID: ${data.id}`);
      notified = true;
    } else {
      const errBody = await response.json().catch(() => ({}));
      console.error(`에러 알림 이메일 전송 실패 (${response.status}): ${JSON.stringify(errBody)}`);
    }
  } catch (err: any) {
    console.error(`에러 알림 이메일 전송 중 예외 발생: ${err?.message ?? String(err)}`);
  }

  // 3. Sheets Errors 탭에 에러 로그 기록
  try {
    const gsheetsResource = await wmill.getResource("u/admin/gsheets_oauth") as { token: string };

    const row = [
      new Date().toISOString(),
      "(unknown)",
      step_path,
      error_message,
      job_id,
    ];

    const appendUrl = `https://sheets.googleapis.com/v4/spreadsheets/${sheetsId}/values/Errors!A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`;

    const response = await fetch(appendUrl, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${gsheetsResource.token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ values: [row] }),
      signal: AbortSignal.timeout(30000),
    });

    if (response.ok) {
      const data = await response.json();
      console.log(`Sheets 에러 로그 기록 완료. Range: ${data.updates?.updatedRange}`);
      error_logged = true;
    } else {
      const errBody = await response.json().catch(() => ({}));
      console.error(`Sheets 에러 로그 기록 실패 (${response.status}): ${JSON.stringify(errBody)}`);
    }
  } catch (err: any) {
    console.error(`Sheets 에러 로그 기록 중 예외 발생: ${err?.message ?? String(err)}`);
  }

  return { notified, error_logged };
}
