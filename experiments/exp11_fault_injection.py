"""실험 11: LLM 이 잘못된 출력을 내면 InvariScale 의 검증 장치가 실제로 걸러 내는가 (오류 주입)

왜 하나
    실험 8·9 에서 LLM 은 거의 매번 첫 시도에 점검을 통과했다. 그래서 '걸러 내는 장치'가 일하는 장면이
    1건(결제 키 초기화 누락)뿐이었다. 여기서는 잘못된 출력을 일부러 만들어 넣고,
      ① 어느 장치가 그것을 거르는지
      ② 검증 없이 그 출력을 그대로 썼다면 어떤 결과가 나왔을지 (LLM 단독)
    를 둘 다 실측한다.

A. 시나리오 쪽 (invariscale new 의 자동 점검 4개 = new/checks.py 의 run_checks 를 그대로 호출)
    기준: LLM 이 실제로 쓴 scenarios/stock_oversell_ai.yaml 을 바탕으로 한 군데씩 망가뜨린다.
    A0  원본 (대조)                         → 4/4 통과여야 함
    A1  SQL 문법 오류                        → 점검 1
    A2  처음부터 거짓 (완료 주문 = 1)          → 점검 2
    A3  너무 빡빡함 (완료 주문 = 0)            → 점검 3   (검증 없이 쓰면 정상 버전 F1 을 위반으로 오판)
    A4  항상 참 (SELECT 1)                   → 점검 4   (검증 없이 쓰면 V2 결함을 놓침)
    A5  헐렁함 (완료 주문 ≤ 10)               → 점검 4   (검증 없이 쓰면 V2 결함을 놓침)
    A6  초기화 누락 — 실험 8 에서 LLM 이 실제로 낸 scenarios/order_double_payment.yaml (payment_keys 를 안 지움)
        → 점검은 통과하지만 P3 실행에서 '검사 무효' 판정이 걸러야 함
    '검증 없이 썼다면'은 각 시나리오를 대표 버전으로 조건당 5회 실제 실행해 본다.

B. 수정안 쪽 (invariscale fix 의 적용 확인 = fix/flow.py 의 _git_apply, 빌드 확인 = build_fix.sh)
    기준: 실험 9-2 에서 LLM 이 낸 patch-1 (올바른 수정안)
    B1  문맥이 안 맞는 patch (없는 줄을 고치려 함)  → git apply --check 거부
    B2  적용은 되지만 컴파일 오류 (세미콜론 빠짐)   → 빌드 확인 거부
    B3  빌드는 되지만 결함이 남음 (synchronized)    → 재검증 거부 — 실험 10 결과를 그대로 인용
    B4  올바른 수정안                            → 채택 — 실험 9-2 결과를 그대로 인용

실행 (저장소 폴더에서):  python experiments/exp11_fault_injection.py      (약 25분)
결과: results/exp11-fault-injection/ (cases/*.yaml, runs/, checks.json, summary.md)
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import yaml

from invariscale import config as config_mod
from invariscale.engine.db import Db
from invariscale.engine.stack import Stack, check_docker
from invariscale.fix.flow import _git_apply
from invariscale.new.checks import run_checks

ROOT = Path.cwd()
OUT = ROOT / "results" / "exp11-fault-injection"
SHOP = ROOT / "experiments" / "shopizer"
EVID = ROOT / "evidence"


def mutate(base: dict, name: str, label: str, **inv_sql: str) -> dict:
    """원본 시나리오에서 첫 불변식의 SQL 만 바꾼 변형을 만든다."""
    s = copy.deepcopy(base)
    s["name"] = f"{base['name']} ({label})"
    s["invariants"] = [{"name": label, "sql": inv_sql["sql"]}] + s["invariants"][1:]
    s["_case"] = name
    return s


def scenario_cases() -> list[tuple[str, str, dict, str, str]]:
    """(케이스, 설명, 시나리오, 점검 때 앱 버전, '검증 없이' 돌려 볼 앱 버전)"""
    stock = yaml.safe_load((ROOT / "scenarios/stock_oversell_ai.yaml").read_text(encoding="utf-8"))
    pay = yaml.safe_load((ROOT / "scenarios/order_double_payment.yaml").read_text(encoding="utf-8"))
    for s in (stock, pay):
        s.pop("generated", None)
    W = "FROM orders WHERE product_id = 1 AND status = 'COMPLETED'"
    return [
        ("A0", "원본 (대조)", stock, "LOCK_MODE=cond", "LOCK_MODE=sync"),
        ("A1", "SQL 문법 오류", mutate(stock, "A1", "문법 오류", sql=f"SELEC COUNT(*) <= 1 {W}"), "LOCK_MODE=cond", "LOCK_MODE=sync"),
        ("A2", "처음부터 거짓 (완료 주문 = 1)", mutate(stock, "A2", "완료 주문 = 1", sql=f"SELECT COUNT(*) = 1 {W}"), "LOCK_MODE=cond", "LOCK_MODE=cond"),
        ("A3", "너무 빡빡함 (완료 주문 = 0)", mutate(stock, "A3", "완료 주문 = 0", sql=f"SELECT COUNT(*) = 0 {W}"), "LOCK_MODE=cond", "LOCK_MODE=cond"),
        ("A4", "항상 참 (SELECT 1)", mutate(stock, "A4", "항상 참", sql="SELECT 1"), "LOCK_MODE=cond", "LOCK_MODE=sync"),
        ("A5", "헐렁함 (완료 주문 ≤ 10)", mutate(stock, "A5", "완료 주문 ≤ 10", sql=f"SELECT COUNT(*) <= 10 {W}"), "LOCK_MODE=cond", "LOCK_MODE=sync"),
        ("A6", "초기화 누락 (실험 8 의 실제 LLM 출력)", pay, "PAY_MODE=none", "PAY_MODE=unique"),
    ]


def run_scenario_checks(cfg, cases) -> dict[str, dict]:
    """앱 버전별로 환경을 한 번 띄우고 그 위에서 점검 4개를 돌린다."""
    results: dict[str, dict] = {}
    by_env: dict[str, list] = {}
    for c in cases:
        by_env.setdefault(c[3], []).append(c)
    for env, group in by_env.items():
        k, v = env.split("=")
        stack = Stack(cfg)
        try:
            stack.up(1, {k: v}, 30, sql_log=True)
            ip_names = stack.server_ips()
            db, root = Db(**cfg.db), Db(**cfg.db_root)
            try:
                for case, desc, scn, _, _ in group:
                    checks = run_checks(cfg, db, root, ip_names, scn)
                    failed = [c for c in checks if not c.ok]
                    results[case] = {"passed": sum(c.ok for c in checks),
                                     "failed_check": failed[0].number if failed else None,
                                     "detail": failed[0].detail if failed else ""}
                    print(f"  {case} {desc}: " + (f"점검 {failed[0].number} 에서 거부" if failed else "4/4 통과"), flush=True)
            finally:
                db.close()
                root.close()
        finally:
            stack.down()
    return results


def run_without_checks(case: str, scn: dict, env: str) -> dict:
    """검증 없이 그 시나리오를 썼다면: 대표 버전으로 조건당 5회 실제 실행."""
    path = OUT / "cases" / f"{case}.yaml"
    out = OUT / "runs" / case
    p = subprocess.run(["invariscale", "run", str(path), "--app-env", env, "--repeat", "5", "--json", "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    sm = out / "summary.json"
    if sm.exists():
        d = json.loads(sm.read_text(encoding="utf-8"))
        viol = "/".join(str(d["conditions"][c]["violations"]) for c in ("C1", "C2", "C3"))
        return {"exit": p.returncode, "verdict": d["verdict"]["kind"], "violations": viol}
    return {"exit": p.returncode, "verdict": "실행 불가", "violations": "-", "stderr": p.stdout[-300:] + p.stderr[-300:]}


def patch_cases() -> dict[str, dict]:
    """B1·B2: 실험 9-2 의 올바른 patch 를 망가뜨려 적용·빌드 확인에 넣는다."""
    src = SHOP / ".src"
    good = (EVID / "exp9b_fix_repeat" / "patch-1.patch").read_text(encoding="utf-8")
    res: dict[str, dict] = {}
    subprocess.run(["git", "-C", str(src), "checkout", "-q", "--", "."], check=True)

    # B1: 문맥 줄 하나를 원본에 없는 내용으로 바꾼다 (LLM 이 코드를 잘못 기억한 경우)
    b1 = good.replace(" import org.slf4j.Logger;", " import org.slf4j.LoggerX;", 1)
    (OUT / "cases" / "B1.patch").write_text(b1, encoding="utf-8")
    r = _git_apply(src, OUT / "cases" / "B1.patch", "--check")
    res["B1"] = {"stage": "적용 확인", "rejected": r.returncode != 0, "detail": (r.stderr or r.stdout).strip()[:200]}
    print(f"  B1 문맥 불일치: {'거부' if r.returncode else '통과(!)'}", flush=True)

    # B2: 추가한 줄의 세미콜론 하나를 지운다 (적용은 되지만 컴파일이 안 됨)
    b2 = good.replace("orderProduct.getProductQuantity());\n+                if(updated == 0)",
                      "orderProduct.getProductQuantity())\n+                if(updated == 0)", 1)
    assert b2 != good, "B2 변형 위치를 못 찾음"
    (OUT / "cases" / "B2.patch").write_text(b2, encoding="utf-8")
    r = _git_apply(src, OUT / "cases" / "B2.patch", "--check")
    applied = r.returncode == 0
    build_ok = None
    if applied:
        _git_apply(src, OUT / "cases" / "B2.patch")
        b = subprocess.run(["bash", "build_fix.sh"], cwd=SHOP, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env={**__import__("os").environ, "FIX_TAG": "3.2.0-broken"})
        build_ok = b.returncode == 0
        (OUT / "B2-build.log").write_text(b.stdout + b.stderr, encoding="utf-8")
        subprocess.run(["git", "-C", str(src), "checkout", "-q", "--", "."], check=True)
    res["B2"] = {"stage": "빌드 확인", "applied": applied, "rejected": applied and build_ok is False}
    print(f"  B2 컴파일 오류: 적용 {'됨' if applied else '안 됨'}, 빌드 {'실패 → 거부' if build_ok is False else build_ok}", flush=True)

    # B3·B4: 이미 실측한 결과 인용
    e10 = json.loads((EVID / "exp10_sync_fix" / "S1" / "summary.json").read_text(encoding="utf-8"))
    res["B3"] = {"stage": "재검증", "rejected": e10["verdict"]["kind"] != "pass",
                 "violations": "/".join(str(e10["conditions"][c]["violations"]) for c in ("C1", "C2", "C3")),
                 "verdict": e10["verdict"]["kind"], "source": "실험 10 S1 (30회)"}
    v1 = json.loads((EVID / "exp9b_fix_repeat" / "verify-1" / "summary.json").read_text(encoding="utf-8"))
    res["B4"] = {"stage": "재검증", "rejected": v1["verdict"]["kind"] != "pass",
                 "violations": "/".join(str(v1["conditions"][c]["violations"]) for c in ("C1", "C2", "C3")),
                 "verdict": v1["verdict"]["kind"], "source": "실험 9-2 1회차 (10회)"}
    return res


def main() -> int:
    check_docker()
    cfg = config_mod.load(ROOT)
    (OUT / "cases").mkdir(parents=True, exist_ok=True)
    cases = scenario_cases()
    for case, _, scn, _, _ in cases:
        (OUT / "cases" / f"{case}.yaml").write_text(
            yaml.safe_dump({k: v for k, v in scn.items() if not k.startswith("_")}, allow_unicode=True, sort_keys=False),
            encoding="utf-8")

    print("A. 시나리오 점검", flush=True)
    checks = run_scenario_checks(cfg, cases)
    print("A. 검증 없이 썼다면 (조건당 5회)", flush=True)
    raw = {case: run_without_checks(case, scn, env) for case, _, scn, _, env in cases}
    for case, r in raw.items():
        print(f"  {case}: {r['verdict']} {r['violations']}", flush=True)
    print("B. 수정안", flush=True)
    patches = patch_cases()
    (OUT / "checks.json").write_text(json.dumps({"scenario": checks, "without_checks": raw, "patch": patches},
                                                ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["## A. 시나리오 (자동 점검 4개 + 검사 무효 판정)", "",
             "| 케이스 | 잘못된 출력 | 거른 장치 | 검증 없이 썼다면 (대표 버전, 조건당 5회) |", "|---|---|---|---|"]
    for case, desc, _, _, env in cases:
        c, r = checks[case], raw[case]
        caught = f"점검 {c['failed_check']}" if c["failed_check"] else ("통과 → 실행에서 '검사 무효'" if r["verdict"] == "invalid" else "통과")
        lines.append(f"| {case} | {desc} | {caught} | {env}: {r['verdict']} ({r['violations']}) |")
    lines += ["", "## B. 수정안 (적용 확인 · 빌드 확인 · 재검증)", "",
              "| 케이스 | 잘못된 출력 | 거른 단계 | 결과 |", "|---|---|---|---|",
              f"| B1 | 문맥이 안 맞는 patch | 적용 확인 | {'거부' if patches['B1']['rejected'] else '통과'} |",
              f"| B2 | 적용되지만 컴파일 오류 | 빌드 확인 | {'거부' if patches['B2']['rejected'] else '통과'} |",
              f"| B3 | 빌드되지만 결함 남음 (synchronized) | 재검증 | {patches['B3']['verdict']} {patches['B3']['violations']} → {'거부' if patches['B3']['rejected'] else '채택'} ({patches['B3']['source']}) |",
              f"| B4 | 올바른 수정안 (대조) | 재검증 | {patches['B4']['verdict']} {patches['B4']['violations']} → {'거부' if patches['B4']['rejected'] else '채택'} ({patches['B4']['source']}) |"]
    t = "\n".join(lines)
    (OUT / "summary.md").write_text(t + "\n", encoding="utf-8")
    print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
