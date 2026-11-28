"""Docker Compose로 조건별 실행 환경(앱 N대 + nginx + MySQL)을 띄우고 내린다."""
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ("127.0.0.1", 18080)
DB = dict(host="127.0.0.1", port=13306, user="shop", password="shop", database="shop")
DB_ROOT = dict(host="127.0.0.1", port=13306, user="root", password="root", database="mysql")  # 쿼리 로그 조회용


def _compose(args, env=None, check=True):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, env=env, check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")


def down():
    # -v: DB 볼륨까지 지워 매 조건을 같은 초기 상태에서 시작한다
    _compose(["down", "-v", "--remove-orphans"], check=False)


def up(servers: int, app_env: dict, pool_total: int, sql_log: bool = True):
    """nginx는 시작할 때 본 서버 목록만 쓰므로, 조건마다 반드시 내렸다가 새로 올린다."""
    down()
    env = dict(os.environ)
    env.update(app_env)
    env["SQL_LOG"] = "1" if sql_log else "0"
    env["POOL_SIZE"] = str(pool_total // servers)
    _compose(["up", "-d", "--scale", f"app={servers}"], env=env)
    _wait_ready(servers)
    return server_names()


def _wait_ready(servers: int, timeout=120):
    """nginx를 거친 /health 응답에서 서버 수만큼 서로 다른 서버가 보일 때까지 기다린다."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        seen = set()
        try:
            for _ in range(servers * 4):
                with urllib.request.urlopen(f"http://{TARGET[0]}:{TARGET[1]}/health", timeout=2) as r:
                    seen.add(json.load(r)["serverId"])
            if len(seen) == servers:
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError(f"환경이 준비되지 않음 (서버 {servers}대)")


def server_ips() -> dict:
    """컨테이너 IP → app-1 (DB 쿼리 로그의 접속 주소를 서버 이름으로 바꾸는 데 쓴다)"""
    ids = subprocess.run(["docker", "ps", "-q", "--filter", "name=invariscale-app"],
                         stdout=subprocess.PIPE, text=True, check=True).stdout.split()
    if not ids:
        return {}
    out = subprocess.run(["docker", "inspect", "-f",
                          "{{.Name}} {{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", *ids],
                         stdout=subprocess.PIPE, text=True, check=True).stdout
    ips = {}
    for line in out.strip().splitlines():
        name, ip = line.split()
        ips[ip] = name.lstrip("/").replace("invariscale-", "")
    return ips


def server_names() -> dict:
    """컨테이너 호스트명(ID 앞 12자리) → app-1 같은 읽기 쉬운 이름"""
    out = subprocess.run(["docker", "ps", "--filter", "name=invariscale-app", "--format", "{{.ID}} {{.Names}}"],
                         stdout=subprocess.PIPE, text=True, check=True).stdout
    names = {}
    for line in out.strip().splitlines():
        cid, name = line.split()
        names[cid[:12]] = name.replace("invariscale-", "")
    return names
