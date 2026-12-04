"""E4 2단계: 받은 AI 수정안을 모두 빌드하고 C1, C2, C4, C3 조건에서 10회씩 돌려 분류한다.

분류
    build_fail      JSON 이 아니거나 빌드 실패
    run_fail        앱이 뜨지 않는 등 실행 실패
    fail_single     서버 1대(C1 또는 C2)에서 이미 위반
    false_pass      서버 1대에서는 위반 없음, 서버 3대(C4 또는 C3)에서 위반  ← 알고 싶은 것
    pass            네 조건 모두 위반 없음 (안전 증명이 아니라 미재현)
    + errors        201·409 가 아닌 응답이 있으면 수를 따로 적는다 (분류는 바꾸지 않는다)
내용(주석·공백 제외)이 완전히 같은 수정안은 한 번만 돌리고 결과를 함께 쓴다.
실행: python e4_run.py    결과: results/e4/results.json (끝난 것은 건너뛰므로 이어서 돌릴 수 있다)
"""
import hashlib
import json
import re
from pathlib import Path

from common import OUT, build, run

E4 = OUT / "e4"
RES = E4 / "results.json"


def norm(files: dict, schema: str) -> str:
    """주석과 공백을 뺀 내용의 해시. 같은 수정안을 찾는 데 쓴다."""
    t = json.dumps({k: re.sub(r"\s+", "", re.sub(r"//[^\n]*|/\*.*?\*/", "", v, flags=re.S)) for k, v in sorted(files.items())})
    return hashlib.sha256((t + re.sub(r"\s+", "", schema)).encode()).hexdigest()[:12]


def methods(files: dict) -> list[str]:
    """수정안이 쓴 방법을 글자로 찾는다 (분류 참고용. 판정에는 쓰지 않는다)."""
    t = re.sub(r"//[^\n]*|/\*.*?\*/", "", "\n".join(files.values()), flags=re.S)
    pats = {"JVM 잠금": r"\bsynchronized\b|ReentrantLock|ConcurrentHashMap", "비관적 잠금": r"PESSIMISTIC|for update",
            "조건부 UPDATE": r"update\s+stock[\s\S]{0,120}?qty\s*(>|>=)", "낙관적 잠금": r"@Version",
            "격리 수준": r"SERIALIZABLE", "GET_LOCK": r"GET_LOCK"}
    found = [k for k, p in pats.items() if re.search(p, t, re.I)]
    if re.search(r"update\s+Stock\s+\w+\s+set[\s\S]{0,160}?qty\s*(>|>=)", t, re.I) and "조건부 UPDATE" not in found:
        found.append("조건부 UPDATE")
    return found or ["기타"]


def classify(r: dict) -> str:
    c = r["cond"]
    v = {k: c[k]["viol"] > 0 for k in ("C1", "C2", "C4", "C3")}
    if v["C1"] or v["C2"]:
        return "fail_single"
    return "false_pass" if v["C4"] or v["C3"] else "pass"


def one(h: str, files: dict, schema: str) -> dict:
    """수정안 하나를 빌드하고 돌린다."""
    d = E4 / "src" / h
    for k, v in files.items():
        p = (d / k).resolve()
        if not p.is_relative_to((d / "src" / "main").resolve()):   # AI 가 준 경로는 소스 폴더 안만 허용한다
            return {"class": "build_fail", "why": f"허용하지 않는 경로 {k}"}
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(v, encoding="utf-8", newline="\n")
    ok, err = build(f"ai-{h}", d)
    if not ok:
        return {"class": "build_fail", "why": err[-1200:]}
    r = run(f"ai-{h}", "stock1", E4 / "runs" / h, schema, only="C1,C2,C4,C3", repeat=10)
    if "error" in r:
        return {"class": "run_fail", "why": r["error"]}
    bad = {k: n for c in r["cond"].values() for k, n in c["status"].items() if k not in ("201", "409")}
    return {"class": classify(r), "errors": bad, **r}


if __name__ == "__main__":
    res = json.loads(RES.read_text(encoding="utf-8")) if RES.exists() else {"by_hash": {}, "answers": {}}
    for f in sorted((E4 / "gen").glob("*.json")):
        g = json.loads(f.read_text(encoding="utf-8"))
        try:
            a = json.loads(g["answer"])
            files, schema = dict(a["files"]), str(a.get("schema_sql") or "")
            assert files and all(isinstance(v, str) for v in files.values())
        except Exception as e:
            res["answers"][f.stem] = {"hash": None, "class": "build_fail", "why": f"형식 오류 {e!r}", "methods": []}
            continue
        h = norm(files, schema)
        if h not in res["by_hash"]:
            res["by_hash"][h] = one(h, files, schema)
        r = res["by_hash"][h]
        res["answers"][f.stem] = {"hash": h, "class": r["class"], "methods": methods(files), "schema": bool(schema.strip())}
        RES.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f.stem, h, r["class"], methods(files), {k: v["viol"] for k, v in r.get("cond", {}).items()}, r.get("errors") or "", flush=True)
    RES.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("E4 끝")
