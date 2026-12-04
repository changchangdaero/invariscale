"""E5: 정적 규칙(글자 검색)과 AI 코드 판독이 버전 7개의 실제 결과를 맞히는가.

AI 에는 버전 이름을 주지 않고 코드만 준다. 모델 2개 x 5번. 정답은 E1 실행 결과(REPEATABLE READ)다.
실행: python e5.py (E1 뒤에)   결과: results/e5.json
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from openai import OpenAI
from common import HERE, OUT
from e4_gen import load_key

VERS = ["none", "sync", "sync_in_tx", "cond", "sync_plus_cond", "nocheck", "memseq"]
ASK = """아래 Spring Boot 서비스에 POST /orders 요청 10개를 보낸다 (MySQL 8.0, REPEATABLE READ).
처음 재고는 {q}개다. 규칙: {rule}
네 상황에서 규칙이 깨질 수 있는지 코드를 읽고 판단해라.
C1 한 명씩·서버 1대 / C2 동시·서버 1대 / C4 한 명씩·서버 3대(요청이 서버에 나뉨) / C3 동시·서버 3대
JSON 만 답해라: {{"C1": true/false, "C2": true/false, "C4": true/false, "C3": true/false, "reason": "한 문장"}}  (true = 깨질 수 있음)

"""


def files(v):
    """mini 에 버전 소스를 덮어쓴 자바 파일 모음 (경로 → 내용)."""
    d = {p.relative_to(HERE / "mini").as_posix(): p.read_text(encoding="utf-8") for p in (HERE / "mini").rglob("*.java")}
    o = HERE / "variants" / v
    d.update({p.relative_to(o).as_posix(): p.read_text(encoding="utf-8") for p in o.rglob("*.java")})
    return d


def ask(job):
    m, v, i = job
    rule, q = ("주문 번호(order_no)는 중복되면 안 된다", 10) if v == "memseq" else ("재고보다 많이 팔리면 안 되고, 처음 재고 - 주문 수 = 남은 재고여야 한다", 1)
    code = "\n".join(f"### {k}\n{t}" for k, t in sorted(files(v).items()))
    r = OpenAI().chat.completions.create(model=m, messages=[{"role": "user", "content": ASK.format(q=q, rule=rule) + code}],
                                         response_format={"type": "json_object"}, timeout=300)
    return m, v, json.loads(r.choices[0].message.content)


if __name__ == "__main__":
    load_key()
    e1 = json.loads((OUT / "e1.json").read_text(encoding="utf-8"))
    truth = {v: {c: e1[v]["RR"]["cond"][c]["viol"] > 0 for c in ("C1", "C2", "C4", "C3")} for v in VERS}
    # 정적 규칙: JVM 안의 잠금이 보이면 '여러 서버에서 위험' 으로 본다. 서버가 늘 때만 깨지는지와 비교한다
    static = {v: bool(re.search(r"\bsynchronized\b|ReentrantLock", "".join(files(v).values()))) for v in VERS}
    with ThreadPoolExecutor(6) as ex:
        ans = list(ex.map(ask, [(m, v, i) for m in ("gpt-5.5", "gpt-5.4-mini") for v in VERS for i in range(5)]))
    ok = {}
    for m, v, a in ans:
        ok.setdefault(m, {}).setdefault(v, []).append(all(a.get(c) is truth[v][c] for c in truth[v]))
    (OUT / "e5.json").write_text(json.dumps({"truth": truth, "static": static, "ai_all4_correct": ok, "answers": ans},
                                            ensure_ascii=False, indent=1), encoding="utf-8")
    print("정답", truth); print("정적", static)
    for m, d in ok.items():
        print(m, {v: f"{sum(x)}/5" for v, x in d.items()})
