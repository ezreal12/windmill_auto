import * as wmill from "windmill-client";

type GmailAuth = { token: string };

interface ReportSource {
  id: number;
  title: string;
  url: string;
  date: string | null;
}

interface ReportOutput {
  title: string;
  executive_summary: string;
  report_markdown: string;
  key_findings: Array<{
    finding: string;
    significance: "high" | "medium" | "low";
    supporting_data: string;
    sources: number[];
  }>;
  sources: ReportSource[];
  metadata: {
    topic: string;
    model: string;
    run_id: string;
    generated_at: string;
  };
}

function encodeHeader(text: string): string {
  // RFC 2047 Base64 encoded-word for headers containing non-ASCII characters.
  // 7-bit ASCII headers stay as-is to avoid unnecessary encoding.
  if (/^[\x20-\x7E]*$/.test(text)) return text;
  const base64 = Buffer.from(text, "utf-8").toString("base64");
  return `=?UTF-8?B?${base64}?=`;
}

function encodeBodyBase64(text: string): string {
  // RFC 2045: base64-encoded bodies must wrap at 76 characters per line.
  const b64 = Buffer.from(text, "utf-8").toString("base64");
  return b64.match(/.{1,76}/g)?.join("\r\n") ?? b64;
}


function markdownToHtml(md: string): string {
  return md
    .replace(/^### (.+)$/gm, "<h3>$1</h3>")
    .replace(/^## (.+)$/gm, "<h2 style=\"color:#1a73e8;margin-top:24px;\">$1</h2>")
    .replace(/^# (.+)$/gm, "<h1 style=\"color:#1a73e8;\">$1</h1>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`(.+?)`/g, "<code style=\"background:#f1f3f4;padding:2px 4px;border-radius:3px;\">$1</code>")
    .replace(/^\- (.+)$/gm, "<li style=\"margin-bottom:4px;\">$1</li>")
    .replace(/(<li.*<\/li>\n?)+/g, "<ul style=\"padding-left:20px;\">$&</ul>")
    .replace(/\n\n/g, "</p><p style=\"margin:12px 0;\">")
    .replace(/^(?!<[hul])(.+)$/gm, "<p style=\"margin:12px 0;\">$1</p>");
}

function buildEmailHtml(report: ReportOutput, run_id: string): string {
  const dateStr = new Date().toLocaleDateString("ko-KR", {
    year: "numeric",
    month: "long",
    day: "numeric",
  });

  const bodyHtml = markdownToHtml(report.report_markdown);

  const sourcesHtml = report.sources
    .map(
      (s) =>
        `<li>[${s.id}] <a href="${s.url}" style="color:#1a73e8;">${s.title}</a>${
          s.date ? ` (${s.date})` : ""
        }</li>`
    )
    .join("\n");

  return `<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${report.title}</title>
</head>
<body style="font-family:sans-serif;max-width:800px;margin:0 auto;padding:24px;color:#202124;">
  <div style="background:#1a73e8;color:#fff;padding:24px 32px;border-radius:8px 8px 0 0;">
    <h1 style="margin:0;font-size:22px;">${report.title}</h1>
    <p style="margin:8px 0 0;opacity:0.85;font-size:14px;">${dateStr} · ${report.metadata.topic}</p>
  </div>

  <div style="border:1px solid #e0e0e0;border-top:none;padding:24px 32px;border-radius:0 0 8px 8px;">
    <div style="border-left:4px solid #1a73e8;padding:12px 16px;background:#f8f9fa;margin-bottom:24px;">
      <strong style="display:block;margin-bottom:8px;color:#1a73e8;">Executive Summary</strong>
      <p style="margin:0;line-height:1.6;">${report.executive_summary}</p>
    </div>

    <div style="margin-bottom:24px;">
      ${bodyHtml}
    </div>

    <div style="margin-top:32px;">
      <h2 style="color:#1a73e8;font-size:18px;border-bottom:2px solid #e0e0e0;padding-bottom:8px;">참고 자료</h2>
      <ol style="padding-left:20px;line-height:1.8;">
        ${sourcesHtml}
      </ol>
    </div>

    <div style="margin-top:32px;padding:16px;background:#f8f9fa;border-radius:4px;font-size:12px;color:#5f6368;">
      <p style="margin:0;">모델: ${report.metadata.model} · 소스 수: ${report.sources.length} · Run ID: ${run_id}</p>
    </div>
  </div>
</body>
</html>`;
}

export async function main(
  to_email: string,
  report: ReportOutput,
  run_id: string,
  dry_run: boolean = false
): Promise<{
  status: "sent" | "skipped";
  message_id?: string;
  dry_run: boolean;
}> {
  if (dry_run) {
    console.log(`[dry_run] Gmail 전송 건너뜀. 수신자: ${to_email}, 제목: ${report.title}`);
    return { status: "skipped", dry_run: true };
  }

  const gmail_auth = await wmill.getResource("u/admin/gmail_oauth") as GmailAuth;

  const dateStr = new Date().toLocaleDateString("ko-KR");
  const subject = `[리포트] ${report.title} — ${dateStr}`;
  const htmlBody = buildEmailHtml(report, run_id);
  const textBody = report.executive_summary;

  const boundary = `boundary_${Date.now()}`;
  const mimeMessage = [
    `From: me`,
    `To: ${to_email}`,
    `Subject: ${encodeHeader(subject)}`,
    `MIME-Version: 1.0`,
    `Content-Type: multipart/alternative; boundary="${boundary}"`,
    ``,
    `--${boundary}`,
    `Content-Type: text/plain; charset="UTF-8"`,
    `Content-Transfer-Encoding: base64`,
    ``,
    encodeBodyBase64(textBody),
    ``,
    `--${boundary}`,
    `Content-Type: text/html; charset="UTF-8"`,
    `Content-Transfer-Encoding: base64`,
    ``,
    encodeBodyBase64(htmlBody),
    ``,
    `--${boundary}--`,
  ].join("\r\n");

  const encoded = Buffer.from(mimeMessage, "utf-8").toString("base64url");

  for (let attempt = 0; attempt < 3; attempt++) {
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
      console.log(`Gmail 전송 성공. Message ID: ${data.id}`);
      return { status: "sent", message_id: data.id, dry_run: false };
    }

    if ((response.status === 429 || response.status >= 500) && attempt < 2) {
      const delay = Math.min(1000 * 2 ** attempt + Math.random() * 500, 32000);
      console.warn(`Gmail 오류 ${response.status}, ${delay.toFixed(0)}ms 후 재시도 (attempt ${attempt + 1})`);
      await new Promise((r) => setTimeout(r, delay));
      continue;
    }

    const errBody = await response.json().catch(() => ({}));
    throw new Error(`Gmail 전송 실패 (${response.status}): ${JSON.stringify(errBody)}`);
  }

  throw new Error("Gmail 전송 최대 재시도 초과");
}
