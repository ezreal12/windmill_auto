# CLAUDE.md — 프로젝트 개발 지침

## ⚠️ 서버 시작 — 절대 규칙

**서버 시작은 반드시 아래 명령어 하나만 사용한다:**

```bash
python start_server.py
```

**`docker compose up -d`를 직접 실행하는 것은 절대 금지한다.**

### 이유

Google OAuth access token은 발급 후 1시간이 지나면 자동 만료된다.
`docker compose up -d`만 실행하면 만료된 토큰이 그대로 남아
Gmail 발송과 Google Sheets 쓰기가 즉시 401 인증 오류로 실패한다.

`start_server.py`는 서비스 시작 직후 OAuth 토큰을 강제 갱신하고
이후 30분마다 자동 갱신되는 Windmill 스케줄(`oauth_token_refresh_30min`)이
활성 상태인지 확인한다. 이 절차를 거치지 않으면 자동화가 정상 작동하지 않는다.

### AI 에이전트 행동 규칙

- 서버 재시작이 필요한 작업을 수행할 때, `docker compose` 명령을 단독으로 제안하거나 실행하지 않는다.
- 서버 기동 방법을 안내할 때는 항상 `python start_server.py`만 안내한다.
- 트러블슈팅 중 서버 재시작을 권고할 때도 예외 없이 `python start_server.py`를 사용한다.

---

## 코드 작성 규칙

- mockup 소스코드, 스텁 소스코드, 하드코딩된 값을 반환하거나 빈값을 반환하는 fallback 로직의 절대적인 작성 금지

## 커뮤니케이션 규칙

- 사용자에게 설명을 제공할때, 보고나 브리핑을 전달할때에만 한하여 IT 비전공자인 사용자의 편의성을 고려하여 쉽지만 자세한 설명을 할것.
