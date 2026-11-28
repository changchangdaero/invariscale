"""조건별 결과를 모아 판정하고, 사람이 읽는 리포트를 만든다."""
import math
import unicodedata
from collections import Counter

import sqllog


def pad(text, width):
    """한글처럼 두 칸을 차지하는 글자를 고려해 왼쪽 정렬"""
    text = str(text)
    used = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(0, width - used)


def wilson(k: int, n: int, z: float = 1.96):
    """재현율의 95% 신뢰구간 (Wilson). 0/30이어도 상한이 0이 아님에 주의"""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def lock_pattern(round_rec):
    """같은 서버에서 성공한 요청들의 잠금 구간을 본다.
    'serialized' — 잠금 구간이 서로 겹치지 않았는데도(차례로 지났는데도) 둘 이상 성공
    'none'       — 잠금 구간 기록이 없음 (잠금이 없거나, 앱이 기록을 남기지 않음)
    None         — 판단 불가"""
    ok = [r for r in round_rec["requests"] if 200 <= r["status"] < 300]
    if ok and not any(r["lock_enter_us"] for r in ok):
        return "none"
    by_server = {}
    for r in ok:
        by_server.setdefault(r["server"], []).append(r)
    for lst in by_server.values():
        if len(lst) >= 2 and all(r["lock_enter_us"] for r in lst):
            spans = sorted((r["lock_enter_us"], r["lock_exit_us"]) for r in lst)
            if all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1)):
                return "serialized"
    return None


def judge(conditions, results):
    """위반이 처음 관찰된 조건(과 잠금 구간 기록)으로 원인 종류를 좁힌다 (확정이 아니라 단서).
    반환: (처음 위반 조건, 관찰, 의심 원인, 추가 확인, 근거)"""
    first = next((c for c in conditions if results[c["id"]]["violations"] > 0), None)
    if first is None:
        return None, "모두 미재현", "위반이 관찰되지 않음 — 결함이 없다는 증명은 아님 (신뢰구간 상한 참고)", \
            "반복 수·동시 요청 수를 늘리거나 지연 주입으로 재확인", "모든 조건에서 불변식 통과"
    if not first["concurrent"]:
        return first, f"{first['id']}부터 위반", "동시성과 무관한 로직 오류", "단일 요청으로 재현되는지 확인", \
            "순차 요청에서도 불변식 위반"
    if first["servers"] == 1:
        r = results[first["id"]]
        pattern = lock_pattern(r["round_records"][r["first_violation"] - 1])
        observed = f"{first['id']}부터 위반 (서버 1대 동시 요청에서도 깨짐)"
        if pattern == "serialized":
            return first, observed, \
                "잠금이 트랜잭션 커밋 전에 풀림 — 잠금은 요청을 차례로 세웠지만, 다음 요청이 커밋 전의 옛 값을 읽음", \
                "잠금 해제를 커밋 뒤로 옮기거나(잠금 구간을 트랜잭션 전체로), DB에서 차감", \
                "같은 서버의 성공 요청들이 잠금 구간을 겹치지 않고 차례로 지났는데도 둘 이상 성공"
        if pattern == "none":
            return first, observed, \
                "동시 요청을 막는 장치가 없음 — 요청들이 같은 상태를 읽고 각자 처리함", \
                "조건부 UPDATE·유니크 제약·DB 잠금 등 DB에서 배제하는 방식으로 변경", \
                "성공 요청에 잠금 구간 기록이 없음 (잠금이 없거나 앱이 기록을 남기지 않음)"
        return first, observed, "동시 요청을 막는 장치가 없거나, 잠금이 트랜잭션 커밋 전에 풀림", \
            "두 요청이 같은 값을 읽었는지(경합 SQL), 잠금이 있다면 커밋 시점 확인", "서버 1대 동시 요청에서 위반"
    return first, f"서버 {first['servers']}대({first['id']})에서만 관찰", \
        "서버(프로세스) 안에서만 막는 잠금 (synchronized, ReentrantLock 등)", \
        "잠금을 DB나 공용 저장소(조건부 UPDATE, 유니크 제약, SELECT … FOR UPDATE, 분산 잠금)로", \
        "서버 1대에서는 순차·동시 모두 통과, 여러 대에서만 위반"


def _overlap(a0, a1, b0, b1):
    return a0 is not None and b0 is not None and a0 < b1 and b0 < a1


def evidence(round_rec, names):
    """위반 회차 하나의 요청별 기록과, 서로 다른 서버에서 겹쳐 처리된 성공 요청 쌍"""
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


def render(scn, meta, conditions, results):
    L = []
    w = L.append
    line = "═" * 78
    w(line)
    w(f" InvariScale 리포트   시나리오: {scn['name']}   대상: {scn['request']['method']} {scn['request']['path']}")
    w(f" 규칙: {scn.get('rule', '-')}")
    w(f" 앱 설정: {meta['app_env']}   실행: {meta['started']}   소요: {meta['elapsed']}")
    w(line)

    first, observed, cause, nextstep, basis = judge(conditions, results)
    w("")
    w("[1] 결론")
    w(f"  {'✗ 위반 — ' if first else '✓ '}{observed}")
    w(f"  의심 원인: {cause}")
    if first:
        rc = results[first["id"]]
        recs = [r for r in rc["round_records"] if r["violated"] and r.get("races") is not None]
        if recs:
            hit = [r for r in recs if r["races"]]
            tables = sorted({t for r in hit for _, _, t in r["races"]})
            if hit:
                w(f"  경합 지점: {', '.join(tables)} 테이블 — 읽은 뒤 쓰기 사이에 다른 연결이 끼어듦 "
                  f"(위반 {len(recs)}회 중 {len(hit)}회)")

    w("")
    w(f"[2] 조건별 결과   (회차당 요청 {scn['concurrency']}개, 조건당 {scn['repeat']}회)")
    w(f"  {pad('조건', 16)}{pad('위반', 8)}{pad('재현율', 8)}{pad('95% 신뢰구간', 15)}첫 위반")
    for c in conditions:
        r = results[c["id"]]
        lo, hi = wilson(r["violations"], r["rounds"])
        fv = f"{r['first_violation']}회차" if r["first_violation"] else "-"
        label = f"{c['id']} {c['label']}"
        count = f"{r['violations']}/{r['rounds']}"
        rate = f"{r['violations'] / r['rounds'] * 100:.0f}%"
        ci = f"{lo * 100:.0f} ~ {hi * 100:.0f}%"
        w(f"  {pad(label, 16)}{pad(count, 8)}{pad(rate, 8)}{pad(ci, 15)}{fv}")
    w("")
    w("  불변식별 위반 횟수")
    names_inv = [inv["name"] for inv in scn["invariants"]]
    w("  " + " " * 44 + "".join(f"{c['id']:>6}" for c in conditions))
    for n in names_inv:
        w(f"  {pad(n, 44)}" + "".join(f"{results[c['id']]['by_invariant'][n]:>6}" for c in conditions))

    w("")
    w("[3] 판정")
    w(f"  관찰:      {observed}")
    w(f"  의심 원인: {cause}")
    w(f"  근거:      {basis}")
    w(f"  권장 방향: {nextstep}")
    passed = [c for c in conditions if results[c["id"]]["violations"] == 0]
    if passed and first:
        hi = max(wilson(0, results[c["id"]]["rounds"])[1] for c in passed)
        w(f"  주의:      {', '.join(c['id'] for c in passed)}에서 결함이 없다는 뜻은 아님 "
          f"(조건당 위반 확률 상한 약 {hi * 100:.0f}%)")

    if first:
        r = results[first["id"]]
        rec = r["round_records"][r["first_violation"] - 1]
        names = r["server_names"]
        rows, pairs, _ = evidence(rec, names)
        w("")
        w(f"[4] 위반 회차 증거 — {first['id']} {r['first_violation']}회차   (시각: 첫 요청 처리 시작 기준 ms)")
        w(f"  {pad('요청', 6)}{pad('처리 서버', 10)}{pad('시작', 9)}{pad('종료', 9)}{pad('잠금 구간', 22)}응답")
        for row in rows:
            w(f"  {row[0]:<6}{row[1]:<10}{row[2].strip():<9}{row[3].strip():<9}{row[4]:<22}{row[5]}")
        w(f"  최종 DB 상태: " + ", ".join(f"{k} {v}" for k, v in rec["observed"].items()))
        for p in pairs[:5]:
            lock = "" if p["lock"] is None else (" · 잠금 구간도 겹침" if p["lock"] else " · 잠금 구간은 겹치지 않음")
            w(f"  → 서로 다른 서버의 성공 요청 {p['a']}와 {p['b']}: 처리 시간 "
              f"{'겹침' if p['processing'] else '겹치지 않음'}{lock}")
        if not pairs and first["servers"] == 1:
            w("  → 같은 서버 안에서 성공 요청이 둘 이상 나옴 (서버 1대 조건)")

        w("")
        w(f"[5] 경합 지점 — DB 쿼리 로그 ({first['id']} {r['first_violation']}회차, 시각: 먼저 시작한 쪽 기준 ms)")
        if rec.get("races") is None:
            w("  쿼리 로그 수집 안 함 (--no-sql-log)")
        elif not rec["races"]:
            w("  읽은 뒤 쓰기 경합 쌍을 찾지 못함 — SQL을 거치지 않는 원인(메모리 캐시 등)일 수 있음")
        else:
            # 여러 서버 조건이면 서로 다른 서버의 쌍을 우선 보여준다
            races = sorted(rec["races"], key=lambda x: x[0]["server"] == x[1]["server"])
            a, b, table = races[0]
            w(f"  {pad('시각', 9)}{pad('연결', 10)}{pad('서버', 8)}SQL")
            for t, conn, server, sql in sqllog.timeline(a, b):
                w(f"  {t:<9}{conn:<10}{server:<8}{sql}")
            w(f"  → conn-{a['conn']}({a['server']})과 conn-{b['conn']}({b['server']})이 둘 다 {table} 테이블을 읽은 뒤, "
              f"상대가 커밋하기 전에 각자 {table} 테이블에 씀")
            w(f"  → 이 회차에서 같은 모양의 경합 쌍 {len(rec['races'])}개 발견 · 원본: sql_log/{first['id']}-r"
              f"{r['first_violation']:02d}.csv")

    w("")
    w("[6] 실행 조건 (조건 간 고정)")
    w(f"  회차당 요청 {scn['concurrency']}개 · 조건당 {scn['repeat']}회 · 예열 {scn.get('warmup_rounds', 0)}회 · "
      f"DB 연결 풀 총량 {scn['pool_total']} · 지연 주입 없음 · "
      f"DB 쿼리 로그 {'켬' if meta.get('sql_log') else '끔'}")
    for c in conditions:
        dist = results[c["id"]]["distribution"]
        w(f"  {c['id']} 요청 분배: " + ", ".join(f"{k} {v}" for k, v in sorted(dist.items())))
    w(line)
    return "\n".join(L)


def distribution(round_records, names):
    cnt = Counter()
    for rec in round_records:
        for r in rec["requests"]:
            cnt[names.get(r["server"], r["server"] or "실패")] += 1
    return dict(cnt)
