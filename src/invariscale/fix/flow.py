"""`invariscale fix` 의 전체 흐름 (패키지 설명의 ①~④).

화면 예
    ✔ 결과 읽음 · 판정: no_guard (C2 1회차) · 경합한 표: product_availability
    ✔ 관련 코드 5개 (OrderApi.java, OrderServiceImpl.java, …)
    ✔ AI 수정안 (gpt-5.5, 1번째)
    ✕ patch 가 적용되지 않음 → ↻ 이유를 붙여 다시
    ✔ patch 적용됨 · 확인 명령 성공 (bash build_fix.sh)

    원인    OrderServiceImpl.process 가 재고를 읽고 → 빼고 → 저장하며 …
    위치    sm-core/…/OrderServiceImpl.java 194~212줄
    수정    …
    주의    …
    수정안  results/…/fix-20261130-…/fix.patch
    → 같은 시나리오로 다시 돌려 위반이 사라지는지 확인하세요 (invariscale run …)

모든 기록(요청문, AI 답 원문, patch, 확인 명령 출력)은 결과 폴더 안 fix-<시각>/ 에 남긴다.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

from invariscale.config import Config
from invariscale.errors import EXIT_PASS, EXIT_VIOLATION, ScenarioError
from invariscale.fix import evidence, locate, prompt
from invariscale.new.ai import JsonChat

MAX_ATTEMPTS = 3


def _git_apply(source: Path, patch: Path, *args: str) -> subprocess.CompletedProcess:
    """git apply 를 소스 폴더에서 실행한다.

    --recount            AI 가 hunk 줄 수를 틀려도 실제 줄로 다시 센다
    --ignore-whitespace  문맥 줄의 공백 차이는 무시한다. 실제 앱 소스는 탭과 공백이 섞여 있는데
                         AI 가 탭을 공백으로 바꿔 쓰면 위치를 못 찾는다 (Shopizer 첫 시도에서 3번 모두 이 이유로 실패)
    """
    return subprocess.run(["git", "-C", str(source), "apply", "--recount", "--ignore-whitespace", "--whitespace=nowarn",
                           *args, str(patch.resolve())],   # git -C 로 폴더를 옮기므로 patch 경로는 절대 경로로
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def run_fix(cfg: Config, *, result_dir: Path, source: Path, check_cmd: str | None, extra_files: list[str],
            keep: bool, echo=print) -> int:
    """`invariscale fix` 본체. 0 = 확인을 통과한 수정안이 나옴, 1 = 못 냄."""
    if not source.is_dir():
        raise ScenarioError(f"소스 폴더가 없습니다: {source}")
    ev = evidence.load(result_dir)
    kind = ev.verdict.get("kind")
    if kind in (None, "pass", "invalid"):
        echo(f"고칠 위반이 없습니다 (판정: {kind}).")
        return EXIT_PASS
    echo(f"✔ 결과 읽음 · 판정: {kind} ({ev.first_condition} {ev.first_round}회차) · "
         f"경합한 표: {', '.join(ev.contested_tables) or '없음'}")

    files = locate.find(source, ev, extra=extra_files)
    if not files:
        raise ScenarioError("관련 코드를 찾지 못했습니다. --file 로 직접 지정해 주세요")
    echo(f"✔ 관련 코드 {len(files)}개 ({', '.join(Path(f.path).name for f in files)})")

    log = result_dir / f"fix-{datetime.now():%Y%m%d-%H%M%S}"
    log.mkdir(parents=True, exist_ok=True)
    message = prompt.user_message(ev, files)
    (log / "prompt.txt").write_text(prompt.SYSTEM + "\n\n---\n\n" + message, encoding="utf-8")
    chat = JsonChat(cfg.ai, prompt.SYSTEM)

    data: dict = {}
    ok = False
    for attempt in range(1, MAX_ATTEMPTS + 1):
        data, raw = chat.write(message)
        (log / f"ai-answer-{attempt}.json").write_text(raw, encoding="utf-8")
        patch_text = str(data.get("patch") or "")
        if not patch_text.strip():
            problem = "patch 가 비어 있다"
        else:
            patch_file = log / f"attempt-{attempt}.patch"
            patch_file.write_text(patch_text if patch_text.endswith("\n") else patch_text + "\n",
                                  encoding="utf-8", newline="\n")
            check = _git_apply(source, patch_file, "--check")
            if check.returncode != 0:
                problem = f"patch 가 소스에 적용되지 않는다 (git apply):\n{check.stderr}"
            else:
                echo(f"✔ AI 수정안 ({cfg.ai['model']}, {attempt}번째) · patch 적용 가능")
                _git_apply(source, patch_file)
                problem = ""
                if check_cmd:
                    r = subprocess.run(check_cmd, shell=True, cwd=cfg.project_dir, capture_output=True,
                                       text=True, encoding="utf-8", errors="replace")
                    (log / f"check-{attempt}.log").write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
                    if r.returncode != 0:
                        problem = f"patch 를 적용하고 확인 명령 '{check_cmd}' 을 실행했더니 실패했다:\n" \
                                  f"{(r.stdout + r.stderr)[-3500:]}"
                    else:
                        echo(f"✔ 확인 명령 성공 ({check_cmd})")
                if not problem:
                    (log / "fix.patch").write_text(patch_file.read_text(encoding="utf-8"), encoding="utf-8",
                                                   newline="\n")
                    if not keep:
                        _git_apply(source, patch_file, "-R")    # 소스는 원래대로 (patch 는 파일로 남김)
                    ok = True
                    break
                _git_apply(source, patch_file, "-R")            # 실패한 patch 는 되돌린다
        echo(f"✕ {attempt}번째 수정안 사용 불가: {problem.splitlines()[0]}")
        if attempt < MAX_ATTEMPTS:
            echo("  ↻ 이유를 붙여 다시")
            message = prompt.feedback_message(problem)

    (log / "usage.json").write_text(json.dumps(chat.usage, ensure_ascii=False), encoding="utf-8")
    if not ok:
        echo(f"✕ {MAX_ATTEMPTS}번 받아도 확인을 통과한 수정안이 없습니다. 기록: {log}")
        return EXIT_VIOLATION

    echo("")
    echo(f"원인    {data.get('cause', '')}")
    for loc in data.get("locations", []) or []:
        # AI 가 객체 대신 "파일:줄 - 이유" 문자열로 줄 때도 있다 — 둘 다 받는다
        if isinstance(loc, dict):
            echo(f"위치    {loc.get('file')} {loc.get('start_line')}~{loc.get('end_line')}줄 — {loc.get('why', '')}")
        else:
            echo(f"위치    {loc}")
    echo(f"수정    {data.get('fix', '')}")
    for r in data.get("risks", []) or []:
        echo(f"주의    {r}")
    echo(f"수정안  {log / 'fix.patch'}" + ("  (소스에 적용된 상태)" if keep else ""))
    echo("→ 고친 앱으로 같은 시나리오를 다시 돌려 위반이 사라지는지 확인하세요 (invariscale run …)")
    return EXIT_PASS
