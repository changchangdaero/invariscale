"""E3: 기존 AI 수정안(Shopizer) 4개를 재고 2·5·10개로 재검사. 조건당 10회, 요청 10개 (담아 두고 결제).

실행: python e3.py   결과: results/e3.json
소스(.src)에 patch 를 적용해 이미지를 만든 뒤 같은 patch 를 거꾸로 적용해 되돌린다.
"""
import csv
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import common  # noqa: F401  (불러오기만 해도 실행 중 절전을 막는다)

HERE = Path(__file__).resolve().parent
SHOP = HERE.parent / "shopizer"
EV = HERE.parents[1] / "evidence"
OUT = HERE / "results" / "e3"
PATCH = {"first": EV / "a1_shopizer/ai_fix_first/fix.patch",
         **{f"r{k}": EV / f"exp9b_fix_repeat/patch-{k}.patch" for k in (1, 2, 3)}}
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}


def sh(args, **env):
    return subprocess.run(args, cwd=SHOP, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env={**ENV, **env}, timeout=3600)


def scenario(q):
    """담아 두고 결제 시나리오에서 처음 재고 1 을 q 로 바꾼 파일을 만든다."""
    t = (SHOP / "scenarios/shopizer_cart_first.yaml").read_text(encoding="utf-8")
    for old, new in (("SET QUANTITY = 1 ", f"SET QUANTITY = {q} "), ("0) <= 1 FROM", f"0) <= {q} FROM"),
                     ("SELECT (1 - (SELECT", f"SELECT ({q} - (SELECT")):
        assert t.count(old) == 1, (old, t.count(old))
        t = t.replace(old, new)
    p = OUT / f"cart_first_q{q}.yaml"
    p.write_text(t, encoding="utf-8", newline="\n")
    return p


OUT.mkdir(parents=True, exist_ok=True)
assert not sh(["git", "-C", ".src", "status", "--short"]).stdout, "시작 전 소스에 변경이 있다"
J = HERE / "results/e3.json"
res = json.loads(J.read_text(encoding="utf-8")) if J.exists() else {}   # 끝난 수정안은 건너뛰고 이어서 돌린다
for name, patch in PATCH.items():
    if len(res.get(name, {})) == 3:
        continue
    a = sh(["git", "-C", ".src", "apply", "--recount", "--ignore-whitespace", "--whitespace=nowarn", str(patch)])
    if a.returncode:
        res[name] = {"error": "patch: " + a.stderr[-400:]}
        print(name, res[name], flush=True)
        continue
    try:
        b = sh([os.environ.get("BASH_EXE", "bash"), "build_fix.sh"], FIX_TAG=f"3.2.0-pre-{name}")
    finally:
        # 거꾸로 적용하면 공백을 무시한 자리의 들여쓰기가 달라진다 (2026-12-04 r2 에서 발견). 기준 커밋의 파일로 되돌린다.
        # 실행 전에 변경이 0개임을 아래 시작 부분에서 확인하므로 지워지는 것은 이 패치뿐이다
        rv = sh(["git", "-C", ".src", "checkout", "--", "."])
        assert rv.returncode == 0, rv.stderr
        assert not sh(["git", "-C", ".src", "status", "--short"]).stdout, "소스가 원래대로 돌아오지 않았다"
    if b.returncode:
        res[name] = {"error": "build: " + (b.stdout + b.stderr)[-600:]}
        print(name, res[name], flush=True)
        continue
    res[name] = {}
    for q in (2, 5, 10):
        o = OUT / f"{name}-q{q}"
        r = sh([sys.executable, "-m", "invariscale", "run", str(scenario(q)), "--json", "--repeat", "10", "--out", str(o),
                "--app-env", f"SHOPIZER_IMAGE=invariscale/shopizer:3.2.0-pre-{name}"])
        if not (o / "summary.json").exists():
            res[name][q] = {"error": (r.stdout + r.stderr)[-600:]}
        else:
            d = json.loads((o / "summary.json").read_text(encoding="utf-8"))
            rows = list(csv.DictReader(open(o / "rounds.csv", encoding="utf-8-sig")))
            rq = list(csv.DictReader(open(o / "requests.csv", encoding="utf-8-sig")))
            res[name][q] = {"kind": d["verdict"]["kind"], "cond": {c: {
                "viol": v["violations"], "n": v["rounds"],
                "sold_left": dict(Counter(f"{x['이번 회차 주문 수량']}/{x['남은 재고']}" for x in rows if x["condition"] == c)),
                "status": dict(Counter(x["status"] for x in rq if x["condition"] == c))} for c, v in d["conditions"].items()}}
        print(name, q, json.dumps(res[name][q], ensure_ascii=False), flush=True)
        (HERE / "results/e3.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("E3 끝")
