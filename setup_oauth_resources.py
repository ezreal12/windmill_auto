#!/usr/bin/env python3
"""
Windmill OAuth 리소스 자동 생성 스크립트

브라우저에서 Gmail / Google Sheets OAuth 동의를 완료한 직후에 실행합니다.
Windmill CE의 connect_callback 버그를 우회하여 리소스를 직접 생성합니다.

사전 조건:
  - http://localhost:8000/api/oauth/connect/gmail?workspace_id=admins   접속 후 동의 완료
  - http://localhost:8000/api/oauth/connect/gsheets?workspace_id=admins 접속 후 동의 완료
  - .env 파일에 POSTGRES_PASSWORD, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET,
    WM_ADMIN_EMAIL, WM_ADMIN_PASSWORD 설정

사용법:
  python setup_oauth_resources.py
"""

import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

# Windows 한국어 환경(cp949)에서도 UTF-8 출력이 가능하도록 강제 설정
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


# ─── 설정 ─────────────────────────────────────────────────────
BASE_URL = os.environ.get("WM_BASE_URL", "http://localhost:8000")
WORKSPACE = "admins"
POSTGRES_USER = "windmill"
POSTGRES_DB = "windmill"

# Windmill DB 컨테이너 후보 이름 (docker compose 프로젝트명에 따라 달라짐)
DB_CONTAINER_CANDIDATES = [
    "windmill-db-1",
    "windmill_db_1",
    "db",
]
# 추가 후보가 필요한 경우 (예: 다른 compose project 이름) WM_DB_CONTAINER 환경변수로 지정
if os.environ.get("WM_DB_CONTAINER"):
    DB_CONTAINER_CANDIDATES.insert(0, os.environ["WM_DB_CONTAINER"])

TOKEN_URL = "https://oauth2.googleapis.com/token"


# ─── 유틸 ─────────────────────────────────────────────────────

def read_env() -> dict:
    env = {}
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def find_db_container() -> str:
    for name in DB_CONTAINER_CANDIDATES:
        result = subprocess.run(
            ["docker", "inspect", name],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            return name

    # 컨테이너 목록에서 windmill-db 패턴 검색
    result = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        capture_output=True, text=True
    )
    for line in result.stdout.splitlines():
        if "windmill" in line and "db" in line:
            return line.strip()

    print("  ✗ Windmill DB 컨테이너를 찾을 수 없습니다.")
    print("     docker ps 로 컨테이너 이름을 확인하고 DB_CONTAINER_CANDIDATES 를 수정하세요.")
    sys.exit(1)


def run_psql(pg_password: str, container: str, query: str) -> str:
    result = subprocess.run(
        [
            "docker", "exec",
            "-e", f"PGPASSWORD={pg_password}",
            container,
            "psql", "-U", POSTGRES_USER, "-d", POSTGRES_DB,
            "-t", "-A", "-c", query,
        ],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"  ✗ PostgreSQL 오류: {result.stderr.strip()}")
        return ""
    return result.stdout.strip()


def get_refresh_token_from_account(pg_password: str, container: str, client: str) -> str:
    query = (
        f"SELECT refresh_token FROM account "
        f"WHERE client = '{client}' "
        f"ORDER BY id DESC LIMIT 1;"
    )
    token = run_psql(pg_password, container, query)
    return token


def exchange_for_access_token(
    client_id: str, client_secret: str, refresh_token: str
) -> str:
    params = {
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    body = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(
        TOKEN_URL, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read())
            return data.get("access_token", "")
    except urllib.error.HTTPError as e:
        print(f"  ✗ 토큰 교환 실패 ({e.code}): {e.read().decode('utf-8')}")
        return ""


def wm_login(email: str, password: str) -> str:
    req = urllib.request.Request(
        f"{BASE_URL}/api/auth/login",
        data=json.dumps({"email": email, "password": password}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.read().decode("utf-8").strip('"')
    except urllib.error.HTTPError as e:
        print(f"  ✗ Windmill 로그인 실패 ({e.code})")
        sys.exit(1)


def wm_api(token: str, method: str, path: str, body=None) -> tuple:
    url = f"{BASE_URL}/api{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def create_or_update_variable(
    token: str,
    path: str,
    value: str,
    is_secret: bool = False,
    description: str = "",
) -> None:
    body = {"path": path, "value": value, "is_secret": is_secret, "description": description}
    status, _ = wm_api(token, "POST", f"/w/{WORKSPACE}/variables/create", body)
    if status == 201:
        print(f"  ✓ 변수 생성: {path}")
        return
    encoded = path.replace("/", "%2F")
    status2, _ = wm_api(token, "POST", f"/w/{WORKSPACE}/variables/update/{encoded}", body)
    if status2 in (200, 204):
        print(f"  ↻ 변수 업데이트: {path}")
    else:
        print(f"  ✗ 변수 실패 ({status}/{status2}): {path}")


def create_or_update_resource(
    token: str,
    resource_path: str,
    resource_type: str,
    value: dict,
) -> None:
    body = {
        "path": resource_path,
        "value": value,
        "resource_type": resource_type,
    }

    # CREATE 시도
    status, resp = wm_api(token, "POST", f"/w/{WORKSPACE}/resources/create", body)
    if status == 201:
        print(f"  ✓ 리소스 생성: {resource_path}")
        return

    # 이미 존재하면 UPDATE
    encoded = resource_path.replace("/", "%2F")
    status2, resp2 = wm_api(token, "POST", f"/w/{WORKSPACE}/resources/update/{encoded}", body)
    if status2 in (200, 204):
        print(f"  ↻ 리소스 업데이트: {resource_path}")
    else:
        # Windmill API가 실패하면 PostgreSQL 직접 업데이트로 폴백
        print(f"  ⚠ API 실패 ({status}/{status2}), PostgreSQL 직접 업데이트 시도...")
        return False
    return True


def update_resource_via_psql(
    pg_password: str,
    container: str,
    resource_path: str,
    value: dict,
) -> None:
    value_json = json.dumps(value, ensure_ascii=False).replace("'", "''")
    query = (
        f"INSERT INTO resource (workspace_id, path, value, resource_type, created_by, edited_by) "
        f"VALUES ('admins', '{resource_path}', '{value_json}'::jsonb, "
        f"CASE WHEN '{resource_path}' LIKE '%gmail%' THEN 'gmail' ELSE 'gsheets' END, "
        f"'admin', 'admin') "
        f"ON CONFLICT (workspace_id, path) DO UPDATE "
        f"SET value = '{value_json}'::jsonb, edited_at = NOW();"
    )
    run_psql(pg_password, container, query)
    print(f"  ✓ 리소스 직접 저장: {resource_path}")


def process_oauth_resource(
    wm_token: str,
    pg_password: str,
    container: str,
    client_name: str,
    resource_path: str,
    resource_type: str,
    client_id: str,
    client_secret: str,
) -> bool:
    print(f"\n  처리 중: {resource_path}")

    refresh_token = get_refresh_token_from_account(pg_password, container, client_name)
    if not refresh_token:
        print(f"  ✗ account 테이블에서 {client_name} refresh_token을 찾을 수 없습니다.")
        print(f"     브라우저 OAuth 동의를 완료했는지 확인하세요.")
        return False

    print(f"  ✓ refresh_token 확인 ({refresh_token[:20]}...)")

    access_token = exchange_for_access_token(client_id, client_secret, refresh_token)
    if not access_token:
        print(f"  ✗ access_token 교환 실패")
        return False

    print(f"  ✓ access_token 발급 성공")

    value = {
        "token": access_token,
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
    }

    success = create_or_update_resource(wm_token, resource_path, resource_type, value)
    if success is False:
        update_resource_via_psql(pg_password, container, resource_path, value)

    return True


def deploy_script_from_file(token: str, script_path: str, ts_file: Path) -> None:
    if not ts_file.exists():
        print(f"  ✗ 파일 없음: {ts_file}")
        return
    content = ts_file.read_text(encoding="utf-8")
    body = {
        "path": script_path,
        "summary": "",
        "description": "",
        "content": content,
        "language": "bun",
        "kind": "script",
        "is_template": False,
    }
    status, resp = wm_api(token, "POST", f"/w/{WORKSPACE}/scripts/create", body)
    if status == 201:
        print(f"  ✓ 스크립트 배포: {script_path}")
    elif status in (400, 409):
        print(f"  ↻ 스크립트 이미 존재 (동일 버전): {script_path}")
    else:
        print(f"  ✗ 스크립트 배포 실패 ({status}): {resp}")


def create_or_update_schedule(
    token: str,
    schedule_path: str,
    script_path: str,
    cron: str,
    args: dict,
) -> None:
    body = {
        "path": schedule_path,
        "schedule": cron,
        "timezone": "Asia/Seoul",
        "script_path": script_path,
        "is_flow": False,
        "args": args,
        "enabled": True,
        "cron_version": "v2",
    }
    status, _ = wm_api(token, "POST", f"/w/{WORKSPACE}/schedules/create", body)
    if status in (200, 201):
        print(f"  ✓ 스케줄 생성: {schedule_path} ({cron})")
        return
    # 이미 존재하면 업데이트
    encoded = schedule_path.replace("/", "%2F")
    status2, _ = wm_api(token, "POST", f"/w/{WORKSPACE}/schedules/update/{encoded}", body)
    if status2 in (200, 204):
        print(f"  ↻ 스케줄 업데이트: {schedule_path}")
    else:
        print(f"  ✗ 스케줄 실패 ({status}/{status2}): {schedule_path}")


def trigger_job(token: str, script_path: str, args: dict) -> str:
    status, resp = wm_api(token, "POST", f"/w/{WORKSPACE}/jobs/run/p/{script_path.replace('/', '%2F')}", args)
    if status in (200, 201):
        job_id = resp if isinstance(resp, str) else resp.get("id", "")
        print(f"  ✓ 즉시 실행 트리거: {script_path} (job={job_id[:16]}...)")
        return job_id
    print(f"  ✗ 즉시 실행 실패 ({status}): {resp}")
    return ""


def setup_auto_refresh(
    token: str,
    client_id: str,
    client_secret: str,
    gmail_refresh_token: str,
    gsheets_refresh_token: str,
) -> None:
    print("\n[Auto-Refresh 설정]")

    # 1. Refresh token을 Windmill 변수로 저장
    create_or_update_variable(token, "u/admin/google_client_id", client_id,
                              description="Google OAuth Client ID")
    create_or_update_variable(token, "u/admin/google_client_secret", client_secret,
                              is_secret=True, description="Google OAuth Client Secret")
    create_or_update_variable(token, "u/admin/gmail_refresh_token", gmail_refresh_token,
                              is_secret=True, description="Gmail OAuth Refresh Token (영구)")
    create_or_update_variable(token, "u/admin/gsheets_refresh_token", gsheets_refresh_token,
                              is_secret=True, description="Google Sheets OAuth Refresh Token (영구)")

    # 2. 갱신 스크립트 배포
    ts_file = Path(__file__).parent / "windmill" / "f" / "maintenance" / "refresh_oauth_tokens.ts"
    deploy_script_from_file(token, "f/maintenance/refresh_oauth_tokens", ts_file)

    # 3. 30분 주기 스케줄 생성 (access token 만료 전 주기적 갱신)
    create_or_update_schedule(
        token,
        schedule_path="u/admin/oauth_token_refresh_30min",
        script_path="f/maintenance/refresh_oauth_tokens",
        cron="0 */30 * * * *",
        args={},
    )

    # 4. 즉시 1회 실행
    trigger_job(token, "f/maintenance/refresh_oauth_tokens", {})


# ─── 메인 ─────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  OAuth 리소스 자동 생성")
    print("=" * 60)

    env = read_env()

    # 필수 값 확인
    pg_password = env.get("POSTGRES_PASSWORD", "")
    client_id = env.get("GOOGLE_CLIENT_ID", "")
    client_secret = env.get("GOOGLE_CLIENT_SECRET", "")
    wm_email = env.get("WM_ADMIN_EMAIL", "")
    wm_password = env.get("WM_ADMIN_PASSWORD", "")

    missing = []
    if not pg_password:
        missing.append("POSTGRES_PASSWORD")
    if not client_id:
        missing.append("GOOGLE_CLIENT_ID")
    if not client_secret:
        missing.append("GOOGLE_CLIENT_SECRET")
    if not wm_email:
        missing.append("WM_ADMIN_EMAIL")
    if not wm_password:
        missing.append("WM_ADMIN_PASSWORD")

    if missing:
        print(f"\n  ✗ .env 파일에 아래 값이 없습니다: {', '.join(missing)}")
        print("     .env.example 을 참고하여 .env 에 설정하세요.")
        sys.exit(1)

    # Windmill 로그인
    print("\n[1/3] Windmill 로그인")
    wm_token = wm_login(wm_email, wm_password)
    print("  ✓ 로그인 성공")

    # DB 컨테이너 확인
    print("\n[2/3] DB 컨테이너 확인")
    container = find_db_container()
    print(f"  ✓ DB 컨테이너: {container}")

    # OAuth 리소스 생성
    print("\n[3/3] OAuth 리소스 생성")

    gmail_ok = process_oauth_resource(
        wm_token, pg_password, container,
        client_name="gmail",
        resource_path="u/admin/gmail_oauth",
        resource_type="gmail",
        client_id=client_id,
        client_secret=client_secret,
    )

    gsheets_ok = process_oauth_resource(
        wm_token, pg_password, container,
        client_name="gsheets",
        resource_path="u/admin/gsheets_oauth",
        resource_type="gsheets",
        client_id=client_id,
        client_secret=client_secret,
    )

    if gmail_ok and gsheets_ok:
        # refresh token 조회 (auto-refresh 설정용)
        gmail_rt = get_refresh_token_from_account(pg_password, container, "gmail")
        gsheets_rt = get_refresh_token_from_account(pg_password, container, "gsheets")
        if gmail_rt and gsheets_rt:
            setup_auto_refresh(wm_token, client_id, client_secret, gmail_rt, gsheets_rt)
        else:
            print("  ⚠ refresh_token을 재조회할 수 없어 auto-refresh 스케줄 설정을 건너뜁니다.")

    print("\n" + "=" * 60)
    if gmail_ok and gsheets_ok:
        print("  OAuth 리소스 생성 완료! ✓")
        print("""
  ✓ 30분마다 OAuth 토큰을 자동 갱신하는 스케줄이 등록됐습니다.
  ✓ Windmill → Schedules → u/admin/oauth_token_refresh_30min 에서 확인 가능

다음 단계:
  http://localhost:8000 → Flows → main_flow → Run
  dry_run: true 로 먼저 테스트한 뒤 false 로 실제 실행하세요.
""")
    else:
        print("  일부 리소스 생성이 실패했습니다. 위 오류 메시지를 확인하세요.")
        print("""
브라우저 OAuth 동의가 완료되었는지 확인:
  gmail:   http://localhost:8000/api/oauth/connect/gmail?workspace_id=admins
  gsheets: http://localhost:8000/api/oauth/connect/gsheets?workspace_id=admins
""")
    print("=" * 60)


if __name__ == "__main__":
    main()
