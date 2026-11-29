"""조건마다 실행 환경(앱 N대 + nginx + MySQL)을 Docker Compose 로 띄우고 내린다.

전체 흐름에서의 위치
    runner.py 가 조건(C1/C2/C3)을 시작할 때 Stack.up(서버 수) 을 부르고,
    모든 조건이 끝나면(또는 오류·중단 시) Stack.down() 을 부른다.

왜 조건마다 내렸다가 다시 올리나
    1) nginx 는 시작할 때 본 앱 서버 목록만 쓴다. 서버 수를 바꾸려면 nginx 도 새로 떠야 한다.
    2) down -v 로 DB 볼륨까지 지워서, 모든 조건이 같은 초기 DB 에서 시작하게 한다.
       (앞 조건의 주문 기록이 뒤 조건에 남으면 '조건 사이에 서버 수만 바꾼다'는 원칙이 깨진다)

연결 풀 총량을 고정하는 이유
    서버 1대에 풀 10, 서버 3대에 각 10(합 30)이면 서버가 늘어난 효과와 연결이 늘어난 효과가 섞인다.
    그래서 서버마다 pool_total / 서버 수 로 나눠 준다 (1대 30, 3대 각 10).
    앱(application.yml)은 POOL_SIZE 환경 변수로 이 값을 받는다.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from invariscale.config import Config
from invariscale.errors import EnvError


def check_docker() -> None:
    """Docker 를 쓸 수 있는지 실행 전에 확인한다. 안 되면 EnvError(종료 코드 2).

    `docker version` 의 서버 버전 조회는 Docker 데몬(Docker Desktop)이 꺼져 있으면 실패한다.
    이 확인이 없으면 compose 단계에서 알아보기 힘든 오류 문장이 나온다.
    """
    try:
        r = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=20)
    except FileNotFoundError as e:
        raise EnvError("docker 명령을 찾을 수 없습니다. Docker(Docker Desktop)를 설치해 주세요") from e
    except subprocess.TimeoutExpired as e:
        raise EnvError("Docker 가 응답하지 않습니다 (20초 초과)") from e
    if r.returncode != 0:
        raise EnvError("Docker 가 실행 중이 아닙니다. Docker Desktop 을 켠 뒤 다시 실행해 주세요")


class Stack:
    """compose 파일 하나로 띄우는 실행 환경. 설정(Config)에 적힌 파일·이름·주소를 쓴다."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        if not cfg.compose_file.exists():
            raise EnvError(f"compose 파일이 없습니다: {cfg.compose_file}")
        # 컨테이너 이름은 '<프로젝트>-<서비스>-<번호>' (예: invariscale-app-2).
        # 앱 컨테이너만 골라낼 때 이 앞부분으로 거른다.
        self._app_prefix = f"{cfg.project_name}-{cfg.service}"

    # ── docker compose 호출 ────────────────────────────────────────────

    def _compose(self, args: list[str], env: dict | None = None, check: bool = True):
        """`docker compose -f <파일> -p <프로젝트> <args>` 를 실행한다.

        check=True 인데 실패하면 EnvError. 출력 마지막 몇 줄을 오류 문장에 붙여 원인을 보이게 한다.
        """
        cmd = ["docker", "compose", "-f", str(self.cfg.compose_file), "-p", self.cfg.project_name, *args]
        r = subprocess.run(cmd, cwd=self.cfg.compose_file.parent, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        if check and r.returncode != 0:
            tail = "\n".join((r.stdout or "").strip().splitlines()[-5:])
            raise EnvError(f"docker compose {args[0]} 실패:\n{tail}")
        return r

    def down(self) -> None:
        """환경을 내린다. 기본은 -v 로 DB 볼륨까지 지워 다음 조건이 깨끗한 DB 로 시작하게 한다.

        설정에서 keep_db = true 면 볼륨은 남긴다. 실제 앱(Shopizer 등)은 처음 띄울 때 표·기본 데이터를 만드는 데
        시간이 오래 걸리고 상품·결제 설정 같은 준비가 필요해서, 한 번 준비한 DB 를 조건 사이에 재사용한다.
        그때 회차마다 같은 상태로 되돌리는 일은 시나리오의 setup 이 맡는다.
        이미 내려가 있어도 오류로 보지 않는다 (check=False). 정리 단계에서 부르기 때문이다.
        """
        args = ["down", "--remove-orphans"] if self.cfg.keep_db else ["down", "-v", "--remove-orphans"]
        self._compose(args, check=False)

    def up(self, servers: int, app_env: dict, pool_total: int, sql_log: bool = True) -> dict:
        """앱 서버 `servers` 대로 환경을 띄우고, 모두 요청을 받을 수 있을 때까지 기다린다.

        인자
            servers     앱 서버 수 (docker compose up --scale app=N)
            app_env     앱에 넘길 환경 변수 (예: {"LOCK_MODE": "sync"} — 실험용 앱의 결함 버전 선택)
            pool_total  모든 서버의 DB 연결 풀 합계. 서버마다 pool_total // servers 로 나눈다
            sql_log     MySQL 쿼리 기록(general_log)을 켤지. 끄면 경합 증거는 없지만 타이밍 영향이 없다
        반환
            server_names() 결과 (컨테이너 호스트명 → "app-1")
        오류
            EnvError  compose 실패, 제한 시간 안에 서버가 다 안 뜸
        """
        self.down()
        env = dict(os.environ)          # PATH 등 기존 환경 변수는 유지해야 docker 가 동작한다
        env.update(app_env)
        env["SQL_LOG"] = "1" if sql_log else "0"            # docker-compose.yml 의 --general-log 값
        env["POOL_SIZE"] = str(pool_total // servers)       # 연결 풀 총량 고정 (모듈 설명 참고)
        self._compose(["up", "-d", "--scale", f"{self.cfg.service}={servers}"], env=env)
        self._wait_ready(servers)
        return self.server_names()

    def _wait_ready(self, servers: int) -> None:
        """nginx 를 거친 health 응답에서 서로 다른 서버가 `servers` 개 보일 때까지 기다린다.

        컨테이너가 '실행 중'이어도 Spring Boot 가 아직 준비 중일 수 있다.
        그래서 실제로 nginx → 앱 경로로 요청을 보내, 응답한 serverId 가 서버 수만큼 모이는지 본다.
        nginx 는 차례로 돌려 보내므로(round robin) 서버 수 × 4 번이면 모든 서버를 거친다.
        """
        host, port = self.cfg.target
        url = f"http://{host}:{port}{self.cfg.health_path}"
        deadline = time.time() + self.cfg.ready_timeout
        if self.cfg.ready_mode == "container_health":
            self._wait_containers_healthy(servers, url, deadline)
            return
        while time.time() < deadline:
            seen = set()
            try:
                for _ in range(servers * 4):
                    with urllib.request.urlopen(url, timeout=2) as r:
                        seen.add(json.load(r)["serverId"])
                if len(seen) == servers:
                    return
            except Exception:
                # 아직 nginx 나 앱이 안 떴을 때 나는 연결 오류는 정상이다. 조금 뒤 다시 본다.
                pass
            time.sleep(1)
        raise EnvError(f"서버 {servers}대가 {self.cfg.ready_timeout}초 안에 준비되지 않았습니다 "
                       f"({url} 응답 확인 실패)")

    def _wait_containers_healthy(self, servers: int, url: str, deadline: float) -> None:
        """ready_mode = container_health: 앱 컨테이너 N개가 모두 healthy 이고, nginx 를 거친 health 가 2xx 일 때까지.

        실제 앱의 health 응답에는 우리 실험용 앱처럼 서버 이름(serverId)이 없다.
        그래서 각 컨테이너의 healthcheck(compose 파일에 적음) 결과로 '모든 서버가 준비됨'을 판단한다.
        """
        while time.time() < deadline:
            ids = self._app_container_ids()
            if len(ids) == servers:
                states = subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", *ids],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout.split()
                if states and all(s == "healthy" for s in states):
                    try:
                        with urllib.request.urlopen(url, timeout=3) as r:
                            if 200 <= r.status < 300:
                                return
                    except Exception:
                        pass                      # nginx 가 아직 안 떴을 수 있다
            time.sleep(2)
        raise EnvError(f"앱 컨테이너 {servers}대가 {self.cfg.ready_timeout}초 안에 healthy 가 되지 않았습니다 "
                       f"(compose 파일의 healthcheck 와 {url} 확인)")

    # ── 컨테이너 이름 붙이기 ───────────────────────────────────────────

    def _app_container_ids(self) -> list[str]:
        r = subprocess.run(["docker", "ps", "-q", "--filter", f"name={self._app_prefix}"],
                           stdout=subprocess.PIPE, text=True)
        return r.stdout.split()

    def server_ips(self) -> dict[str, str]:
        """컨테이너 IP → "app-1".

        DB 쿼리 기록(general_log)에는 접속한 쪽의 IP 만 남는다.
        이 표로 IP 를 서버 이름으로 바꿔야 "app-1 과 app-3 이 경합했다"고 말할 수 있다.
        """
        ids = self._app_container_ids()
        if not ids:
            return {}
        out = subprocess.run(["docker", "inspect", "-f",
                              "{{.Name}} {{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", *ids],
                             stdout=subprocess.PIPE, text=True).stdout
        ips = {}
        for line in out.strip().splitlines():
            name, ip = line.split()
            ips[ip] = self._short(name.lstrip("/"))
        return ips

    def server_names(self) -> dict[str, str]:
        """컨테이너 호스트명(컨테이너 ID 앞 12자리) → "app-1".

        앱은 응답 헤더 X-Server-Id 에 자기 호스트명을 넣는다 (Docker 에서는 컨테이너 ID 앞 12자리).
        이 표로 바꿔야 리포트에 "dd1ce92e5fd7" 대신 "app-1" 이 찍힌다.
        """
        out = subprocess.run(["docker", "ps", "--filter", f"name={self._app_prefix}",
                              "--format", "{{.ID}} {{.Names}}"],
                             stdout=subprocess.PIPE, text=True).stdout
        names = {}
        for line in out.strip().splitlines():
            cid, name = line.split()
            names[cid[:12]] = self._short(name)
        return names

    def _short(self, container_name: str) -> str:
        """'invariscale-app-2' → 'app-2' (프로젝트 이름 앞부분을 떼어 읽기 쉽게)."""
        return container_name.replace(f"{self.cfg.project_name}-", "", 1)
