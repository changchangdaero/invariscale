"""대상 앱을 어떻게 띄우고, 어디로 요청을 보내고, 어느 DB에 붙을지 정하는 설정.

시나리오 파일과의 역할 분담
    시나리오(scenarios/*.yaml) = "무엇을 검사할지"  (요청, 초기 상태, 불변식, 조건)
    설정(invariscale.toml)      = "어떤 앱을 어디서 돌릴지" (compose 파일, 포트, DB 계정)
    시나리오는 기능마다 여러 개, 설정은 프로젝트에 하나다.

값을 정하는 순서
    1) 아래 DEFAULTS (= 지금 저장소의 실험용 앱에 맞춘 값)
    2) 프로젝트 폴더에 invariscale.toml 이 있으면 그 값으로 덮어쓴다
    지금 저장소는 기본값 그대로 동작하므로 invariscale.toml 을 만들 필요가 없다.

invariscale.toml 예시 (필요한 항목만 적으면 된다)

    [app]
    compose_file  = "docker-compose.yml"   # 앱 + nginx + MySQL 을 묶은 compose 파일
    project_name  = "invariscale"          # compose 의 name: 값 (컨테이너 이름 앞부분)
    service       = "app"                  # 서버 수를 늘릴 서비스 이름
    host          = "127.0.0.1"            # 요청을 보낼 주소 (nginx)
    port          = 18080
    health_path   = "/health"              # 서버 준비 확인용 경로 (응답 JSON 에 serverId 필요)
    ready_timeout = 120                    # 서버 N대가 모두 뜰 때까지 기다릴 최대 초
    ready_mode    = "server_id"            # 준비 확인 방법: server_id = health 응답의 serverId 가 N개 보일 때까지
                                           #                container_health = 앱 컨테이너 N개가 healthy 가 될 때까지
                                           #                (health 응답에 서버 이름이 없는 실제 앱용, compose 에 healthcheck 필요)
    keep_db       = false                  # true 면 조건 사이에 DB 볼륨을 지우지 않는다 (초기 데이터 준비가 오래 걸리는 실제 앱용.
                                           # 이때 회차 초기화는 시나리오의 setup 이 전부 맡는다)

    [db]
    host = "127.0.0.1"
    port = 13306
    database = "shop"
    user = "shop"
    password = "shop"
    root_user = "root"                     # DB 쿼리 기록(mysql.general_log)을 읽고 비우는 계정
    root_password = "root"

    [ai]                                   # invariscale new 가 시나리오를 쓸 때 부르는 AI
    provider    = "openai"                 # 지금은 openai 만 지원
    model       = "gpt-5.5"
    api_key_env = "OPENAI_API_KEY"         # API 키를 읽을 환경 변수 이름 (키 자체는 파일에 적지 않는다)
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from invariscale.errors import ScenarioError

CONFIG_FILE = "invariscale.toml"

# 지금 저장소(docker-compose.yml, application.yml)에 맞춘 기본값.
# 예전 runner/stack.py 에 상수로 박혀 있던 값과 같다.
DEFAULTS = {
    "app": {
        "compose_file": "docker-compose.yml",
        "project_name": "invariscale",
        "service": "app",
        "host": "127.0.0.1",
        "port": 18080,
        "health_path": "/health",
        "ready_timeout": 120,
        "ready_mode": "server_id",
        "keep_db": False,
    },
    "db": {
        "host": "127.0.0.1",
        "port": 13306,
        "database": "shop",
        "user": "shop",
        "password": "shop",
        "root_user": "root",
        "root_password": "root",
    },
    "ai": {
        "provider": "openai",
        "model": "gpt-5.5",
        "api_key_env": "OPENAI_API_KEY",
    },
}


@dataclass(frozen=True)
class Config:
    """실행에 필요한 설정 묶음. frozen=True 라서 만든 뒤에는 바뀌지 않는다.

    project_dir   compose 파일과 results/ 폴더의 기준 폴더 (보통 명령을 실행한 현재 폴더)
    compose_file  docker compose -f 로 넘길 파일의 절대 경로
    project_name  compose 프로젝트 이름. 컨테이너 이름이 '<project_name>-<service>-<번호>' 가 된다
    service       서버 수를 늘릴 서비스 이름 (docker compose up --scale <service>=N)
    target        요청을 보낼 (host, port). 실험 구성에서는 nginx 주소다
    health_path   서버 준비 확인 경로
    ready_timeout 서버 N대가 모두 응답할 때까지 기다릴 최대 초
    ready_mode    "server_id" 또는 "container_health" (위 [app] 설명)
    keep_db       True 면 조건 사이에 DB 볼륨을 지우지 않음
    db            앱과 같은 DB 계정 (초기화 SQL 실행, 불변식 채점)
    db_root       root 계정 (mysql.general_log 를 비우고 읽는 데 필요)
    ai            invariscale new 가 쓸 AI 설정 {provider, model, api_key_env}
    """

    project_dir: Path
    compose_file: Path
    project_name: str
    service: str
    target: tuple[str, int]
    health_path: str
    ready_timeout: int
    ready_mode: str
    keep_db: bool
    db: dict
    db_root: dict
    ai: dict


def load(project_dir: Path | None = None) -> Config:
    """기본값에 invariscale.toml(있으면)을 덮어써서 Config 를 만든다.

    인자
        project_dir  기준 폴더. None 이면 현재 작업 폴더.
    반환
        Config
    오류
        ScenarioError  invariscale.toml 문법이 틀렸거나, 모르는 항목이 있을 때.
                       (설정 파일도 사용자가 고쳐야 하는 입력이므로 코드 3으로 본다)
    """
    project_dir = (project_dir or Path.cwd()).resolve()
    merged = {section: dict(values) for section, values in DEFAULTS.items()}

    path = project_dir / CONFIG_FILE
    if path.exists():
        try:
            user = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ScenarioError(f"{CONFIG_FILE} 문법 오류: {e}") from e
        for section, values in user.items():
            # 오타(예: [ap])를 조용히 무시하면 기본값으로 돌아가 엉뚱한 앱을 띄울 수 있으므로 바로 알린다
            if section not in merged:
                raise ScenarioError(f"{CONFIG_FILE}: 알 수 없는 구역 [{section}]")
            for key, value in values.items():
                if key not in merged[section]:
                    raise ScenarioError(f"{CONFIG_FILE}: [{section}] 에 알 수 없는 항목 '{key}'")
                merged[section][key] = value

    app, db = merged["app"], merged["db"]
    return Config(
        project_dir=project_dir,
        compose_file=(project_dir / app["compose_file"]).resolve(),
        project_name=app["project_name"],
        service=app["service"],
        target=(app["host"], int(app["port"])),
        health_path=app["health_path"],
        ready_timeout=int(app["ready_timeout"]),
        ready_mode=str(app["ready_mode"]),
        keep_db=bool(app["keep_db"]),
        # pymysql.connect(**db) 에 그대로 넘길 수 있는 모양으로 만든다
        db=dict(host=db["host"], port=int(db["port"]), user=db["user"],
                password=db["password"], database=db["database"]),
        # general_log 는 mysql 스키마에 있으므로 database 를 mysql 로 둔다
        db_root=dict(host=db["host"], port=int(db["port"]), user=db["root_user"],
                     password=db["root_password"], database="mysql"),
        ai=dict(merged["ai"]),
    )
