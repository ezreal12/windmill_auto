# Gmail API + Google Sheets API 완전 통합 가이드

## 1. Google Cloud 프로젝트 설정 (공통)

### 단계별 설정

1. **Google Cloud 프로젝트 생성**
   - https://console.cloud.google.com → 새 프로젝트 → 이름 지정

2. **API 활성화**
```bash
gcloud config set project YOUR_PROJECT_ID
gcloud services enable gmail.googleapis.com sheets.googleapis.com drive.googleapis.com
```

3. **인증 방식 선택** (아래 비교 참조)

---

## 2. 서비스 계정 vs. OAuth2 비교

| 요소 | 서비스 계정 | OAuth2 사용자 동의 |
|---|---|---|
| 사용 사례 | 서버-to-서버 자동화 | 특정 사용자 대신 실행 |
| Google Workspace | DWD로 사용자 임퍼서네이션 가능 | 불필요 |
| 개인 Gmail | 불가 (DWD는 Workspace 필요) | 필수 |
| 토큰 만료 | 없음 (JWT 사용) | 리프레시 토큰 만료 위험 |
| Windmill 자동화 | **추천** — 비대화형, 무인 실행 | 최초 수동 인증 필요 |

**Windmill 자동화 추천:** Google Workspace 도메인에서는 **서비스 계정 + DWD(도메인 위임)**. 개인 Gmail에는 OAuth2.

---

## 3. Gmail API

### 필요 스코프 (최소 권한)
| 스코프 | 허용 범위 |
|---|---|
| `gmail.send` | 전송만 (보고서 발송에 권장) |
| `gmail.compose` | 초안 생성 + 전송 |
| `gmail.modify` | 읽기, 전송, 라벨 수정 |

자동화 보고서 전송: **`gmail.send` 스코프만 사용**.

### Gmail API 메시지 구조
- `users.messages.send`는 RFC-2822 MIME 메시지를 Base64Url 인코딩 필요
- Base64Url = 표준 Base64 후 `+` → `-`, `/` → `_`, 후행 `=` 제거

### TypeScript - 서비스 계정 (DWD)

```typescript
// npm install googleapis nodemailer
import fs from 'fs';
import { google } from 'googleapis';
import MailComposer from 'nodemailer/lib/mail-composer';

const SCOPES = ['https://www.googleapis.com/auth/gmail.send'];

async function getAuthClient(userEmail: string) {
  const key = JSON.parse(fs.readFileSync('./service-account.json', 'utf8'));
  const jwtClient = new google.auth.JWT({
    email: key.client_email,
    key: key.private_key,
    scopes: SCOPES,
    subject: userEmail,  // Workspace 사용자 임퍼서네이션 (DWD 필요)
  });
  await jwtClient.authorize();
  return jwtClient;
}

async function buildRawMessage(params: {
  from: string; to: string; subject: string; html: string;
  attachments?: { filename: string; content: Buffer; contentType: string }[];
}): Promise<string> {
  const mail = new MailComposer({
    from: params.from,
    to: params.to,
    subject: params.subject,
    html: params.html,
    text: params.html.replace(/<[^>]+>/g, ''),
    attachments: params.attachments ?? [],
  });
  const message = await mail.compile().build();
  return Buffer.from(message)
    .toString('base64')
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

async function sendEmail(senderEmail: string, recipientEmail: string, subject: string, html: string) {
  const auth = await getAuthClient(senderEmail);
  const gmail = google.gmail({ version: 'v1', auth });

  const raw = await buildRawMessage({ from: senderEmail, to: recipientEmail, subject, html });

  // 재시도 로직 포함
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      await gmail.users.messages.send({ userId: 'me', requestBody: { raw } });
      return;
    } catch (err: any) {
      const status = err?.response?.status;
      if ((status === 429 || status >= 500) && attempt < 2) {
        const delay = Math.min(1000 * 2 ** attempt + Math.random() * 1000, 32000);
        await new Promise(r => setTimeout(r, delay));
      } else throw err;
    }
  }
}
```

### Python - 서비스 계정 (DWD)

```python
# pip install google-api-python-client google-auth google-auth-httplib2
import base64, json, time, random
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ['https://www.googleapis.com/auth/gmail.send']

def get_gmail_service(impersonate_user: str):
    creds = service_account.Credentials.from_service_account_file(
        './service-account.json', scopes=SCOPES
    ).with_subject(impersonate_user)  # DWD 필요
    return build('gmail', 'v1', credentials=creds)

def send_email_with_retry(sender: str, to: str, subject: str, html_body: str, max_retries: int = 3):
    service = get_gmail_service(sender)
    
    msg = MIMEMultipart('alternative')
    msg['From'] = sender
    msg['To'] = to
    msg['Subject'] = subject
    msg.attach(MIMEText(html_body, 'plain'))
    msg.attach(MIMEText(html_body, 'html'))
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode('utf-8').rstrip('=')
    
    for attempt in range(max_retries):
        try:
            result = service.users().messages().send(
                userId='me', body={'raw': raw}
            ).execute()
            return {'status': 'sent', 'message_id': result['id']}
        except HttpError as e:
            status = e.resp.status
            if status in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                delay = min(1 * (2 ** attempt) + random.uniform(0, 1), 32)
                time.sleep(delay)
            elif status == 403:
                raise RuntimeError("권한 거부 — Admin Console에서 DWD 스코프 확인")
            else:
                raise

# HTML 이메일 예시
html_body = """
<html><body style="font-family:Arial,sans-serif;">
  <h2 style="color:#2E7D32;">자동화 리포트 - 2026-05-19</h2>
  <table style="border-collapse:collapse;width:100%">
    <tr style="background:#2E7D32;color:white">
      <th style="padding:8px">항목</th><th style="padding:8px">값</th>
    </tr>
    <tr><td style="padding:8px;border:1px solid #ddd">매출</td><td style="padding:8px;border:1px solid #ddd">$10,500</td></tr>
  </table>
</body></html>
"""

send_email_with_retry(
    sender='reports@yourdomain.com',
    to='recipient@example.com',
    subject='자동화 리포트',
    html_body=html_body
)
```

---

## 4. Google Sheets API

### 필요 스코프
| 스코프 | 접근 수준 |
|---|---|
| `spreadsheets` | 읽기 + 쓰기 |
| `spreadsheets.readonly` | 읽기만 |
| `drive.file` | 앱이 만든 파일만 접근 |

**주의:** 서비스 계정은 스프레드시트에 자동 접근 불가. 서비스 계정의 `client_email`을 시트에 공유하거나 DWD 사용 필요.

### 속도 제한
- 프로젝트당 300 요청/분
- 사용자당 60 요청/분
- 429 에러 시 지수 백오프 재시도

### 주요 API 메서드
| 작업 | API 메서드 |
|---|---|
| 범위 읽기 | `values.get` |
| 다중 범위 읽기 | `values.batchGet` |
| 값 쓰기/업데이트 | `values.update` |
| 행 추가 (마지막에) | `values.append` |
| 구조/서식 일괄 변경 | `spreadsheets.batchUpdate` |
| 스프레드시트 생성 | `spreadsheets.create` |
| 시트(탭) 추가 | `batchUpdate` + `addSheet` |

### TypeScript - Google Sheets (서비스 계정)

```typescript
// npm install googleapis google-auth-library
import { google } from 'googleapis';
import { JWT } from 'google-auth-library';
import fs from 'fs';

const SCOPES = ['https://www.googleapis.com/auth/spreadsheets'];
const SPREADSHEET_ID = 'YOUR_SPREADSHEET_ID';

function getSheetsClient() {
  const key = JSON.parse(fs.readFileSync('./service-account.json', 'utf8'));
  const auth = new JWT({
    email: key.client_email,
    key: key.private_key,
    scopes: SCOPES,
  });
  return google.sheets({ version: 'v4', auth });
}

// 재시도 유틸리티
async function withRetry<T>(fn: () => Promise<T>, maxRetries = 4): Promise<T> {
  for (let attempt = 0; attempt < maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err: any) {
      const status = err?.response?.status;
      if ((status === 429 || status >= 500) && attempt < maxRetries - 1) {
        const delay = Math.min(1000 * 2 ** attempt + Math.random() * 500, 64000);
        await new Promise(r => setTimeout(r, delay));
      } else throw err;
    }
  }
  throw new Error('Max retries exceeded');
}

async function sheetsOperations() {
  const sheets = getSheetsClient();

  // 1. 값 읽기
  const readResult = await withRetry(() =>
    sheets.spreadsheets.values.get({
      spreadsheetId: SPREADSHEET_ID,
      range: 'Sheet1!A1:D10',
    })
  );
  console.log('값:', readResult.data.values);

  // 2. 헤더 쓰기
  await withRetry(() =>
    sheets.spreadsheets.values.update({
      spreadsheetId: SPREADSHEET_ID,
      range: 'Sheet1!A1',
      valueInputOption: 'USER_ENTERED',
      requestBody: {
        values: [['날짜', '주제', '요약', '상태', 'run_id']],
      },
    })
  );

  // 3. 행 추가 (마지막 행 아래)
  await withRetry(() =>
    sheets.spreadsheets.values.append({
      spreadsheetId: SPREADSHEET_ID,
      range: 'Sheet1!A1',
      valueInputOption: 'USER_ENTERED',
      insertDataOption: 'INSERT_ROWS',
      requestBody: {
        values: [
          ['2026-05-19', 'AI 트렌드', '요약 내용...', '완료', 'run_abc123'],
        ],
      },
    })
  );

  // 4. 헤더 행 서식 지정 (굵게 + 녹색 배경) - batchUpdate
  await withRetry(() =>
    sheets.spreadsheets.batchUpdate({
      spreadsheetId: SPREADSHEET_ID,
      requestBody: {
        requests: [
          {
            repeatCell: {
              range: {
                sheetId: 0,
                startRowIndex: 0,
                endRowIndex: 1,
                startColumnIndex: 0,
                endColumnIndex: 5,
              },
              cell: {
                userEnteredFormat: {
                  textFormat: { bold: true, foregroundColor: { red: 1, green: 1, blue: 1 } },
                  backgroundColor: { red: 0.13, green: 0.55, blue: 0.13 },
                  horizontalAlignment: 'CENTER',
                },
              },
              fields: 'userEnteredFormat(textFormat,backgroundColor,horizontalAlignment)',
            },
          },
        ],
      },
    })
  );
}
```

### Python - Google Sheets (서비스 계정)

```python
import time, random, json
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ['https://www.googleapis.com/auth/spreadsheets']
SPREADSHEET_ID = 'YOUR_SPREADSHEET_ID'

def get_sheets_service():
    creds = service_account.Credentials.from_service_account_file(
        './service-account.json', scopes=SCOPES
    )
    return build('sheets', 'v4', credentials=creds)

def with_retry(fn, max_retries=4):
    for attempt in range(max_retries):
        try:
            return fn()
        except HttpError as e:
            status = e.resp.status
            if status in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                delay = min(1 * (2 ** attempt) + random.uniform(0, 0.5), 64)
                time.sleep(delay)
            else:
                raise
    raise RuntimeError("Max retries exceeded")

def append_report_row(spreadsheet_id: str, row_data: list):
    service = get_sheets_service()
    with_retry(lambda: service.spreadsheets().values().append(
        spreadsheetId=spreadsheet_id,
        range='Reports!A1',
        valueInputOption='USER_ENTERED',
        insertDataOption='INSERT_ROWS',
        body={'values': [row_data]}
    ).execute())

def setup_header_row(spreadsheet_id: str, headers: list):
    service = get_sheets_service()
    # 헤더 값 쓰기
    with_retry(lambda: service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range='Reports!A1',
        valueInputOption='USER_ENTERED',
        body={'values': [headers]}
    ).execute())
    # 헤더 서식 지정
    with_retry(lambda: service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={'requests': [{
            'repeatCell': {
                'range': {'sheetId': 0, 'startRowIndex': 0, 'endRowIndex': 1,
                          'startColumnIndex': 0, 'endColumnIndex': len(headers)},
                'cell': {
                    'userEnteredFormat': {
                        'textFormat': {'bold': True, 'foregroundColor': {'red': 1.0, 'green': 1.0, 'blue': 1.0}},
                        'backgroundColor': {'red': 0.13, 'green': 0.55, 'blue': 0.13},
                        'horizontalAlignment': 'CENTER',
                    }
                },
                'fields': 'userEnteredFormat(textFormat,backgroundColor,horizontalAlignment)'
            }
        }]}
    ).execute())

# 사용 예시
setup_header_row(SPREADSHEET_ID, ['날짜', '주제', '요약', '소스 수', '모델', '상태', 'run_id'])
append_report_row(SPREADSHEET_ID, ['2026-05-19', 'AI 트렌드', '요약...', 15, 'claude-sonnet-4', '완료', 'run_abc'])
```

---

## 5. Windmill 통합

### OAuth 리소스 (권장 - Windmill 내장)

Windmill은 Gmail(`gmail`)과 Google Sheets(`gsheet`) 내장 OAuth 커넥터 제공.

**설정:**
1. Windmill Instance Settings → Resources → Add OAuth → `gmail` 또는 `gsheet` 선택
2. Google Cloud OAuth Client ID + Secret 입력
3. Windmill이 OAuth 리다이렉트 처리 및 토큰 자동 리소스 저장

**사용 (TypeScript):**
```typescript
type Gsheets = { token: string };

export async function main(
  gsheets_auth: Gsheets,  // Windmill UI에서 리소스 선택기 표시
  spreadsheet_id: string,
  report_date: string,
  summary: string,
  run_id: string
) {
  const url = `https://sheets.googleapis.com/v4/spreadsheets/${spreadsheet_id}/values/Reports!A1:append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS`;
  
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${gsheets_auth.token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      values: [[report_date, summary, run_id]],
    }),
  });
  
  return response.json();
}
```

### 서비스 계정 JSON을 Windmill Secret으로 저장

```python
import wmill
import json

def main(spreadsheet_id: str, row_data: list):
    # Windmill 시크릿에서 SA 키 조회
    sa_json = wmill.get_variable("u/admin/google_sa_key")
    key_data = json.loads(sa_json)
    
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    
    creds = service_account.Credentials.from_service_account_info(
        key_data,
        scopes=['https://www.googleapis.com/auth/spreadsheets']
    )
    service = build('sheets', 'v4', credentials=creds)
    service.spreadsheets().values().append(
        spreadsheetId=spreadsheet_id,
        range='Reports!A1',
        valueInputOption='USER_ENTERED',
        insertDataOption='INSERT_ROWS',
        body={'values': [row_data]}
    ).execute()
```

---

## 6. 보안 권장사항

### 자격증명 저장 우선순위
1. **Windmill Enterprise + 외부 백엔드** (HashiCorp Vault / AWS Secrets Manager)
2. **Google Cloud Secret Manager** — 버전 관리, IAM 제어, 감사 로그
3. **Windmill 워크스페이스 시크릿** — 워크스페이스 키로 암호화
4. **절대 금지:** 소스 코드 하드코딩, git 커밋, 평문 환경변수

### 최소 권한 스코프
- Gmail 전송만: `gmail.send`
- Sheets 읽기+쓰기: `spreadsheets`
- `mail.google.com` 또는 `drive` 스코프 사용 금지 (필수인 경우에만)

### DWD 설정 체크리스트
- [ ] Cloud Console에서 서비스 계정 DWD 활성화
- [ ] Admin Console → Security → API Controls → 도메인 위임에 클라이언트 ID 등록
- [ ] 필요한 스코프만 쉼표 구분으로 등록
- [ ] 코드에서 `.with_subject(user_email)` 지정
- [ ] DWD 적용까지 최대 24시간 대기

---

## 7. 에러 처리 코드 참조

### Gmail 에러 코드
| 코드 | 의미 | 조치 |
|---|---|---|
| 400 | 잘못된 요청 | MIME 메시지 구조 확인 |
| 401 | 인증 실패 | 서비스 계정 키/OAuth 토큰 확인 |
| 403 | 권한 없음 | DWD 스코프 또는 OAuth 동의 확인 |
| 429 | 속도 제한 | 지수 백오프 재시도 |
| 500-504 | 서버 오류 | 재시도 |

### Sheets 에러 코드
| 코드 | 의미 | 조치 |
|---|---|---|
| 400 | 잘못된 범위/요청 | 범위 문자열 확인 |
| 403 | 시트 접근 거부 | SA 이메일을 시트에 공유 |
| 429 | 속도 제한 | 지수 백오프, 요청 수 줄이기 |

---

## 공식 리소스

- Gmail API 스코프: https://developers.google.com/workspace/gmail/api/auth/scopes
- Gmail API 전송 가이드: https://developers.google.com/workspace/gmail/api/guides/sending
- Sheets API values.append: https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/append
- Sheets API batchUpdate: https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/batchUpdate
- Sheets API 속도 제한: https://developers.google.com/workspace/sheets/api/limits
- Sheets Python 퀵스타트: https://developers.google.com/workspace/sheets/api/quickstart/python
- 서비스 계정 + DWD: https://developers.google.com/identity/protocols/oauth2/service-account
- Windmill OAuth 설정: https://windmill.dev/docs/misc/setup_oauth
