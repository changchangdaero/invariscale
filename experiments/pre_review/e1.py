"""E1: 2x2 조건, 서버 2대·4대, 격리 수준. 실행: python e1.py (이 폴더에서). 결과: results/e1.json"""
import json
from common import HERE, OUT, build, run

VERSIONS = ["none", "sync", "sync_in_tx", "cond", "sync_plus_cond", "nocheck", "memseq"]
OUT.mkdir(exist_ok=True)
res = {}
for v in VERSIONS:
    ov = HERE / "variants" / v
    ok, err = build(v, ov if ov.is_dir() else None)
    print(v, "build", ok, flush=True)
    if not ok:
        res[v] = {"build_error": err}
        continue
    schema = (ov / "schema.sql").read_text(encoding="utf-8") if (ov / "schema.sql").exists() else ""
    scen = "order_no" if v == "memseq" else "stock1"
    res[v] = {"RR": run(v, scen, OUT / "e1" / f"{v}-RR", schema)}
    if v in ("none", "sync", "sync_in_tx", "cond"):
        res[v]["RC"] = run(v, scen, OUT / "e1" / f"{v}-RC", schema, only="C1,C2,C4,C3", isolation="READ-COMMITTED")
    (OUT / "e1.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for iso, r in res[v].items():
        print(v, iso, r.get("kind"), {c: f"{x['viol']}/{x['n']}" for c, x in r.get("cond", {}).items()}, r.get("error", "")[-400:], flush=True)
print("E1 끝")
