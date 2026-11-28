"""InvariScale 실행기

사용 예:
    python runner/run.py scenarios/stock_oversell.yaml --app-env LOCK_MODE=sync
    python runner/run.py scenarios/stock_oversell.yaml --app-env LOCK_MODE=none --repeat 10 --only C2,C3
"""
import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report  # noqa: E402
import sqllog  # noqa: E402
import stack  # noqa: E402
from judge import Db  # noqa: E402
from sender import send_round  # noqa: E402


def run_condition(scn, cond, app_env, log, sql_log=True):
    log(f"[{cond['id']}] {cond['label']} — 환경 기동 중 (서버 {cond['servers']}대)")
    names = stack.up(cond["servers"], app_env, scn["pool_total"], sql_log)
    ip_names = stack.server_ips()
    db = Db(**stack.DB)
    root = Db(**stack.DB_ROOT) if sql_log else None
    try:
        for _ in range(scn.get("warmup_rounds", 0)):          # 예열: 기록하지 않음
            db.execute_all(scn["setup"])
            send_round(stack.TARGET, scn["request"], scn["concurrency"], cond["concurrent"])

        rounds, by_inv, first = [], {inv["name"]: 0 for inv in scn["invariants"]}, None
        for k in range(1, scn["repeat"] + 1):
            db.execute_all(scn["setup"])                        # 1 초기화
            if root:
                root.clear_log()                                # 이 회차의 SQL만 남기기 위해
            reqs = send_round(stack.TARGET, scn["request"],     # 2 (동시) 전송, 3 모든 응답 대기
                              scn["concurrency"], cond["concurrent"])
            checks = db.check_invariants(scn["invariants"])     # 4 DB로 채점
            observed = db.observe(scn.get("observe", []))
            violated = [n for n, ok in checks if not ok]
            for n in violated:
                by_inv[n] += 1
            if violated and first is None:
                first = k
            rec = {"round": k, "violated": violated, "observed": observed, "requests": reqs,
                   "sql_rows": None, "races": None}
            if violated and root:                               # 5 위반 회차는 경합 SQL을 찾는다
                rows = root.fetch_log()
                rec["sql_rows"] = rows
                rec["races"] = sqllog.races(sqllog.transactions(rows, ip_names))
            rounds.append(rec)
            log(f"  {cond['id']} {k:>2}/{scn['repeat']} {'✗ ' + ', '.join(violated) if violated else '✓'}")
    finally:
        db.close()
        if root:
            root.close()

    return {
        "ip_names": ip_names,
        "rounds": len(rounds), "violations": sum(1 for r in rounds if r["violated"]),
        "first_violation": first, "by_invariant": by_inv, "round_records": rounds,
        "server_names": names, "distribution": report.distribution(rounds, names),
    }


def save(out: Path, scn, meta, conditions, results, text):
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.txt").write_text(text, encoding="utf-8")
    with open(out / "rounds.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["condition", "round", "violated", *[o["name"] for o in scn.get("observe", [])]])
        for c in conditions:
            for r in results[c["id"]]["round_records"]:
                w.writerow([c["id"], r["round"], " | ".join(r["violated"]), *r["observed"].values()])
    with open(out / "requests.csv", "w", newline="", encoding="utf-8-sig") as f:
        cols = ["idx", "status", "server", "app_start_us", "app_end_us", "lock_enter_us", "lock_exit_us",
                "client_send_us", "client_recv_us", "body", "error"]
        w = csv.writer(f)
        w.writerow(["condition", "round", "server_name", *cols])
        for c in conditions:
            names = results[c["id"]]["server_names"]
            for r in results[c["id"]]["round_records"]:
                for q in r["requests"]:
                    w.writerow([c["id"], r["round"], names.get(q["server"], ""), *[q[k] for k in cols]])
    for c in conditions:                     # 위반 회차의 DB 쿼리 로그 원본
        for r in results[c["id"]]["round_records"]:
            if r.get("sql_rows"):
                (out / "sql_log").mkdir(exist_ok=True)
                with open(out / "sql_log" / f"{c['id']}-r{r['round']:02d}.csv", "w", newline="",
                          encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["event_time", "conn", "user_host", "sql"])
                    w.writerows([(t.isoformat(), tid, host, sql) for t, tid, host, sql in r["sql_rows"]])
    summary = {
        "scenario": scn["name"], **meta,
        "conditions": {c["id"]: {k: v for k, v in results[c["id"]].items() if k != "round_records"}
                       for c in conditions},
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "scenario.yaml").write_text(yaml.safe_dump(scn, allow_unicode=True, sort_keys=False), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    ap.add_argument("--app-env", action="append", default=[], help="앱 환경 변수, 예: LOCK_MODE=sync")
    ap.add_argument("--repeat", type=int)
    ap.add_argument("--only", help="실행할 조건만, 예: C2,C3")
    ap.add_argument("--out")
    ap.add_argument("--no-sql-log", action="store_true", help="DB 쿼리 로그를 끈다 (타이밍 영향 비교용)")
    args = ap.parse_args()

    scn = yaml.safe_load(Path(args.scenario).read_text(encoding="utf-8"))
    if args.repeat:
        scn["repeat"] = args.repeat
    conditions = scn["conditions"]
    if args.only:
        keep = set(args.only.split(","))
        conditions = [c for c in conditions if c["id"] in keep]
    app_env = dict(kv.split("=", 1) for kv in args.app_env)

    started = datetime.now()
    tag = "-".join(f"{v}" for v in app_env.values()) or "default"
    out = Path(args.out) if args.out else stack.ROOT / "results" / f"{started:%Y%m%d-%H%M%S}-{tag}"

    def log(msg):
        print(msg, flush=True)

    t0 = time.time()
    results = {}
    try:
        for cond in conditions:
            results[cond["id"]] = run_condition(scn, cond, app_env, log, sql_log=not args.no_sql_log)
    finally:
        stack.down()

    meta = {"app_env": " ".join(f"{k}={v}" for k, v in app_env.items()) or "-",
            "sql_log": not args.no_sql_log,
            "started": f"{started:%Y-%m-%d %H:%M}", "elapsed": f"{int(time.time() - t0)}초"}
    text = report.render(scn, meta, conditions, results)
    save(out, scn, meta, conditions, results, text)
    print()
    print(text)
    print(f"\n결과 저장: {out}")
    first, *_ = report.judge(conditions, results)
    sys.exit(1 if first else 0)    # CI용: 위반이 관찰되면 1


if __name__ == "__main__":
    main()
