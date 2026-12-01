"""`invariscale` 명령의 입구. 옵션을 읽고, 실행하고, 결과를 보여 주고, 종료 코드를 정한다.

사용 예
    invariscale run scenarios/stock_oversell.yaml
    invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=sync
    invariscale run scenarios/stock_oversell.yaml --repeat 10 --only C2,C3
    invariscale run scenarios/stock_oversell.yaml --concurrency 2        # 재현율 실험

처리 순서 (cmd_run)
    1) 설정 읽기         config.load()        — 기본값 + invariscale.toml
    2) 시나리오 읽기·검사  scenario.load()      — Docker 를 띄우기 전에 형식 오류를 먼저 잡는다
    3) 실행              runner.run_scenario() — 진행 상황은 아래 '화면 방식'에 따라 보여 준다
    4) 리포트 만들기·저장  report_txt.render(), files.save()  — report.txt 는 화면 방식과 상관없이 항상 저장
    5) 화면 출력 후 종료 코드 반환 (errors.py 의 표: 0 통과, 1 위반, 2 환경, 3 시나리오, 130 중단)

화면 방식 (셋 중 하나)
    기본         상황별 결과표를 제자리에서 갱신 + 끝나면 판정 요약 (output/terminal.py, 슬라이드 13 모양)
    --verbose    회차마다 한 줄 + 끝나면 자세한 리포트 전체 (1단계 이전과 같은 출력, 디버깅용)
    --json       진행 표시 없이, 끝나면 요약 JSON 만 표준 출력에 (CI 나 다른 프로그램이 읽을 때)

이 파일은 '연결'만 한다. 실행 로직은 engine/, 판정은 verdict.py, 보여 주기는 output/ 에 있다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

from invariscale import __version__, config, scenario
from invariscale.engine.runner import run_scenario
from invariscale.model import KIND_INVALID
from invariscale.errors import (EXIT_ENV, EXIT_INTERRUPTED, EXIT_PASS, EXIT_SCENARIO, EXIT_VIOLATION, EnvError,
                                InvariScaleError, ScenarioError)
from invariscale.output import files, progress, report_txt, terminal


def _build_parser() -> argparse.ArgumentParser:
    """명령과 옵션 정의. `invariscale --help`, `invariscale run --help` 에 그대로 보인다."""
    p = argparse.ArgumentParser(
        prog="invariscale",
        description="서버 여러 대에서만 드러나는 동시성 결함을 배포 전에 재현하고 원인 종류를 판정합니다.",
    )
    p.add_argument("--version", action="version", version=f"invariscale {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<명령>")
    sub.required = True

    run = sub.add_parser(
        "run", help="시나리오를 조건(C1/C2/C3)마다 반복 실행하고 판정합니다",
        description="종료 코드: 0 통과 · 1 위반 발견 · 2 실행 환경 오류 · 3 시나리오 오류",
    )
    run.add_argument("scenario", type=Path, help="시나리오 파일 (예: scenarios/stock_oversell.yaml)")
    run.add_argument("--app-env", action="append", default=[], metavar="K=V",
                     help="대상 앱에 넘길 환경 변수. 여러 번 쓸 수 있음 (예: --app-env LOCK_MODE=sync)")
    run.add_argument("--repeat", type=int, metavar="N", help="조건마다 반복할 회차 수 (시나리오 값 대신)")
    run.add_argument("--concurrency", type=int, metavar="N",
                     help="회차당 동시 요청 수 (시나리오 값 대신, 재현율 실험용)")
    run.add_argument("--jitter", type=float, metavar="MS",
                     help="도착 간격 실험: 요청마다 0~MS 밀리초 무작위로 늦게 보낸다 (기본 0 = 같은 순간)")
    run.add_argument("--only", metavar="C2,C3", help="이 조건만 실행 (쉼표로 구분)")
    run.add_argument("--out", type=Path, metavar="DIR", help="결과 폴더 (기본: results/<시나리오>-<시각>)")
    run.add_argument("--no-sql-log", action="store_true",
                     help="DB 쿼리 기록을 끈다 (경합 증거는 없어지지만 기록에 따른 타이밍 영향을 없앰)")
    view = run.add_mutually_exclusive_group()          # 화면 방식은 하나만 고를 수 있다
    view.add_argument("--verbose", action="store_true", help="회차별 로그와 자세한 리포트 전체를 출력")
    view.add_argument("--json", action="store_true", help="결과 요약을 JSON 으로만 출력 (CI·자동화용)")
    run.set_defaults(func=cmd_run)

    new = sub.add_parser(
        "new", help="규칙 한 줄로 시나리오 파일을 만듭니다 (AI 작성 + 자동 점검 4개)",
        description="질문 3개(규칙, API, 보낼 데이터)에 답하면 AI 가 시나리오를 쓰고, 자동 점검을 통과하면 저장합니다. "
                    "종료 코드: 0 저장됨 · 1 점검 실패/저장 안 함 · 2 환경·AI 오류 · 3 입력 오류",
    )
    new.add_argument("--rule", help="지켜야 할 규칙 한 줄 (주지 않으면 물어봄)")
    new.add_argument("--api", metavar="'POST /orders'", help="검사할 API (주지 않으면 물어봄)")
    new.add_argument("--body", metavar="JSON", help="보낼 데이터, 예: '{\"productId\": 1}' (주지 않으면 물어봄)")
    new.add_argument("--app-env", action="append", default=[], metavar="K=V", help="대상 앱에 넘길 환경 변수")
    new.add_argument("--model", help="AI 모델 (invariscale.toml 의 [ai] model 대신)")
    new.add_argument("--out", type=Path, help="저장할 파일 (기본: scenarios/<AI가 정한 이름>.yaml)")
    new.add_argument("--yes", action="store_true", help="저장 확인 질문을 건너뜀 (점검 4개는 그대로 통과해야 함)")
    new.set_defaults(func=cmd_new)

    fix = sub.add_parser(
        "fix", help="검사 결과와 앱 소스로 AI 가 고칠 위치·수정안(patch)을 냅니다",
        description="결과 폴더(invariscale run --out)의 증거와 소스 코드를 AI 에 주고, 고칠 위치와 patch 를 받습니다. "
                    "patch 가 적용되는지, --check 명령(빌드 등)이 성공하는지 확인하고, 실패하면 이유를 붙여 다시 받습니다. "
                    "종료 코드: 0 수정안 나옴 · 1 못 냄 · 2 환경·AI 오류 · 3 입력 오류",
    )
    fix.add_argument("result_dir", type=Path, help="invariscale run 의 결과 폴더")
    fix.add_argument("--source", type=Path, required=True, help="앱 소스 폴더 (patch 경로의 기준)")
    fix.add_argument("--check", metavar="CMD", help="patch 를 적용한 뒤 실행할 확인 명령 (예: 빌드). 실패하면 AI 에 되돌려 줌")
    fix.add_argument("--file", action="append", default=[], metavar="PATH", help="AI 에 꼭 보여 줄 소스 파일 (소스 기준 경로)")
    fix.add_argument("--model", help="AI 모델 (invariscale.toml 의 [ai] model 대신)")
    fix.add_argument("--keep", action="store_true", help="확인을 통과한 patch 를 소스에 적용한 채로 둠 (기본: 되돌림)")
    fix.set_defaults(func=cmd_fix)

    demo = sub.add_parser(
        "demo", help="시연용: 규칙 한 문장 → AI 시나리오 → 바로 검사까지 한 번에 (실험용 앱)",
        description="규칙 한 문장만 입력하면 AI 가 시나리오를 쓰고(자동 점검 통과), 이어서 세 조건 검사까지 돌립니다. "
                    "검사할 API 와 데이터는 실험용 앱의 주문 API 로 자동으로 정해집니다. "
                    "버전: sync(synchronized, 기본) · none(막는 장치 없음) · early(잠금이 일찍 풀림) · ok(DB가 막음, 정상) · bug(재고 확인 누락)",
    )
    demo.add_argument("rule", nargs="?", help="지켜야 할 규칙 한 문장 (주지 않으면 물어봄)")
    demo.add_argument("--version", dest="demo_version", choices=sorted(DEMO_VERSIONS), default="sync",
                      help="실험용 앱의 버전 (기본 sync = synchronized)")
    demo.add_argument("--repeat", type=int, default=3, metavar="N", help="조건마다 반복할 회차 수 (기본 3, 시연용)")
    demo.set_defaults(func=cmd_demo)
    return p


def cmd_fix(args: argparse.Namespace) -> int:
    """`invariscale fix` 처리 (fix/flow.py)."""
    from invariscale.fix.flow import run_fix

    cfg = config.load()
    if args.model:
        cfg.ai["model"] = args.model
    return run_fix(cfg, result_dir=args.result_dir, source=args.source, check_cmd=args.check,
                   extra_files=args.file, keep=args.keep)


# 시연(invariscale demo)에서 고를 수 있는 실험용 앱 버전 → 앱의 LOCK_MODE 값
# 쉬운 이름으로 고르게 하고, 앱 내부 이름(LOCK_MODE)은 숨긴다 — 시연 때 옵션을 외우지 않아도 되게.
DEMO_VERSIONS = {
    "sync": ("sync", "synchronized (잠금이 서버 안에서만 통함)"),
    "none": ("none", "막는 장치 없음"),
    "early": ("sync_in_tx", "잠금이 일찍 풀림 (트랜잭션 안 synchronized)"),
    "ok": ("cond", "DB가 직접 막음 (정상)"),
    "bug": ("nocheck", "재고 확인 누락 (한 명씩도 깨지는 버그)"),
}
# 시연용 기본 입력: 실험용 앱의 주문 API. 실제 앱에서는 사용자가 정하지만, 시연에서는 자동으로 채운다.
DEMO_API = ("POST", "/orders")
DEMO_BODY = {"productId": 1}
DEMO_RULE = "재고보다 많이 팔리면 안 된다"


def _parse_app_env(items: list[str]) -> dict[str, str]:
    """["LOCK_MODE=sync", ...] → {"LOCK_MODE": "sync"}. '=' 가 없으면 ScenarioError."""
    env = {}
    for kv in items:
        if "=" not in kv:
            raise ScenarioError(f"--app-env 는 K=V 모양이어야 합니다: {kv}")
        k, v = kv.split("=", 1)
        env[k] = v
    return env


def _default_out_dir(cfg: config.Config, scenario_file: Path, app_env: dict, started: datetime) -> Path:
    """기본 결과 폴더: results/<시나리오 파일 이름>-<날짜-시각>[-<앱 환경 값들>].

    예) results/stock_oversell-20261128-153012-sync
    폴더 이름만 보고 어떤 시나리오를 어떤 버전으로 언제 돌렸는지 알 수 있게 한다.
    """
    # 값에 '/', ':' 같은 문자가 있으면 (예: SHOPIZER_IMAGE=invariscale/shopizer:3.2.0-syncfix)
    # 폴더가 여러 단으로 쪼개지거나 Windows 에서 만들 수 없는 이름이 된다 → 영문·숫자·.-_ 만 남긴다
    import re
    tag = "-".join(re.sub(r"[^0-9A-Za-z._-]+", "_", v) for v in app_env.values())
    name = f"{scenario_file.stem}-{started:%Y%m%d-%H%M%S}" + (f"-{tag}" if tag else "")
    return cfg.project_dir / "results" / name


def cmd_run(args: argparse.Namespace) -> int:
    """`invariscale run` 처리. 반환값이 종료 코드다 (모듈 설명의 처리 순서)."""
    started = datetime.now()
    cfg = config.load()
    app_env = _parse_app_env(args.app_env)
    scn, conditions = scenario.load(args.scenario, repeat=args.repeat,
                                    concurrency=args.concurrency, only=args.only, jitter_ms=args.jitter)

    # 화면 방식에 따라 진행 상황을 받을 함수를 고른다
    table = None
    if args.json:
        on_event = None                                   # JSON 만 출력할 때는 진행 표시를 하지 않는다
    elif args.verbose:
        on_event = progress.line_printer(scn["repeat"])
    else:
        table = terminal.LiveTable(scn, conditions)
        on_event = table

    kwargs = {"on_event": on_event} if on_event else {}
    result = run_scenario(scn, conditions, cfg, app_env=app_env, sql_log=not args.no_sql_log, **kwargs)

    out = args.out or _default_out_dir(cfg, args.scenario, app_env, started)
    result.meta["scenario_file"] = str(args.scenario)
    result.meta["out_dir"] = str(out)
    text = report_txt.render(result)
    files.save(out, result, text)                         # report.txt 는 항상 저장
    # 종료 코드: 위반 1, 통과 0, 검사 무효 3 (요청이 하나도 처리되지 않음 — 시나리오를 고쳐야 함)
    if result.verdict.kind == KIND_INVALID:
        code = EXIT_SCENARIO
    else:
        code = EXIT_VIOLATION if result.verdict.violated else EXIT_PASS

    if args.json:
        print(files.summary_json(result))
    elif args.verbose:
        print()
        print(text)
        print(f"\n결과 저장: {out}")
    else:
        table.finish()
        print(terminal.render_summary(result, table.style, code))
    return code


def cmd_new(args: argparse.Namespace) -> int:
    """`invariscale new` 처리. 질문 3개를 받고(옵션으로 줬으면 그 값) new/flow.py 에 넘긴다."""
    import json

    from invariscale.new.flow import run_new

    cfg = config.load()
    if args.model:
        cfg.ai["model"] = args.model     # Config 는 frozen 이지만 ai dict 안의 값은 바꿀 수 있다

    def ask_or(value: str | None, question: str) -> str:
        """옵션으로 받은 값이 있으면 그대로 보여 주고, 없으면 물어본다."""
        if value:
            print(f"? {question} › {value}")
            return value
        answer = input(f"? {question} › ").strip()
        if not answer:
            raise ScenarioError(f"'{question}' 에 답이 없습니다")
        return answer

    rule = ask_or(args.rule, "지켜야 할 규칙")
    api = ask_or(args.api, "검사할 기능(API)")
    body_text = ask_or(args.body, "보낼 데이터")
    print()

    parts = api.split(None, 1)
    if len(parts) != 2 or not parts[1].startswith("/"):
        raise ScenarioError(f"API 는 'POST /orders' 모양이어야 합니다: {api}")
    try:
        body = json.loads(body_text)
    except json.JSONDecodeError as e:
        raise ScenarioError(f"보낼 데이터가 JSON 이 아닙니다: {e}") from e
    return run_new(cfg, rule=rule, method=parts[0].upper(), path=parts[1], body=body,
                   app_env=_parse_app_env(args.app_env), out=args.out, yes=args.yes)


def _demo_ask(prompt: str) -> str:
    """시연에서 쓰는 질문 함수. 점검 ③ 의 '어느 쪽인가요?'만 사람에게 묻고, 마지막 저장 확인은 자동으로 '예'.

    왜: 시연 흐름은 '규칙 → 시나리오 → 바로 검사'라서 저장 여부를 따로 물을 이유가 없다.
    입력이 끝나 있으면(파이프로 답을 넣은 경우 등) 빈 답으로 보고 중단 쪽으로 처리한다.
    """
    if "저장할까요" in prompt:
        print(prompt + "y (시연: 자동)")
        return "y"
    try:
        return input(prompt)
    except EOFError:
        return ""


def cmd_demo(args: argparse.Namespace) -> int:
    """`invariscale demo` 처리 — 시연용 한 줄 명령.

    하는 일 (사람은 규칙 한 문장만 입력):
      1. 규칙을 받는다 (인자로 줬으면 그대로, 없으면 물어봄. 그냥 Enter 면 기본 규칙)
      2. 검사할 API 와 데이터는 실험용 앱의 주문 API 로 자동으로 정한다 (DEMO_API, DEMO_BODY)
      3. invariscale new 와 같은 흐름으로 AI 가 시나리오를 쓰고 자동 점검 4개를 돌린다
         (bug 버전이면 점검 ③ 이 실패하므로 사람에게 묻는 화면이 그대로 나온다)
      4. 저장된 시나리오로 바로 invariscale run 과 같은 검사를 돌린다
    왜 따로 두나: new → 파일 경로 기억 → run + 옵션 입력은 시연 중에 너무 복잡하다.
    실제 사용자의 자연어 검사(check)는 앱 코드에서 API 를 찾아야 해서 별도 작업으로 만든다.
    """
    import argparse as _ap

    from invariscale.new.flow import run_new

    cfg = config.load()
    lock_mode, label = DEMO_VERSIONS[args.demo_version]
    print(f"InvariScale 시연 · 실험용 앱 버전: {label}")
    print()

    rule = args.rule
    if not rule:
        rule = input(f"? 무엇을 검사할까요? 규칙을 한 문장으로 (Enter = '{DEMO_RULE}') › ").strip() or DEMO_RULE
    else:
        print(f"? 지켜야 할 규칙 › {rule}")
    print(f"? 검사할 기능(API) › {DEMO_API[0]} {DEMO_API[1]}   (실험용 앱의 주문 API, 자동)")
    print(f"? 보낼 데이터 › {json.dumps(DEMO_BODY, ensure_ascii=False)}   (자동)")
    print()

    started = datetime.now()
    scenario_file = cfg.project_dir / "results" / "demo" / f"scenario-{started:%Y%m%d-%H%M%S}.yaml"
    code = run_new(cfg, rule=rule, method=DEMO_API[0], path=DEMO_API[1], body=dict(DEMO_BODY),
                   app_env={"LOCK_MODE": lock_mode}, out=scenario_file,
                   yes=args.demo_version != "bug",      # bug 버전은 점검 ③ 의 사람 확인 화면을 보여 주려고 묻는다
                   ask=_demo_ask)
    if code != EXIT_PASS:
        return code

    print()
    print(f"▶ 이어서 검사합니다 · 세 조건 × {args.repeat}회")
    print()
    run_args = _ap.Namespace(scenario=scenario_file, app_env=[f"LOCK_MODE={lock_mode}"], repeat=args.repeat,
                             concurrency=None, jitter=None, only=None,
                             out=scenario_file.parent / f"result-{started:%Y%m%d-%H%M%S}", no_sql_log=False,
                             verbose=False, json=False)
    return cmd_run(run_args)


def _load_dotenv(path: Path) -> None:
    """현재 폴더의 .env 파일(KEY=VALUE 줄들)을 환경 변수로 읽어 둔다. 이미 설정된 환경 변수는 덮어쓰지 않는다.

    API 키를 시스템 환경 변수 대신 프로젝트 폴더에 두고 싶을 때 쓴다.
    .env 는 .gitignore 에 들어 있어서 저장소에 올라가지 않는다. 키 값을 화면이나 로그에 찍지 않는다.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def main(argv: list[str] | None = None) -> int:
    """명령 입구. 오류 종류에 따라 종료 코드를 정해 돌려준다 (pyproject 의 invariscale 명령이 부름)."""
    # 현재 폴더부터 위로 올라가며 처음 만나는 .env 를 읽는다
    # (예: experiments/shopizer 에서 실행해도 저장소 맨 위의 .env 에 둔 API 키를 쓰게)
    for folder in (Path.cwd(), *Path.cwd().parents):
        if (folder / ".env").is_file():
            _load_dotenv(folder / ".env")
            break
    # Windows 터미널 기본 인코딩(cp949)은 ✓ ✗ ─ 같은 글자를 못 찍어 오류가 난다.
    # 출력을 UTF-8 로 고정해서 PYTHONIOENCODING 을 따로 켜지 않아도 되게 한다.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # Windows 의 기본 콘솔은 색·커서 이동 코드(ESC[…)를 그대로 글자로 찍는다.
    # 빈 명령을 한 번 실행하면 콘솔의 '가상 터미널 처리'가 켜져서 이 코드들이 동작한다 (알려진 방법).
    if os.name == "nt":
        os.system("")

    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ScenarioError as e:
        print(f"✕ 시나리오 오류: {e.message}", file=sys.stderr)
        return EXIT_SCENARIO
    except EnvError as e:
        print(f"✕ 실행 환경 오류: {e.message}", file=sys.stderr)
        return EXIT_ENV
    except InvariScaleError as e:
        print(f"✕ {e.message}", file=sys.stderr)
        return e.exit_code
    except KeyboardInterrupt:
        # 실행 중이던 환경은 runner 의 finally 에서 이미 내렸다
        print("\n중단됨 (실행 환경을 정리했습니다)", file=sys.stderr)
        return EXIT_INTERRUPTED
    except Exception:
        # 예상하지 못한 오류(도구의 버그). 파이썬 기본 종료 코드는 1 이라 '위반 발견'과 구분이 안 되므로
        # 2 로 돌려준다. 원인을 찾을 수 있게 전체 추적 정보는 그대로 보여 준다.
        traceback.print_exc()
        print("✕ 도구 내부 오류 (위 추적 정보를 확인하세요)", file=sys.stderr)
        return EXIT_ENV


if __name__ == "__main__":
    sys.exit(main())
