"""실험 결과(results/, experiments/shopizer/results/)에서 보고서 근거로 쓸 파일만 골라 evidence/ 로 복사한다.

왜 따로 모으나
    results/ 는 약 630 MB 다 (대부분 DB 쿼리 기록 원본 sql_log/ 614 MB, 요청별 원자료 requests.csv 14 MB).
    저장소에는 보고서에 실제로 쓰는 파일만 올리고(수 MB), results/ 는 계속 .gitignore 로 뺀다.

고르는 기준
    실행마다    summary.json(판정·집계) · report.txt(리포트) · rounds.csv(회차별 값) · scenario.yaml(재현용)
    실험마다    결과 요약표 summary.md, 기존 도구 비교 원자료(JUnit·k6), 실행 순서 기록(run.log)
    AI 기록     invariscale new / fix 가 AI 에 보낸 요청문, AI 답 원문, 자동 점검 결과, patch, 토큰 사용량
    쿼리 기록   보고서 '증거' 예시로 쓸 대표 3개만 (sql_log 전체는 뺀다)
    빼는 것     requests.csv, sql_log 전체, 스모크(중간 시험) 실행, a1-main(주문을 덜 세던 첫 실행 — 보고서에 글로만 적음),
               도구 버그로 실패한 fix 시도 2개 (fix-…102144, …102443)

실행 (저장소 폴더에서):  python experiments/collect_evidence.py
같은 결과를 몇 번 실행해도 evidence/ 를 지우고 다시 만든다 (README.md 는 남긴다).
"""
from __future__ import annotations

import shutil
from pathlib import Path

import yaml

R = Path("results")
S = Path("experiments/shopizer/results")
OUT = Path("evidence")
RUN_FILES = ("summary.json", "report.txt", "rounds.csv", "scenario.yaml")
AI_FILES = ("prompt.txt", "materials.json", "usage.json", "fix.patch")
AI_GLOBS = ("ai-answer-*.json", "checks-*.json", "attempt-*.patch", "check-*.log")


def copy_run(src: Path, dst: Path) -> None:
    """실행 하나(invariscale run 의 결과 폴더)에서 RUN_FILES 만 복사."""
    if not src.is_dir():
        print(f"  (없음) {src}")
        return
    dst.mkdir(parents=True, exist_ok=True)
    for name in RUN_FILES:
        if (src / name).exists():
            shutil.copy2(src / name, dst / name)


def copy_ai(src: Path, dst: Path) -> None:
    """invariscale new / fix 의 기록 폴더에서 AI 관련 파일만 복사."""
    if not src.is_dir():
        print(f"  (없음) {src}")
        return
    dst.mkdir(parents=True, exist_ok=True)
    for name in AI_FILES:
        if (src / name).exists():
            shutil.copy2(src / name, dst / name)
    for pattern in AI_GLOBS:
        for f in src.glob(pattern):
            shutil.copy2(f, dst / f.name)


def copy_files(src: Path, dst: Path, patterns: tuple[str, ...]) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for pattern in patterns:
        for f in src.glob(pattern):
            if f.is_file():
                shutil.copy2(f, dst / f.name)


def ai_log_of(scenario_file: Path) -> Path | None:
    """AI 가 만든 시나리오 파일의 generated.log_dir (invariscale new 기록 폴더)."""
    data = yaml.safe_load(scenario_file.read_text(encoding="utf-8"))
    log = (data.get("generated") or {}).get("log_dir")
    return Path(log) if log else None


def main() -> None:
    # evidence/ 를 비우고 다시 만든다. 단 README.md(사람이 쓰는 실험 목록)는 남긴다
    # — 예전에는 폴더째 지워서 README 가 사라졌다 (PR #15 에서 실수로 삭제됨)
    if OUT.exists():
        for child in OUT.iterdir():
            if child.name == "README.md":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()

    # 실험 1~3: 8개 버전 판정 (1 = 쿼리 기록 끔, 2·3 = 켬)
    for d in sorted(R.glob("exp1-*")) + sorted(R.glob("exp2-*")) + sorted(R.glob("exp3-pay-*")):
        if d.is_dir():
            copy_run(d, OUT / "exp1-3_verdicts" / d.name)

    # 실험 4 재현율, 6 도착 간격, 7 헤더 없이, 8 AI 시나리오: 하위 실행 폴더 + 요약
    for exp, name in (("exp4-repro", "exp4_repro"), ("exp6-jitter", "exp6_jitter"),
                      ("exp7-no-headers", "exp7_no_headers"), ("exp8-ai", "exp8_ai_scenarios")):
        for d in sorted((R / exp).iterdir()):
            if d.is_dir():
                copy_run(d, OUT / name / d.name)
        copy_files(R / exp, OUT / name, ("summary.md", "pair-summary.md", "run.log"))

    # 실험 5 기존 도구 비교: JUnit·k6 원자료
    copy_files(R / "exp5-baselines", OUT / "exp5_baselines", ("junit-*.txt", "k6-*.txt", "summary.md"))

    # 실험 8 AI 시나리오: 만든 시나리오 2개의 AI 기록
    for f in (Path("scenarios/stock_oversell_ai.yaml"), Path("scenarios/order_double_payment.yaml")):
        log = ai_log_of(f) if f.exists() else None
        if log:
            copy_ai(log, OUT / "exp8_ai_scenarios" / "ai_log" / f.stem)

    # 실험 9-1 AI 시나리오 반복: 만든 시나리오 10개 + 각각의 AI 기록 + 대표 버전 실행
    e9 = R / "exp9-ai-repeat"
    copy_files(e9 / "scenarios", OUT / "exp9_ai_repeat" / "scenarios", ("*.yaml",))
    for f in sorted((e9 / "scenarios").glob("*.yaml")):
        log = ai_log_of(f)
        if log:
            copy_ai(log, OUT / "exp9_ai_repeat" / "ai_log" / f.stem)
    for d in sorted(e9.glob("run-*")):
        copy_run(d, OUT / "exp9_ai_repeat" / d.name)
    copy_files(e9, OUT / "exp9_ai_repeat", ("summary.md", "run.log"))

    # A1 Shopizer: 본 실험(수정된 집계), 담아 두고 나중에 결제, AI 수정안 재검증
    for d in ("a1-main2", "a1-cart-first", "a1-aifix-shopizer_checkout", "a1-aifix-shopizer_cart_first"):
        copy_run(S / d, OUT / "a1_shopizer" / d)
    # AI 수정안: 처음 통과한 것 (도구 버그 2개를 고친 뒤 첫 실행)
    copy_ai(S / "a1-cart-first" / "fix-20261130-102727", OUT / "a1_shopizer" / "ai_fix_first")

    # 실험 9-2 AI 수정안 반복: patch 3개, 재검증, AI 기록
    e9b = S / "exp9b-fix-repeat"
    copy_files(e9b, OUT / "exp9b_fix_repeat", ("patch-*.patch", "usage-*.json", "summary.md", "run.log", "fix-*.log"))
    for k in (1, 2, 3):
        copy_run(e9b / f"verify-{k}", OUT / "exp9b_fix_repeat" / f"verify-{k}")
    for k, stamp in ((1, "112203"), (2, "112857"), (3, "113442")):
        copy_ai(S / "a1-cart-first" / f"fix-20261130-{stamp}", OUT / "exp9b_fix_repeat" / f"ai_log-{k}")

    # 실험 10: Shopizer 에 '잘못된 수정'(synchronized) 적용 → 서버 3대에서만 위반
    e10 = S / "exp10-sync-fix"
    for d in ("S1", "S2"):
        copy_run(e10 / d, OUT / "exp10_sync_fix" / d)
    copy_files(e10, OUT / "exp10_sync_fix", ("summary.md", "run.log"))
    copy_files(Path("experiments/shopizer"), OUT / "exp10_sync_fix", ("naive_sync_fix.patch",))

    # 실험 11: LLM 오류 주입 — 잘못된 시나리오·수정안을 어느 장치가 거르나
    e11 = R / "exp11-fault-injection"
    copy_files(e11, OUT / "exp11_fault_injection", ("summary.md", "checks.json", "B2-build.log"))
    copy_files(e11 / "cases", OUT / "exp11_fault_injection" / "cases", ("*.yaml", "*.patch"))
    if (e11 / "runs").is_dir():
        for d in sorted((e11 / "runs").iterdir()):
            copy_run(d, OUT / "exp11_fault_injection" / "runs" / d.name)

    # 실험 12: 점검 3 실패를 AI 에게 되돌리면 결함이 숨는가 (이전 방식 vs 사람 확인)
    e12 = R / "exp12-check3"
    copy_files(e12, OUT / "exp12_check3", ("summary.md", "*.log", "*.yaml"))
    for d in ("run-old", "run-keep"):
        copy_run(e12 / d, OUT / "exp12_check3" / d)

    # 공개 코드 cibertec (2026-12-03): 요청 수를 다시 셀 수 있게 requests.csv 와 C3 1회차 쿼리 기록도 넣는다
    cib = Path("experiments/oss_candidates/cibertec/results")
    for d in ("2026-12-03-main30", "2026-12-03-nosqllog30"):
        copy_run(cib / d, OUT / "oss_cibertec" / d)
        if (cib / d / "requests.csv").exists():
            shutil.copy2(cib / d / "requests.csv", OUT / "oss_cibertec" / d / "requests.csv")
    c3 = cib / "2026-12-03-main30" / "sql_log" / "C3-r01.csv"
    if c3.exists():
        shutil.copy2(c3, OUT / "oss_cibertec" / "2026-12-03-main30" / "sql_C3-r01.csv")

    # 대표 쿼리 기록 3개 (보고서 '증거' 예시)
    samples = OUT / "sql_log_samples"
    samples.mkdir(parents=True, exist_ok=True)
    for src, name in ((R / "exp2-sync/sql_log/C3-r01.csv", "V2_sync_C3_r01.csv"),
                      (R / "exp2-sync_in_tx/sql_log/C2-r01.csv", "V4_sync_in_tx_C2_r01.csv"),
                      (S / "a1-main2/sql_log/C2-r01.csv", "shopizer_checkout_C2_r01.csv")):
        if src.exists():
            shutil.copy2(src, samples / name)
        else:
            print(f"  (없음) {src}")

    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    count = sum(1 for f in OUT.rglob("*") if f.is_file())
    print(f"evidence/: 파일 {count}개, {total / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
