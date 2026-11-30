"""시나리오 파일(YAML)을 읽고, 실행 전에 잡을 수 있는 오류를 미리 걸러 낸다.

왜 미리 검사하나
    조건 하나를 돌리려면 Docker로 서버를 띄우는 데만 수십 초가 걸린다.
    필수 항목이 빠진 걸 2분 뒤에 알게 되면 시간이 아깝다.
    그래서 Docker를 건드리기 전에 형식부터 확인한다.
    (SQL 문법처럼 DB가 있어야 알 수 있는 오류는 engine/db.py 가 실행 중에 ScenarioError 로 바꾼다)

시나리오 파일 모양 (scenarios/stock_oversell.yaml 참고)

    name: 재고 초과 판매            # 필수. 리포트 제목
    rule: 재고보다 많이 팔리면 안 된다  # 선택. 사람이 읽는 규칙 한 줄
    request:                       # 필수. 매 회차 보낼 요청 하나
      method: POST
      path: /orders
      body: {"productId": 1}
    concurrency: 10                # 필수. 회차당 보낼 요청 수
    repeat: 30                     # 필수. 조건마다 반복할 회차 수
    warmup_rounds: 5               # 선택(기본 0). 기록하지 않는 예열 회차 수
    pool_total: 30                 # 필수. 모든 서버의 DB 연결 풀 합계 (서버 수와 무관하게 고정)
    setup: [SQL, ...]              # 필수. 매 회차 시작 전에 실행할 초기화 SQL
    invariants:                    # 필수. 매 회차 끝에 확인할 규칙. 결과가 1(참)이면 통과
      - {name: ..., sql: ...}
    observe:                       # 선택. 리포트에 같이 보여 줄 값
      - {name: ..., sql: ...}
    labels:                        # 선택. 표 이름 → 화면에 쓸 말 (증거 줄을 "재고 읽음"처럼 보여 주려고)
      stock: 재고
    conditions:                    # 필수. 실험 조건
      - {id: C1, label: "순차 · 1대", servers: 1, concurrent: false}
"""
from __future__ import annotations

from pathlib import Path

import yaml

from invariscale.errors import ScenarioError


def load(path: Path, *, repeat: int | None = None, concurrency: int | None = None,
         only: str | None = None, jitter_ms: float | None = None) -> tuple[dict, list[dict]]:
    """시나리오를 읽고 검사한 뒤, 명령 옵션으로 덮어쓴다.

    인자
        path         시나리오 YAML 경로
        repeat       --repeat 값. 주면 시나리오의 repeat 대신 쓴다
        concurrency  --concurrency 값. 주면 시나리오의 concurrency 대신 쓴다 (재현율 실험용)
        only         --only 값 ("C2,C3"). 주면 그 조건만 돌린다
        jitter_ms    --jitter 값. 동시 조건에서 요청마다 0~jitter_ms 밀리초 무작위로 늦게 보낸다
    반환
        (시나리오 dict, 실제로 돌릴 조건 목록)
    오류
        ScenarioError  파일이 없거나, YAML 문법이 틀렸거나, 필수 항목·값이 잘못됐을 때
    """
    if not path.exists():
        raise ScenarioError(f"시나리오 파일이 없습니다: {path}")
    try:
        scn = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ScenarioError(f"YAML 문법 오류 ({path.name}): {e}") from e
    if not isinstance(scn, dict):
        raise ScenarioError(f"시나리오 파일의 최상위가 항목 목록(key: value)이 아닙니다: {path.name}")

    # 옵션 덮어쓰기는 검사 전에 한다. 그래야 덮어쓴 값도 같은 규칙으로 검사된다.
    if repeat is not None:
        scn["repeat"] = repeat
    if concurrency is not None:
        scn["concurrency"] = concurrency
    if jitter_ms is not None:
        scn["jitter_ms"] = jitter_ms

    normalize(scn)

    conditions = scn["conditions"]
    if only:
        wanted = [x.strip() for x in only.split(",") if x.strip()]
        known = {c["id"] for c in conditions}
        unknown = [x for x in wanted if x not in known]
        if unknown:
            # 오타(--only C9)를 조용히 무시하면 '아무것도 안 돌리고 통과'가 되므로 막는다
            raise ScenarioError(f"--only 에 없는 조건: {', '.join(unknown)} (가능: {', '.join(sorted(known))})")
        # 사용자가 적은 순서가 아니라 시나리오에 적힌 순서(C1 → C2 → C3)를 지킨다.
        # 판정은 '처음 깨진 조건'을 보므로 순서가 바뀌면 판정이 달라질 수 있다.
        conditions = [c for c in conditions if c["id"] in wanted]
    return scn, conditions


def normalize(scn: dict) -> dict:
    """선택 항목에 기본값을 채우고 형식을 검사한다. 파일에서 읽은 시나리오와 AI 가 만든 시나리오가 함께 쓴다.

    반환: 같은 dict (제자리에서 바뀐다). 형식이 틀리면 ScenarioError.
    """
    scn.setdefault("warmup_rounds", 0)
    scn.setdefault("observe", [])
    scn.setdefault("labels", {})
    scn.setdefault("jitter_ms", 0)       # 도착 간격 실험용. 0 = 모든 요청이 같은 순간에 출발
    scn.setdefault("expected_rejections", None)   # 정상 거절로 볼 HTTP 코드 (예: [409]). None = 기본 규칙 (verdict.py)
    _validate(scn)
    return scn


def _validate(scn: dict) -> None:
    """필수 항목과 값의 범위를 확인한다. 문제가 있으면 어디가 틀렸는지 담아 ScenarioError."""
    for key in ("name", "request", "concurrency", "repeat", "pool_total", "setup", "invariants", "conditions"):
        if key not in scn:
            raise ScenarioError(f"필수 항목 '{key}' 가 없습니다")

    req = scn["request"]
    if not isinstance(req, dict):
        raise ScenarioError("request 는 method, path, body 를 가진 항목이어야 합니다")
    for key in ("method", "path"):
        if key not in req:
            raise ScenarioError(f"request.{key} 가 없습니다")
    req.setdefault("body", {})
    prep = req.get("prepare")
    if prep is not None:
        # 요청마다 먼저 실행할 준비 단계 (예: 장바구니 만들기) — engine/sender.py 의 _prepare 참고
        if not isinstance(prep, dict) or "method" not in prep or "path" not in prep:
            raise ScenarioError("request.prepare 에는 method 와 path 가 있어야 합니다")
        if "save" in prep and not isinstance(prep["save"], dict):
            raise ScenarioError("request.prepare.save 는 '이름: 응답 JSON 경로' 목록이어야 합니다")
    if not isinstance(req.get("prepare_all_first", False), bool):
        raise ScenarioError("request.prepare_all_first 는 true 또는 false 여야 합니다")
    if req.get("prepare_all_first") and not prep:
        raise ScenarioError("request.prepare_all_first 는 request.prepare 가 있을 때만 쓸 수 있습니다")

    er = scn.get("expected_rejections")
    if er is not None and (not isinstance(er, list) or not all(isinstance(x, int) and 400 <= x < 600 for x in er)):
        raise ScenarioError("expected_rejections 는 HTTP 오류 코드 목록이어야 합니다 (예: [409])")

    for key in ("concurrency", "repeat", "pool_total"):
        if not isinstance(scn[key], int) or scn[key] < 1:
            raise ScenarioError(f"{key} 는 1 이상의 정수여야 합니다 (지금: {scn[key]!r})")
    if not isinstance(scn["warmup_rounds"], int) or scn["warmup_rounds"] < 0:
        raise ScenarioError("warmup_rounds 는 0 이상의 정수여야 합니다")
    if not isinstance(scn["jitter_ms"], (int, float)) or scn["jitter_ms"] < 0:
        raise ScenarioError("jitter_ms 는 0 이상의 숫자여야 합니다")

    if not isinstance(scn["setup"], list) or not all(isinstance(s, str) for s in scn["setup"]):
        raise ScenarioError("setup 은 SQL 문장 목록이어야 합니다")

    labels = scn["labels"]
    if not isinstance(labels, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in labels.items()):
        raise ScenarioError("labels 는 '표 이름: 화면에 쓸 말' 목록이어야 합니다 (예: stock: 재고)")
    # SQL 기록의 표 이름은 소문자로 비교하므로 키도 소문자로 맞춘다
    scn["labels"] = {k.lower(): v for k, v in labels.items()}

    # invariants 와 observe 는 모양이 같다: {name, sql} 목록
    for key in ("invariants", "observe"):
        items = scn[key]
        if not isinstance(items, list) or (key == "invariants" and not items):
            raise ScenarioError(f"{key} 는 {{name, sql}} 항목이 하나 이상 있는 목록이어야 합니다")
        names = set()
        for i, item in enumerate(items):
            if not isinstance(item, dict) or "name" not in item or "sql" not in item:
                raise ScenarioError(f"{key}[{i}] 에 name 과 sql 이 모두 있어야 합니다")
            # 이름이 겹치면 위반 횟수 집계(by_invariant)가 섞인다
            if item["name"] in names:
                raise ScenarioError(f"{key} 의 이름이 겹칩니다: {item['name']}")
            names.add(item["name"])

    conds = scn["conditions"]
    if not isinstance(conds, list) or not conds:
        raise ScenarioError("conditions 는 조건이 하나 이상 있는 목록이어야 합니다")
    ids = set()
    for i, c in enumerate(conds):
        for key in ("id", "label", "servers", "concurrent"):
            if not isinstance(c, dict) or key not in c:
                raise ScenarioError(f"conditions[{i}] 에 '{key}' 가 없습니다")
        if not isinstance(c["servers"], int) or c["servers"] < 1:
            raise ScenarioError(f"conditions[{i}].servers 는 1 이상의 정수여야 합니다")
        if c["id"] in ids:
            raise ScenarioError(f"conditions 의 id 가 겹칩니다: {c['id']}")
        ids.add(c["id"])
        # 연결 풀은 서버마다 pool_total / 서버 수 로 나눠 준다. 0이 되면 앱이 DB에 못 붙는다.
        if scn["pool_total"] // c["servers"] < 1:
            raise ScenarioError(f"pool_total({scn['pool_total']}) 이 서버 수({c['servers']})보다 작습니다")
