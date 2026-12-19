#!/usr/bin/env python3
"""
Windmill Research Pipeline - 자동 설정 스크립트

신규 PC에서 이 스크립트를 실행하면:
  1. Windmill Variables 5개 자동 생성
  2. 파이프라인 스크립트 10개 배포
  3. 메인 플로우 배포

사전 조건:
  - docker compose up -d 완료 및 서비스 정상 기동
  - Windmill 첫 접속 후 관리자 계정 생성 완료 (http://localhost:8000)
  - .env 파일에 WM_ADMIN_EMAIL, WM_ADMIN_PASSWORD 설정

사용법:
  python setup_windmill.py
"""

import json
import os
import subprocess
import sys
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
SCRIPTS_DIR = Path(__file__).parent / "windmill" / "f" / "research_pipeline"
PRODUCT_SCRIPTS_DIR = Path(__file__).parent / "windmill" / "f" / "product_search"
MAINTENANCE_SCRIPTS_DIR = Path(__file__).parent / "windmill" / "f" / "maintenance"

SCRIPT_PATHS = [
    "f/research_pipeline/input_validator",
    "f/research_pipeline/query_generator",
    "f/research_pipeline/search_web",
    "f/research_pipeline/extract_content",
    "f/research_pipeline/summarize_chunk",
    "f/research_pipeline/aggregate_summaries",
    "f/research_pipeline/generate_report",
    "f/research_pipeline/send_gmail",
    "f/research_pipeline/append_sheets",
    "f/research_pipeline/notify_error",
]


# ─── 헬퍼 함수 ────────────────────────────────────────────────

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


def api(token: str, method: str, path: str, body=None) -> tuple[int, any]:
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


def login(email: str, password: str) -> str:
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
        print(f"  ✗ 로그인 실패 ({e.code}): {e.read().decode('utf-8')}")
        sys.exit(1)


def ensure_superadmin(default_email: str, default_password: str, target_email: str, target_password: str) -> str:
    """
    Windmill의 기본 superadmin(admin@windmill.dev / changeme)으로 로그인하여
    사용자가 지정한 superadmin 계정을 생성합니다. 이미 존재하면 무시.
    반환: 새 superadmin의 로그인 토큰.
    """
    # 먼저 target 계정으로 로그인 시도 — 이미 있으면 그대로 반환
    try:
        req = urllib.request.Request(
            f"{BASE_URL}/api/auth/login",
            data=json.dumps({"email": target_email, "password": target_password}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            return resp.read().decode("utf-8").strip('"')
    except urllib.error.HTTPError:
        pass

    # 기본 admin@windmill.dev로 로그인
    print(f"  → 기본 superadmin으로 로그인 시도 ({default_email})")
    try:
        req = urllib.request.Request(
            f"{BASE_URL}/api/auth/login",
            data=json.dumps({"email": default_email, "password": default_password}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            default_token = resp.read().decode("utf-8").strip('"')
    except urllib.error.HTTPError as e:
        print(f"  ✗ 기본 superadmin 로그인 실패 ({e.code}): {e.read().decode('utf-8')}")
        sys.exit(1)

    # 새 superadmin 생성
    status, resp = api(default_token, "POST", "/users/create",
                       {"email": target_email, "password": target_password,
                        "super_admin": True, "name": "Admin"})
    if status not in (200, 201):
        print(f"  ✗ superadmin 생성 실패 ({status}): {resp}")
        sys.exit(1)
    print(f"  ✓ superadmin 생성: {target_email}")

    # 새로 만든 계정으로 로그인
    return login(target_email, target_password)


def _find_db_container() -> str:
    """docker ps에서 windmill DB 컨테이너 이름을 찾아 반환."""
    for name in ["windmill-db-1", "windmill_db_1", "db"]:
        r = subprocess.run(["docker", "inspect", name], capture_output=True)
        if r.returncode == 0:
            return name
    r = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if "windmill" in line.lower() and "db" in line.lower():
            return line.strip()
    return ""


def ensure_workspace_user(token: str, email: str, pg_password: str = "") -> None:
    """
    superadmin을 `admins` 워크스페이스 멤버로 추가 (OAuth callback이 동작하려면 필수).
    API 실패 시 PostgreSQL 직접 삽입으로 폴백.
    """
    body = {"email": email, "username": "admin", "is_admin": True, "operator": False}
    status, resp = api(token, "POST", f"/w/{WORKSPACE}/workspaces/add_user", body)
    if status in (200, 201, 204):
        print(f"  ✓ 워크스페이스 멤버 추가: {email}")
        return
    if status == 400 and "already" in str(resp).lower():
        print(f"  ↻ 이미 워크스페이스 멤버: {email}")
        return

    # API 실패 → SQL 직접 삽입 (Windmill CE의 add_user 엔드포인트가 없는 버전 대응)
    if pg_password:
        container = _find_db_container()
        if container:
            username = email.split("@")[0][:20]
            email_safe = email.replace("'", "''")
            check_q = f"SELECT COUNT(*) FROM usr WHERE workspace_id='admins' AND email='{email_safe}';"
            r = subprocess.run(
                ["docker", "exec", "-e", f"PGPASSWORD={pg_password}", container,
                 "psql", "-U", "windmill", "-d", "windmill", "-t", "-A", "-c", check_q],
                capture_output=True, text=True,
            )
            if r.returncode == 0 and r.stdout.strip() != "0":
                print(f"  ↻ 이미 워크스페이스 멤버 (DB 확인): {email}")
                return
            insert_q = (
                f"INSERT INTO usr (workspace_id, username, email, is_admin) "
                f"VALUES ('admins', '{username}', '{email_safe}', true) "
                f"ON CONFLICT DO NOTHING;"
            )
            r2 = subprocess.run(
                ["docker", "exec", "-e", f"PGPASSWORD={pg_password}", container,
                 "psql", "-U", "windmill", "-d", "windmill", "-t", "-A", "-c", insert_q],
                capture_output=True, text=True,
            )
            if r2.returncode == 0:
                print(f"  ✓ 워크스페이스 멤버 추가 (SQL): {email}")
            else:
                print(f"  ✗ SQL 삽입 실패: {r2.stderr.strip()}")
        else:
            print(f"  ✗ DB 컨테이너를 찾을 수 없어 워크스페이스 멤버 추가 실패")
    else:
        print(f"  ⚠ 워크스페이스 멤버 추가 응답 ({status}): {resp}")


def register_instance_oauth(token: str, client_id: str, client_secret: str) -> None:
    """
    Windmill Instance Settings에 Gmail/Sheets OAuth client_id/secret 등록.
    """
    oauth_config = {
        "value": {
            "gmail": {"id": client_id, "secret": client_secret},
            "gsheets": {"id": client_id, "secret": client_secret},
        }
    }
    status, resp = api(token, "POST", "/settings/global/oauths", oauth_config)
    if status in (200, 204):
        print("  ✓ Instance OAuth 등록 (gmail + gsheets)")
    else:
        print(f"  ✗ Instance OAuth 등록 실패 ({status}): {resp}")


# ─── Variables ────────────────────────────────────────────────

def create_or_update_variable(token: str, path: str, value: str,
                               is_secret: bool = False, description: str = "") -> None:
    body = {"path": path, "value": value, "is_secret": is_secret, "description": description}
    status, _ = api(token, "POST", f"/w/{WORKSPACE}/variables/create", body)
    if status == 201:
        print(f"  ✓ 생성: {path}")
        return

    # 이미 존재하면 업데이트
    encoded_path = path.replace("/", "%2F")
    status2, _ = api(token, "POST", f"/w/{WORKSPACE}/variables/update/{encoded_path}", body)
    if status2 in (200, 204):
        print(f"  ↻ 업데이트: {path}")
    else:
        print(f"  ✗ 실패 ({status}/{status2}): {path}")


def setup_variables(
    token: str,
    openrouter_key: str,
    sheets_id: str,
    recipient: str,
    naver_client_id: str,
    naver_client_secret: str,
    product_sheets_id: str,
) -> None:
    print("\n[3/5] Variables 설정")
    create_or_update_variable(
        token, "u/admin/openrouter_api_key", openrouter_key,
        is_secret=True, description="OpenRouter API Key"
    )
    create_or_update_variable(
        token, "u/admin/searxng_url", "http://searxng:8080",
        description="SearXNG 검색 엔진 내부 URL"
    )
    create_or_update_variable(
        token, "u/admin/crawl4ai_url", "http://crawl4ai:11235",
        description="Crawl4AI 콘텐츠 추출 서비스 내부 URL"
    )
    create_or_update_variable(
        token, "u/admin/sheets_id", sheets_id,
        description="Google Sheets 스프레드시트 ID"
    )
    create_or_update_variable(
        token, "u/admin/report_recipient", recipient,
        description="보고서 수신 이메일"
    )
    create_or_update_variable(
        token, "u/admin/naver_client_id", naver_client_id,
        is_secret=True, description="Naver Open API Client ID"
    )
    create_or_update_variable(
        token, "u/admin/naver_client_secret", naver_client_secret,
        is_secret=True, description="Naver Open API Client Secret"
    )
    create_or_update_variable(
        token, "u/admin/product_sheets_id", product_sheets_id,
        is_secret=False, description="상품 검색 결과 저장용 Google Sheets ID"
    )


# ─── Scripts ──────────────────────────────────────────────────

def deploy_script(token: str, script_path: str) -> None:
    script_name = script_path.split("/")[-1]
    ts_file = SCRIPTS_DIR / f"{script_name}.ts"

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
    status, resp = api(token, "POST", f"/w/{WORKSPACE}/scripts/create", body)
    if status == 201:
        print(f"  ✓ 배포: {script_path}")
    elif status in (400, 409):
        # 이미 존재하는 경우 — 내용이 동일하면 Windmill이 400 반환
        print(f"  ↻ 이미 존재 (동일 버전): {script_path}")
    else:
        print(f"  ✗ 실패 ({status}): {script_path} — {resp}")


def setup_scripts(token: str) -> None:
    print("\n[4/5] 스크립트 배포")
    for path in SCRIPT_PATHS:
        deploy_script(token, path)


PRODUCT_SCRIPT_PATHS = [
    "f/product_search/search_products",
    "f/product_search/write_to_sheets",
]

def deploy_product_script(token: str, script_path: str) -> None:
    script_name = script_path.split("/")[-1]
    ts_file = PRODUCT_SCRIPTS_DIR / f"{script_name}.ts"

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
    status, resp = api(token, "POST", f"/w/{WORKSPACE}/scripts/create", body)
    if status == 201:
        print(f"  ✓ 배포: {script_path}")
    elif status in (400, 409):
        print(f"  ↻ 이미 존재 (동일 버전): {script_path}")
    else:
        print(f"  ✗ 실패 ({status}): {script_path} — {resp}")


def setup_product_scripts(token: str) -> None:
    print("\n[상품 검색] 스크립트 배포")
    for path in PRODUCT_SCRIPT_PATHS:
        deploy_product_script(token, path)


MAINTENANCE_SCRIPT_PATHS = [
    "f/maintenance/refresh_oauth_tokens",
]


def setup_maintenance_scripts(token: str) -> None:
    print("\n[유지보수] OAuth 자동 갱신 스크립트 배포")
    for script_path in MAINTENANCE_SCRIPT_PATHS:
        script_name = script_path.split("/")[-1]
        ts_file = MAINTENANCE_SCRIPTS_DIR / f"{script_name}.ts"
        if not ts_file.exists():
            print(f"  ✗ 파일 없음: {ts_file}")
            continue
        content = ts_file.read_text(encoding="utf-8")
        body = {
            "path": script_path,
            "summary": "Google OAuth 토큰 자동 갱신 (gmail + gsheets)",
            "description": "refresh_token으로 access_token을 교환하고 gmail_oauth/gsheets_oauth 리소스를 업데이트합니다.",
            "content": content,
            "language": "bun",
            "kind": "script",
            "is_template": False,
        }
        status, resp = api(token, "POST", f"/w/{WORKSPACE}/scripts/create", body)
        if status == 201:
            print(f"  ✓ 배포: {script_path}")
        elif status in (400, 409):
            print(f"  ↻ 이미 존재 (동일 버전): {script_path}")
        else:
            print(f"  ✗ 실패 ({status}): {script_path} — {resp}")


# ─── Flow ─────────────────────────────────────────────────────

def setup_flow(token: str) -> None:
    print("\n[5/5] 플로우 배포")

    flow_value = {
        "skip_if_stopped": False,
        "modules": [
            {
                "id": "step0_validate",
                "summary": "입력 검증 및 run_id 생성",
                "value": {
                    "type": "script",
                    "path": "f/research_pipeline/input_validator",
                    "lang": "bun",
                    "input_transforms": {
                        "topic": {"type": "javascript", "expr": "flow_input.topic"},
                        "keywords": {"type": "javascript", "expr": "flow_input.keywords ?? []"},
                        "recipient_email": {"type": "javascript", "expr": "flow_input.recipient_email"},
                        "sheets_id": {"type": "javascript", "expr": "flow_input.sheets_id"},
                    },
                },
                "stop_after_if": {
                    "expr": "results.step0_validate.is_valid === false",
                    "skip_if_stopped": False,
                    "error_message": "입력 검증 실패",
                },
            },
            {
                "id": "step1_queries",
                "summary": "LLM으로 검색 쿼리 생성",
                "value": {
                    "type": "script",
                    "path": "f/research_pipeline/query_generator",
                    "lang": "bun",
                    "input_transforms": {
                        "topic": {"type": "javascript", "expr": "results.step0_validate.normalized_topic"},
                        "keywords": {"type": "javascript", "expr": "results.step0_validate.keywords"},
                        "num_queries": {"type": "javascript", "expr": "flow_input.num_sub_queries ?? 4"},
                        "language": {"type": "javascript", "expr": "flow_input.report_language ?? 'Korean'"},
                        "model": {"type": "javascript", "expr": "flow_input.llm_model ?? 'google/gemini-2.5-flash'"},
                    },
                },
                "retry": {"constant": {"attempts": 2, "seconds": 5}},
                "timeout": 60,
            },
            {
                "id": "step2_research",
                "summary": "병렬 웹 검색 및 콘텐츠 수집",
                "value": {
                    "type": "forloopflow",
                    "iterator": {"type": "javascript", "expr": "results.step1_queries.sub_queries"},
                    "skip_failures": True,
                    "parallel": True,
                    "parallelism": 4,
                    "skip_if_stopped": False,
                    "modules": [
                        {
                            "id": "step2a_search",
                            "summary": "SearXNG 검색",
                            "value": {
                                "type": "script",
                                "path": "f/research_pipeline/search_web",
                                "lang": "bun",
                                "input_transforms": {
                                    "query": {"type": "javascript", "expr": "flow_input.iter.value"},
                                    "max_results": {"type": "javascript", "expr": "flow_input.max_results_per_query ?? 5"},
                                },
                            },
                            "retry": {"constant": {"attempts": 3, "seconds": 5}},
                            "timeout": 30,
                            "continue_on_error": True,
                        },
                        {
                            "id": "step2b_extract",
                            "summary": "콘텐츠 추출",
                            "value": {
                                "type": "script",
                                "path": "f/research_pipeline/extract_content",
                                "lang": "bun",
                                "input_transforms": {
                                    "search_results": {"type": "javascript", "expr": "results.step2a_search"},
                                    "max_per_source": {"type": "javascript", "expr": "5000"},
                                },
                            },
                            "retry": {"constant": {"attempts": 2, "seconds": 3}},
                            "timeout": 60,
                            "continue_on_error": True,
                        },
                        {
                            "id": "step2c_summarize",
                            "summary": "소스별 LLM 요약",
                            "value": {
                                "type": "script",
                                "path": "f/research_pipeline/summarize_chunk",
                                "lang": "bun",
                                "input_transforms": {
                                    "query": {"type": "javascript", "expr": "flow_input.iter.value"},
                                    "extracted_sources": {"type": "javascript", "expr": "results.step2b_extract"},
                                    "language": {"type": "javascript", "expr": "flow_input.report_language ?? 'Korean'"},
                                    "model": {"type": "javascript", "expr": "flow_input.llm_model ?? 'google/gemini-2.5-flash'"},
                                },
                            },
                            "timeout": 60,
                            "continue_on_error": True,
                        },
                    ],
                },
            },
            {
                "id": "step3_aggregate",
                "summary": "모든 요약 통합 및 컨텍스트 생성",
                "value": {
                    "type": "script",
                    "path": "f/research_pipeline/aggregate_summaries",
                    "lang": "bun",
                    "input_transforms": {
                        "loop_results": {"type": "javascript", "expr": "results.step2_research"},
                        "topic": {"type": "javascript", "expr": "results.step0_validate.normalized_topic"},
                    },
                },
            },
            {
                "id": "step4_report",
                "summary": "LLM 최종 보고서 생성",
                "value": {
                    "type": "script",
                    "path": "f/research_pipeline/generate_report",
                    "lang": "bun",
                    "input_transforms": {
                        "context_text": {"type": "javascript", "expr": "results.step3_aggregate.context_text"},
                        "sources": {"type": "javascript", "expr": "results.step3_aggregate.sources"},
                        "topic": {"type": "javascript", "expr": "results.step0_validate.normalized_topic"},
                        "keywords": {"type": "javascript", "expr": "results.step0_validate.keywords"},
                        "run_id": {"type": "javascript", "expr": "results.step0_validate.run_id"},
                        "language": {"type": "javascript", "expr": "flow_input.report_language ?? 'Korean'"},
                        "audience": {"type": "javascript", "expr": "flow_input.report_audience ?? 'business stakeholders'"},
                        "model": {"type": "javascript", "expr": "flow_input.llm_model ?? 'google/gemini-2.5-flash'"},
                        "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"},
                    },
                },
                "retry": {"constant": {"attempts": 2, "seconds": 10}},
                "timeout": 180,
            },
            {
                "id": "step5_deliver",
                "summary": "Gmail 전송 및 Google Sheets 기록 (병렬)",
                "value": {
                    "type": "branchall",
                    "branches": [
                        {
                            "summary": "Gmail 전송",
                            "skip_failure": False,
                            "modules": [
                                {
                                    "id": "step5a_email",
                                    "summary": "Gmail 보고서 전송",
                                    "value": {
                                        "type": "script",
                                        "path": "f/research_pipeline/send_gmail",
                                        "lang": "bun",
                                        "input_transforms": {
                                            "to_email": {"type": "javascript", "expr": "flow_input.recipient_email"},
                                            "report": {"type": "javascript", "expr": "results.step4_report"},
                                            "run_id": {"type": "javascript", "expr": "results.step0_validate.run_id"},
                                            "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"},
                                        },
                                    },
                                    "retry": {"constant": {"attempts": 3, "seconds": 10}},
                                    "timeout": 60,
                                }
                            ],
                        },
                        {
                            "summary": "Google Sheets 기록",
                            "skip_failure": False,
                            "modules": [
                                {
                                    "id": "step5b_sheets",
                                    "summary": "Google Sheets 행 추가",
                                    "value": {
                                        "type": "script",
                                        "path": "f/research_pipeline/append_sheets",
                                        "lang": "bun",
                                        "input_transforms": {
                                            "sheets_id": {"type": "javascript", "expr": "flow_input.sheets_id"},
                                            "sheets_tab": {"type": "javascript", "expr": "flow_input.sheets_tab ?? 'Reports'"},
                                            "report": {"type": "javascript", "expr": "results.step4_report"},
                                            "run_id": {"type": "javascript", "expr": "results.step0_validate.run_id"},
                                            "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"},
                                        },
                                    },
                                    "retry": {"constant": {"attempts": 3, "seconds": 10}},
                                    "timeout": 60,
                                }
                            ],
                        },
                    ],
                },
            },
        ],
        "failure_module": {
            "id": "failure",
            "value": {
                "type": "script",
                "path": "f/research_pipeline/notify_error",
                "lang": "bun",
                "input_transforms": {},
            },
        },
    }

    payload = {
        "path": "f/research_pipeline/main_flow",
        "summary": "Automated Research-to-Report Pipeline",
        "description": "주제를 받아 웹 검색 → 콘텐츠 추출 → LLM 보고서 생성 → Gmail + Sheets 전달",
        "value": flow_value,
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "topic": {"type": "string", "minLength": 3, "maxLength": 500},
                "keywords": {"type": "array", "items": {"type": "string"}, "default": []},
                "num_sub_queries": {"type": "integer", "default": 4, "minimum": 2, "maximum": 8},
                "max_results_per_query": {"type": "integer", "default": 5, "minimum": 3, "maximum": 15},
                "report_language": {"type": "string", "default": "Korean"},
                "llm_model": {"type": "string", "default": "google/gemini-2.5-flash"},
                "recipient_email": {"type": "string", "format": "email"},
                "sheets_id": {"type": "string"},
                "sheets_tab": {"type": "string", "default": "Reports"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["topic", "recipient_email", "sheets_id"],
        },
    }

    # 먼저 CREATE 시도
    status, resp = api(token, "POST", f"/w/{WORKSPACE}/flows/create", payload)
    if status in (200, 201):
        print("  ✓ 플로우 생성: f/research_pipeline/main_flow")
    elif status in (400, 409):
        # 이미 존재 → UPDATE
        status2, resp2 = api(token, "PUT", f"/w/{WORKSPACE}/flows/update/f/research_pipeline/main_flow", payload)
        if status2 in (200, 204):
            print("  ↻ 플로우 업데이트: f/research_pipeline/main_flow")
        else:
            print(f"  ✗ 플로우 배포 실패 ({status}/{status2}): {resp2}")
    else:
        print(f"  ✗ 플로우 배포 실패 ({status}): {resp}")


def setup_product_flow(token: str) -> None:
    print("\n[상품 검색] 플로우 배포")

    flow_value = {
        "skip_if_stopped": False,
        "modules": [
            {
                "id": "step1_search_products",
                "summary": "네이버 쇼핑 상품 검색",
                "value": {
                    "type": "script",
                    "path": "f/product_search/search_products",
                    "lang": "bun",
                    "input_transforms": {
                        "keyword": {"type": "javascript", "expr": "flow_input.keyword"},
                        "display": {"type": "javascript", "expr": "flow_input.display ?? 20"},
                        "sort": {"type": "javascript", "expr": "flow_input.sort ?? 'sim'"},
                    },
                },
            },
            {
                "id": "step2_write_to_sheets",
                "summary": "Google Sheets 기록",
                "value": {
                    "type": "script",
                    "path": "f/product_search/write_to_sheets",
                    "lang": "bun",
                    "input_transforms": {
                        "keyword": {"type": "javascript", "expr": "flow_input.keyword"},
                        "products": {"type": "javascript", "expr": "results.step1_search_products"},
                        "sheets_id": {"type": "javascript", "expr": "flow_input.sheets_id && flow_input.sheets_id.trim() !== '' ? flow_input.sheets_id : variables['u/admin/product_sheets_id']"},
                        "dry_run": {"type": "javascript", "expr": "flow_input.dry_run ?? false"},
                    },
                },
            },
        ],
    }

    payload = {
        "path": "f/product_search/main_flow",
        "summary": "상품 검색 → Google Sheets 기록",
        "description": "키워드로 네이버 쇼핑 API 검색 후 Google Sheets에 자동 기록",
        "value": flow_value,
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "검색할 상품 키워드"},
                "display": {"type": "integer", "default": 20, "minimum": 1, "maximum": 100},
                "sort": {"type": "string", "enum": ["sim", "asc", "dsc"], "default": "sim"},
                "sheets_id": {"type": "string", "description": "Google Sheets ID (비우면 기본값 사용)"},
                "dry_run": {"type": "boolean", "default": False},
            },
            "required": ["keyword"],
        },
    }

    status, resp = api(token, "POST", f"/w/{WORKSPACE}/flows/create", payload)
    if status in (200, 201):
        print("  ✓ 플로우 생성: f/product_search/main_flow")
    elif status in (400, 409):
        status2, resp2 = api(token, "PUT", f"/w/{WORKSPACE}/flows/update/f/product_search/main_flow", payload)
        if status2 in (200, 204):
            print("  ↻ 플로우 업데이트: f/product_search/main_flow")
        else:
            print(f"  ✗ 플로우 배포 실패 ({status}/{status2}): {resp2}")
    else:
        print(f"  ✗ 플로우 배포 실패 ({status}): {resp}")


# ─── 메인 ─────────────────────────────────────────────────────

def prompt(label: str, default: str = "", secret: bool = False) -> str:
    if default:
        display = f"[기본값: {default}] " if not secret else "[이미 설정됨] "
    else:
        display = ""
    value = input(f"  {label} {display}: ").strip()
    if not value and default:
        return default
    return value


def main():
    print("=" * 60)
    print("  Windmill Research Pipeline 자동 설정")
    print("=" * 60)

    env = read_env()

    # 1. superadmin 생성 + 워크스페이스 멤버 추가 + 로그인
    print("\n[1/5] Windmill superadmin 준비")
    email = prompt("관리자 이메일", env.get("WM_ADMIN_EMAIL", ""))
    password = prompt("관리자 비밀번호", env.get("WM_ADMIN_PASSWORD", ""), secret=True)
    if not email or not password:
        print("  ✗ 이메일과 비밀번호를 모두 입력해야 합니다.")
        sys.exit(1)

    token = ensure_superadmin("admin@windmill.dev", "changeme", email, password)
    print("  ✓ 로그인 완료")
    ensure_workspace_user(token, email, pg_password=env.get("POSTGRES_PASSWORD", ""))

    # 2. Instance OAuth 자동 등록 (.env의 GOOGLE_CLIENT_ID/SECRET 활용)
    print("\n[2/5] Instance OAuth 등록")
    client_id = env.get("GOOGLE_CLIENT_ID", "")
    client_secret = env.get("GOOGLE_CLIENT_SECRET", "")
    if client_id and client_secret:
        register_instance_oauth(token, client_id, client_secret)
    else:
        print("  ⚠ .env에 GOOGLE_CLIENT_ID/SECRET 없음 — Instance OAuth는 수동으로 등록하세요.")

    # 3. 추가 값 입력
    print("\n필요한 값을 입력하세요.")
    openrouter_key = prompt("OpenRouter API Key (https://openrouter.ai/keys 에서 발급)")
    sheets_id = prompt("Google Sheets ID (리서치 파이프라인용, URL: docs.google.com/spreadsheets/d/[여기]/edit)")
    recipient = prompt("보고서 수신 이메일 (Gmail 주소 권장)")
    naver_client_id = prompt("Naver Open API Client ID (https://developers.naver.com/apps 에서 발급)")
    naver_client_secret = prompt("Naver Open API Client Secret", secret=True)
    product_sheets_id = prompt("상품 검색 결과 저장용 Google Sheets ID (리서치용과 다른 시트 권장, 없으면 동일 ID 입력)")

    if not openrouter_key or not sheets_id or not recipient or not naver_client_id or not naver_client_secret or not product_sheets_id:
        print("  ✗ 모든 값을 입력해야 합니다.")
        sys.exit(1)

    # 3. Variables
    setup_variables(token, openrouter_key, sheets_id, recipient, naver_client_id, naver_client_secret, product_sheets_id)

    # 4. Scripts
    setup_scripts(token)
    setup_maintenance_scripts(token)

    # 5. Flow
    setup_flow(token)
    setup_product_scripts(token)
    setup_product_flow(token)

    # 완료 메시지
    print("\n" + "=" * 60)
    print("  자동 설정 완료! ✓")
    print("=" * 60)
    print("""
다음 단계 (브라우저에서 OAuth 동의 필요):

  [A] Gmail OAuth 인증
      브라우저에서 아래 URL 접속 → Google 계정으로 로그인 → 동의:
      http://localhost:8000/api/oauth/connect/gmail?workspace_id=admins

  [B] Google Sheets OAuth 인증
      브라우저에서 아래 URL 접속 → 동의:
      http://localhost:8000/api/oauth/connect/gsheets?workspace_id=admins

  [C] OAuth 리소스 생성 (A, B 완료 직후)
      python setup_oauth_resources.py

  [D] 테스트 실행
      http://localhost:8000 → Flows → main_flow → Run
      (dry_run: true 로 먼저 테스트)
""")


if __name__ == "__main__":
    main()
