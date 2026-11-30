"""`invariscale new` 의 전체 흐름을 묶는다 (패키지 설명의 ①~⑤).

화면 (발표자료 슬라이드 9 모양)
    ? 지켜야 할 규칙 › 재고보다 많이 팔리면 안 된다
    ? 검사할 기능(API) › POST /orders
    ? 보낼 데이터 › {"productId": 1}

    ✔ 검사용 환경 준비 (서버 1대)
    ✔ DB 표 구조 읽음 (orders, payment_keys, payments, stock)
    ✔ 예시 요청 1번 실행 · 흐름: stock 읽음 → orders 저장 → stock 변경 → 커밋
    ✔ AI가 시나리오 작성 (gpt-4.1, 1번째)
    ✔ 자동 점검 4/4 통과
      가정: 주문 1건은 재고 1개를 줄인다 · 처음 재고는 1개
    ? 이 시나리오로 저장할까요? (Y/n) › y
    → scenarios/stock_oversell_ai.yaml 저장됨

점검에서 떨어지면 실패 이유를 붙여 AI 에게 다시 쓰게 한다 (최대 MAX_ATTEMPTS 번).
단 점검 3(한 명씩이면 참)이 떨어지면 AI 에게 되돌려 보내지 않고 사람에게 묻는다 — 규칙이 너무 빡빡한 것인지,
앱에 로직 결함이 있는 것인지 도구는 가를 수 없고, AI 에게 되돌리면 결함에 맞춰 규칙을 느슨하게 고칠 수 있다
(new/checks.py 설명). --yes 로 묻지 않고 실행하면 저장하지 않고 초안만 기록 폴더에 남긴다.
모든 과정(재료, 보낸 요청문, AI 원문 답, 점검 결과)은 results/new-<시각>/ 에 남긴다 — 나중에 확인·보고서용.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import yaml

from invariscale import scenario as scenario_mod
from invariscale.config import Config
from invariscale.engine.db import Db
from invariscale.engine.stack import Stack, check_docker
from invariscale.errors import EXIT_PASS, EXIT_VIOLATION, ScenarioError
from invariscale.new import prompt
from invariscale.new.ai import ScenarioWriter
from invariscale.new.checks import run_checks
from invariscale.new.collect import collect

MAX_ATTEMPTS = 3       # AI 에게 쓰게 하는 최대 횟수 (첫 작성 1번 + 고쳐 쓰기 2번)

# 실험 조건은 AI 가 아니라 도구가 정한다 (수작업 시나리오와 같은 값)
FIXED = {"concurrency": 10, "repeat": 30, "warmup_rounds": 5, "pool_total": 30}
CONDITIONS = [
    {"id": "C1", "label": "한 명씩 · 1대", "servers": 1, "concurrent": False},
    {"id": "C2", "label": "동시 · 1대", "servers": 1, "concurrent": True},
    {"id": "C3", "label": "동시 · 3대", "servers": 3, "concurrent": True},
]


def assemble(data: dict, rule: str, request: dict) -> tuple[dict, list[str]]:
    """AI 의 JSON 에 도구가 정한 값을 합쳐 시나리오를 만든다. 형식 문제는 목록으로 돌려준다 (AI 에게 되돌려 줄 말)."""
    problems = []
    for key in ("name", "setup", "invariants"):
        if key not in data:
            problems.append(f"'{key}' 항목이 없다")
    if problems:
        return {}, problems
    scn = {
        "name": data["name"],
        "rule": rule,
        "request": request,
        **FIXED,
        "setup": data.get("setup"),
        "invariants": data.get("invariants"),
        "observe": data.get("observe", []),
        "labels": data.get("labels", {}),
        "conditions": [dict(c) for c in CONDITIONS],
        "assumptions": data.get("assumptions", []),
    }
    try:
        scenario_mod.normalize(scn)
    except ScenarioError as e:
        problems.append(e.message)
        return scn, problems
    for inv in scn["invariants"]:
        if not str(inv["sql"]).lstrip().lower().startswith("select"):
            problems.append(f"불변식 '{inv['name']}' 의 sql 이 SELECT 문이 아니다")
    return scn, problems


def save_scenario(scn: dict, slug: str, out: Path | None, project_dir: Path) -> Path:
    """시나리오를 YAML 로 저장한다. 같은 이름이 있으면 덮어쓰지 않고 _ai, _ai2 … 를 붙인다."""
    if out is None:
        base = project_dir / "scenarios" / f"{slug}.yaml"
        out, n = base, 1
        while out.exists():
            out = base.with_name(f"{slug}_ai{'' if n == 1 else n}.yaml")
            n += 1
    out.parent.mkdir(parents=True, exist_ok=True)
    header = (f"# {scn['name']} — invariscale new 가 AI 로 작성하고 자동 점검 4개를 통과한 시나리오\n"
              f"# 규칙: {scn['rule']}\n"
              f"# 만든 날: {scn['generated']['created']}   모델: {scn['generated']['model']}\n"
              f"# assumptions 는 AI 가 짐작한 것이다. 사실과 다르면 setup/invariants 를 고쳐서 쓴다.\n\n")
    body = yaml.safe_dump(scn, allow_unicode=True, sort_keys=False, width=120)
    out.write_text(header + body, encoding="utf-8", newline="\n")   # Windows 에서도 LF 로 (저장소 규칙)
    return out


def _ask_check3(scn: dict, log_dir: Path, yes: bool, ask, echo) -> str:
    """점검 3 실패 시 사람에게 묻는다. 반환: "keep"(이대로 저장) / "retry"(AI 에게 고쳐 쓰게) / "stop"(중단).

    --yes(묻지 않음)면 "stop" — 사람 없이 규칙을 느슨하게 고치거나 결함 있는 상태로 저장하지 않는다.
    어느 쪽이든 초안을 기록 폴더에 draft.yaml 로 남겨, 사람이 직접 보고 쓸 수 있게 한다.
    """
    draft = log_dir / "draft.yaml"
    draft.write_text(yaml.safe_dump(scn, allow_unicode=True, sort_keys=False), encoding="utf-8")
    echo("  ⚠ 한 명씩 보냈는데 규칙이 깨졌습니다. 둘 중 하나입니다:")
    echo("    1) 앱에 한 명씩 보내도 깨지는 로직 결함이 있다 → 규칙은 맞음, 이대로 저장")
    echo("    2) 규칙이 너무 빡빡하다 → AI 에게 고쳐 쓰게 함")
    echo("    (점검은 정상이라고 믿는 버전의 앱에서 돌려야 합니다. --app-env 로 그 버전을 고르세요)")
    if yes:
        echo(f"  묻지 않는 실행(--yes)이라 저장하지 않습니다. 초안: {draft}")
        return "stop"
    answer = ask("? 어느 쪽인가요? (1 저장 / 2 다시 쓰기 / 그 밖 = 중단) › ").strip()
    if answer == "1":
        return "keep"
    if answer == "2":
        return "retry"
    echo(f"중단했습니다. 초안: {draft}")
    return "stop"


def run_new(cfg: Config, *, rule: str, method: str, path: str, body: dict, app_env: dict,
            out: Path | None, yes: bool, ask=input, echo=print) -> int:
    """`invariscale new` 본체. 반환값이 종료 코드 (0 저장됨, 1 점검 실패·저장 안 함). 오류는 예외로 올린다."""
    request = {"method": method, "path": path, "body": body}
    started = datetime.now()
    log_dir = cfg.project_dir / "results" / f"new-{started:%Y%m%d-%H%M%S}"
    log_dir.mkdir(parents=True, exist_ok=True)

    check_docker()
    stack = Stack(cfg)
    try:
        # ② 재료 수집 — 서버 1대, 쿼리 기록 켬
        stack.up(1, app_env, FIXED["pool_total"], sql_log=True)
        ip_names = stack.server_ips()
        echo("✔ 검사용 환경 준비 (서버 1대)")
        db, root = Db(**cfg.db), Db(**cfg.db_root)
        try:
            m = collect(cfg, db, root, ip_names, rule, method, path, body)
            echo(f"✔ DB 표 구조 읽음 ({', '.join(m.schema)})")
            echo(f"✔ 예시 요청 1번 실행 · 흐름: {m.flow_text or '(SQL 없음)'}")
            (log_dir / "materials.json").write_text(
                json.dumps(m.__dict__, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

            # ③ AI 작성 + ④ 자동 점검, 떨어지면 이유를 붙여 다시
            # 요청문은 AI 를 부르기 전에 저장한다 — 키가 없어도 이 파일을 보고 사람이 직접 쓰거나 다른 AI 에 붙여 넣을 수 있게
            message = prompt.user_message(m)
            (log_dir / "prompt.txt").write_text(prompt.SYSTEM + "\n\n---\n\n" + message, encoding="utf-8")
            writer = ScenarioWriter(cfg.ai, prompt.SYSTEM)
            scn, checks, data = None, [], {}
            for attempt in range(1, MAX_ATTEMPTS + 1):
                data, raw = writer.write(message)
                (log_dir / f"ai-answer-{attempt}.json").write_text(raw, encoding="utf-8")
                scn, problems = assemble(data, rule, request)
                if problems:
                    echo(f"✕ AI 답 형식 오류 ({attempt}번째): {problems[0]}")
                else:
                    echo(f"✔ AI가 시나리오 작성 ({cfg.ai['model']}, {attempt}번째)")
                    checks = run_checks(cfg, db, root, ip_names, scn)
                    passed = sum(c.ok for c in checks if c.ok)
                    (log_dir / f"checks-{attempt}.json").write_text(
                        json.dumps([c.__dict__ for c in checks], ensure_ascii=False, indent=2), encoding="utf-8")
                    failed = [c for c in checks if not c.ok]
                    if not failed:
                        echo(f"✔ 자동 점검 {passed}/4 통과")
                        break
                    f = failed[0]
                    echo(f"✕ 자동 점검 {passed}/4 — 점검 {f.number}({f.name}) 실패: {f.detail}")
                    if f.number == 3:
                        decision = _ask_check3(scn, log_dir, yes, ask, echo)
                        if decision == "stop":
                            return EXIT_VIOLATION
                        if decision == "keep":
                            # 규칙은 맞고 앱이 틀렸다 → 점검 3 만 건너뛰고 점검 4(헐렁한 규칙)는 다시 확인한다
                            checks = run_checks(cfg, db, root, ip_names, scn, skip_sequential=True)
                            (log_dir / f"checks-{attempt}-human.json").write_text(
                                json.dumps([c.__dict__ for c in checks], ensure_ascii=False, indent=2), encoding="utf-8")
                            failed = [c for c in checks if not c.ok]
                            if not failed:
                                echo("✔ 자동 점검 4/4 (점검 3 은 사람 판단으로 건너뜀)")
                                break
                            f = failed[0]
                            echo(f"✕ 점검 {f.number}({f.name}) 실패: {f.detail}")
                    problems = [f"자동 점검 {f.number}({f.name}) 실패: {f.detail}"]
                if attempt < MAX_ATTEMPTS:
                    echo("  ↻ 이유를 붙여 다시 작성")
                    message = prompt.feedback_message(problems)
            else:
                echo(f"✕ {MAX_ATTEMPTS}번 써도 점검을 통과하지 못했습니다. 기록: {log_dir}")
                return EXIT_VIOLATION
        finally:
            db.close()
            root.close()
    finally:
        stack.down()

    # ⑤ 개발자 확인
    for a in scn.get("assumptions", []):
        echo(f"  가정: {a}")
    scn["generated"] = {
        "created": f"{started:%Y-%m-%d %H:%M}",
        "provider": cfg.ai["provider"],
        "model": cfg.ai["model"],
        "attempts": writer.usage["calls"],
        "tokens": {"input": writer.usage["input_tokens"], "output": writer.usage["output_tokens"]},
        "checks": [f"{c.number} {c.name}: 통과" + (f" ({c.detail})" if c.detail else "") for c in checks],
        "log_dir": str(log_dir),
    }
    if not yes:
        answer = ask("? 이 시나리오로 저장할까요? (Y/n) › ").strip().lower()
        if answer not in ("", "y", "yes", "ㅛ"):
            echo(f"저장하지 않았습니다. 기록: {log_dir}")
            return EXIT_VIOLATION
    slug = str(data.get("slug") or "scenario").strip().lower().replace(" ", "_").replace("-", "_") or "scenario"
    saved = save_scenario(scn, slug, out, cfg.project_dir)
    try:
        shown = saved.relative_to(cfg.project_dir)
    except ValueError:
        shown = saved
    echo(f"→ {shown} 저장됨")
    return EXIT_PASS
