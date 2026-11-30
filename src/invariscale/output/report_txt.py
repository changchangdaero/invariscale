"""자세한 텍스트 리포트를 만든다. 실행이 끝나면 화면에 찍고, 결과 폴더에 report.txt 로 저장한다.

리포트 구성
    [1] 결론        위반 여부, 의심 원인, 경합 지점(테이블) 한 줄
    [2] 조건별 결과  조건마다 위반 횟수, 재현율, 95% 신뢰구간, 첫 위반 회차 + 불변식별 위반 횟수
    [3] 판정        관찰 · 의심 원인 · 근거 · 권장 방향 · 주의(통과한 조건의 위반 확률 상한)
    [4] 위반 회차 증거  첫 위반 회차의 요청별 처리 서버·시각·잠금 구간·응답, 최종 DB 상태
    [5] 경합 지점    DB 쿼리 기록에서 찾은 경합 쌍의 SQL 을 시간 순으로
    [6] 실행 조건    조건 사이에 고정한 값들, 서버별 요청 분배

이 모듈은 RunResult 를 읽기만 한다. 판정은 verdict.py 가 이미 해 둔 것을 그대로 쓴다.
2단계에서 슬라이드 13 모양의 짧은 화면이 생기면, 이 긴 리포트는 report.txt 파일 전용이 된다.
"""
from __future__ import annotations

from invariscale.engine import sqllog
from invariscale.model import ConditionResult, RunResult
from invariscale.output.textutil import pad, wilson


def _overlap(a0, a1, b0, b1) -> bool:
    """두 시간 구간 [a0, a1), [b0, b1) 이 겹치는지. 한쪽이라도 기록이 없으면 False."""
    return a0 is not None and b0 is not None and a0 < b1 and b0 < a1


def evidence(round_rec: dict, names: dict[str, str]):
    """위반 회차 하나의 요청별 기록 표와, 서로 다른 서버에서 성공한 요청 쌍을 만든다.

    반환
        (rows, pairs, t0)
        rows   요청마다 (번호, 서버, 시작ms, 종료ms, 잠금 구간, 응답코드) — 처리 시작 순
        pairs  서로 다른 서버의 성공 요청 쌍마다 {"a", "b", "processing": 처리 시간 겹침, "lock": 잠금 겹침}
        t0     기준 시각 (가장 먼저 처리를 시작한 요청의 시작 시각). 표의 시각은 여기서부터 잰 ms
    '서로 다른 서버에서 둘 다 성공했고 잠금 구간이 겹쳤다'면, 서버마다 잠금이 따로 있었다는 강한 단서다.
    """
    reqs = [r for r in round_rec["requests"] if r["app_start_us"]]
    if not reqs:
        return [], [], None
    t0 = min(r["app_start_us"] for r in reqs)
    rows = []
    for r in sorted(reqs, key=lambda r: r["app_start_us"]):
        lock = ""
        if r["lock_enter_us"]:
            lock = f"{(r['lock_enter_us'] - t0) / 1000:7.1f} ~ {(r['lock_exit_us'] - t0) / 1000:7.1f}"
        rows.append((f"#{r['idx'] + 1}", names.get(r["server"], r["server"]),
                     f"{(r['app_start_us'] - t0) / 1000:7.1f}", f"{(r['app_end_us'] - t0) / 1000:7.1f}",
                     lock, r["status"]))
    ok = [r for r in reqs if 200 <= r["status"] < 300]
    pairs = []
    for i in range(len(ok)):
        for j in range(i + 1, len(ok)):
            a, b = ok[i], ok[j]
            if a["server"] == b["server"]:
                continue
            pairs.append({
                "a": f"#{a['idx'] + 1}({names.get(a['server'], a['server'])})",
                "b": f"#{b['idx'] + 1}({names.get(b['server'], b['server'])})",
                "processing": _overlap(a["app_start_us"], a["app_end_us"], b["app_start_us"], b["app_end_us"]),
                "lock": _overlap(a["lock_enter_us"], a["lock_exit_us"], b["lock_enter_us"], b["lock_exit_us"])
                if a["lock_enter_us"] and b["lock_enter_us"] else None,
            })
    return rows, pairs, t0


def render(result: RunResult) -> str:
    """RunResult 전체를 사람이 읽는 리포트 문자열로 만든다 (모듈 설명의 [1]~[6])."""
    scn, meta, v = result.scenario, result.meta, result.verdict
    conditions: list[ConditionResult] = result.conditions
    first = result.by_id[v.first_condition["id"]] if v.first_condition else None

    lines: list[str] = []
    w = lines.append
    rule = "═" * 78

    # ── 머리말 ──
    w(rule)
    w(f" InvariScale 리포트   시나리오: {scn['name']}   대상: {scn['request']['method']} {scn['request']['path']}")
    w(f" 규칙: {scn.get('rule', '-')}")
    w(f" 앱 설정: {meta['app_env']}   실행: {meta['started']}   소요: {meta['elapsed']}")
    w(rule)

    # ── [1] 결론 ──
    w("")
    w("[1] 결론")
    mark = "✗ 위반 — " if first else ("⚠ " if v.kind == "invalid" else "✓ ")
    w(f"  {mark}{v.observed}")
    w(f"  의심 원인: {v.cause}")
    if first:
        # 위반 회차 중 쿼리 기록을 본 회차(races 가 None 이 아님)와, 그중 경합 쌍을 찾은 회차
        recs = [r for r in first.round_records if r["violated"] and r.get("races") is not None]
        if recs:
            hit = [r for r in recs if r["races"]]
            tables = sorted({t for r in hit for _, _, t in r["races"]})
            if hit:
                w(f"  경합 지점: {', '.join(tables)} 테이블 — 읽은 뒤 쓰기 사이에 다른 연결이 끼어듦 "
                  f"(위반 {len(recs)}회 중 {len(hit)}회)")

    # ── [2] 조건별 결과 ──
    w("")
    w(f"[2] 조건별 결과   (회차당 요청 {scn['concurrency']}개, 조건당 {scn['repeat']}회)")
    w(f"  {pad('조건', 16)}{pad('위반', 8)}{pad('재현율', 8)}{pad('95% 신뢰구간', 15)}첫 위반")
    for c in conditions:
        lo, hi = wilson(c.violations, c.rounds)
        fv = f"{c.first_violation}회차" if c.first_violation else "-"
        label = f"{c.id} {c.condition['label']}"
        count = f"{c.violations}/{c.rounds}"
        rate = f"{c.violations / c.rounds * 100:.0f}%"
        ci = f"{lo * 100:.0f} ~ {hi * 100:.0f}%"
        w(f"  {pad(label, 16)}{pad(count, 8)}{pad(rate, 8)}{pad(ci, 15)}{fv}")
    w("")
    w("  불변식별 위반 횟수")
    w("  " + " " * 44 + "".join(f"{c.id:>6}" for c in conditions))
    for inv in scn["invariants"]:
        name = inv["name"]
        w(f"  {pad(name, 44)}" + "".join(f"{c.by_invariant[name]:>6}" for c in conditions))

    # ── [3] 판정 ──
    w("")
    w("[3] 판정")
    w(f"  관찰:      {v.observed}")
    w(f"  의심 원인: {v.cause}")
    w(f"  근거:      {v.basis}")
    w(f"  권장 방향: {v.next_step}")
    for note in v.warnings:
        w(f"  주의:      {note}")
    passed = [c for c in conditions if c.violations == 0]
    if passed and first:
        # 통과한 조건이라도 '결함 없음'은 아니다 — 그 조건들의 위반 확률 상한을 같이 적는다
        hi = max(wilson(0, c.rounds)[1] for c in passed)
        w(f"  주의:      {', '.join(c.id for c in passed)}에서 결함이 없다는 뜻은 아님 "
          f"(조건당 위반 확률 상한 약 {hi * 100:.0f}%)")

    if first:
        rec = first.first_violation_record()
        names = first.server_names
        rows, pairs, _ = evidence(rec, names)

        # ── [4] 위반 회차 증거 ──
        w("")
        w(f"[4] 위반 회차 증거 — {first.id} {first.first_violation}회차   (시각: 첫 요청 처리 시작 기준 ms)")
        w(f"  {pad('요청', 6)}{pad('처리 서버', 10)}{pad('시작', 9)}{pad('종료', 9)}{pad('잠금 구간', 22)}응답")
        for row in rows:
            w(f"  {row[0]:<6}{row[1]:<10}{row[2].strip():<9}{row[3].strip():<9}{row[4]:<22}{row[5]}")
        w("  최종 DB 상태: " + ", ".join(f"{k} {val}" for k, val in rec["observed"].items()))
        for p in pairs[:5]:
            lock = "" if p["lock"] is None else (" · 잠금 구간도 겹침" if p["lock"] else " · 잠금 구간은 겹치지 않음")
            w(f"  → 서로 다른 서버의 성공 요청 {p['a']}와 {p['b']}: 처리 시간 "
              f"{'겹침' if p['processing'] else '겹치지 않음'}{lock}")
        if not pairs and first.condition["servers"] == 1:
            w("  → 같은 서버 안에서 성공 요청이 둘 이상 나옴 (서버 1대 조건)")

        # ── [5] 경합 지점 ──
        w("")
        w(f"[5] 경합 지점 — DB 쿼리 로그 ({first.id} {first.first_violation}회차, 시각: 먼저 시작한 쪽 기준 ms)")
        if rec.get("races") is None:
            w("  쿼리 로그 수집 안 함 (--no-sql-log)")
        elif not rec["races"]:
            w("  읽은 뒤 쓰기 경합 쌍을 찾지 못함 — SQL을 거치지 않는 원인(메모리 캐시 등)일 수 있음")
        else:
            # 여러 서버 조건이면 서로 다른 서버끼리의 쌍을 먼저 보여 준다 (같은 서버 쌍은 뒤로)
            races = sorted(rec["races"], key=lambda x: x[0]["server"] == x[1]["server"])
            a, b, table = races[0]
            w(f"  {pad('시각', 9)}{pad('연결', 10)}{pad('서버', 8)}SQL")
            for t, conn, server, sql in sqllog.timeline(a, b):
                w(f"  {t:<9}{conn:<10}{server:<8}{sql}")
            w(f"  → conn-{a['conn']}({a['server']})과 conn-{b['conn']}({b['server']})이 둘 다 {table} 테이블을 읽은 뒤, "
              f"상대가 커밋하기 전에 각자 {table} 테이블에 씀")
            w(f"  → 이 회차에서 같은 모양의 경합 쌍 {len(rec['races'])}개 발견 · 원본: sql_log/{first.id}-r"
              f"{first.first_violation:02d}.csv")

    # ── [6] 실행 조건 ──
    w("")
    w("[6] 실행 조건 (조건 간 고정)")
    # 도착 간격(--jitter)을 줬으면 그 값을, 아니면 '지연 주입 없음'(모두 같은 순간 출발)을 적는다
    spread = f"도착 간격 0~{scn['jitter_ms']:g}ms 무작위" if scn.get("jitter_ms") else "지연 주입 없음"
    w(f"  회차당 요청 {scn['concurrency']}개 · 조건당 {scn['repeat']}회 · 예열 {scn.get('warmup_rounds', 0)}회 · "
      f"DB 연결 풀 총량 {scn['pool_total']} · {spread} · "
      f"DB 쿼리 로그 {'켬' if meta.get('sql_log') else '끔'}")
    for c in conditions:
        w(f"  {c.id} 요청 분배: " + ", ".join(f"{k} {n}" for k, n in sorted(c.distribution.items())))
    w(rule)
    return "\n".join(lines)
