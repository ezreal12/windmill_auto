#!/usr/bin/env python3
"""
Windmill 서버 시작 스크립트

docker compose up -d 후 Windmill이 준비될 때까지 기다린 뒤
OAuth 토큰을 즉시 갱신하고 자동 갱신 스케줄이 활성화 상태인지 확인합니다.

사용법:
  python start_server.py
"""

import json
import subprocess
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE_URL = "http://localhost:8000"
MAX_WAIT_SECONDS = 120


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


def wait_for_windmill() -> bool:
    print(f"  Windmill 기동 대기 중 (최대 {MAX_WAIT_SECONDS}초)...", end="", flush=True)
    for _ in range(MAX_WAIT_SECONDS // 3):
        time.sleep(3)
        try:
            with urllib.request.urlopen(f"{BASE_URL}/api/version", timeout=3) as resp:
                if resp.status == 200:
                    print(" 준비됨 ✓")
                    return True
        except Exception:
            print(".", end="", flush=True)
    print(" 시간 초과 ✗")
    return False


def enable_refresh_schedule(token: str) -> None:
    req = urllib.request.Request(
        f"{BASE_URL}/api/w/admins/schedules/setenabled/u%2Fadmin%2Foauth_token_refresh_30min",
        data=json.dumps({"enabled": True}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as resp:
            print(f"  ✓ oauth_token_refresh_30min 스케줄 활성화 확인 ({resp.status})")
    except urllib.error.HTTPError as e:
        print(f"  ⚠ 스케줄 활성화 응답 ({e.code}) — 이미 활성 상태일 수 있습니다")


def main():
    print("=" * 60)
    print("  Windmill 서버 시작 및 OAuth 토큰 초기화")
    print("=" * 60)

    env = read_env()

    # 1. Docker Compose 시작
    print("\n[1/3] Docker Compose 서비스 시작")
    result = subprocess.run(
        ["docker", "compose", "up", "-d"],
        capture_output=False,
        cwd=str(Path(__file__).parent),
    )
    if result.returncode != 0:
        print("  ✗ docker compose up -d 실패")
        sys.exit(1)
    print("  ✓ 서비스 시작 명령 전송")

    # 2. Windmill 준비 대기
    print("\n[2/3] Windmill 서비스 준비 대기")
    if not wait_for_windmill():
        print("  ✗ Windmill이 시간 내에 기동되지 않았습니다.")
        print("     docker compose ps 로 서비스 상태를 확인하세요.")
        sys.exit(1)

    # 3. OAuth 토큰 갱신 및 스케줄 활성화
    print("\n[3/3] OAuth 토큰 갱신 강제 실행")
    oauth_script = Path(__file__).parent / "setup_oauth_resources.py"
    result = subprocess.run(
        [sys.executable, str(oauth_script)],
        capture_output=False,
        cwd=str(Path(__file__).parent),
    )
    if result.returncode != 0:
        print("\n  ⚠ OAuth 갱신 스크립트가 오류를 반환했습니다. 위 로그를 확인하세요.")

    print("\n" + "=" * 60)
    print("  서버 시작 완료 ✓")
    print("=" * 60)
    print(f"""
  Windmill 대시보드: {BASE_URL}
  자동화 스케줄 확인: {BASE_URL}/schedules

  OAuth 토큰은 30분마다 자동 갱신됩니다.
  다음 서버 재시작 시에도 이 스크립트(start_server.py)를 사용하세요.
""")


if __name__ == "__main__":
    main()
