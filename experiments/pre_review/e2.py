"""E2: k6 로 요청 10개를 동시에 보내고, 끝난 뒤 DB 규칙을 SQL 로 확인하는 비교 방법 (InvariScale 을 쓰지 않는다).

버전 4개 x 서버 1대·3대, 30회. k6 는 10명이 한 번씩 보낸다. 실행: python e2.py   결과: results/e2.json
"""
import json
import os
import subprocess
import time
from common import HERE, OUT, init_dir

K6 = """import http from 'k6/http';
export const options = { scenarios: { s: { executor: 'per-vu-iterations', vus: 10, iterations: 1 } } };
export default function () {
  http.post('http://nginx/orders', JSON.stringify({ productId: 1 }), { headers: { 'Content-Type': 'application/json' } });
}
"""
CHECK = "SELECT (SELECT COUNT(*) FROM orders), (SELECT qty FROM stock WHERE product_id=1)"


def sh(args, env=None, inp=None):
    return subprocess.run(args, cwd=HERE, input=inp, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env={**os.environ, **(env or {})}, timeout=600)


def sql(q):
    """mysql 컨테이너 안에서 SQL 을 실행하고 결과 글자를 돌려준다."""
    r = sh(["docker", "exec", "-i", "ivpre-mysql-1", "mysql", "-ushop", "-pshop", "-N", "shop"], inp=q)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return r.stdout.strip()


res = {}
for v in ("none", "sync", "sync_in_tx", "cond"):
    for n in (1, 3):
        env = {"APP_IMAGE": f"ivpre/mini:{v}", "INIT_DIR": init_dir(v, "").as_posix(), "POOL_SIZE": str(30 // n)}
        sh(["docker", "compose", "down", "-v"], env)
        up = sh(["docker", "compose", "up", "-d", "--wait", "--scale", f"app={n}"], env)
        if up.returncode:
            res[f"{v}-{n}"] = {"error": up.stderr[-500:]}
            continue
        time.sleep(8)
        viol, sold = 0, []
        for i in range(33):                                  # 앞의 3회는 예열이라 세지 않는다 (E1 과 같음)
            sql("DELETE FROM orders; UPDATE stock SET qty=1 WHERE product_id=1;")
            k = sh(["docker", "run", "--rm", "-i", "--network", "ivpre_default", "grafana/k6:0.54.0", "run", "-q", "-"], inp=K6)
            if k.returncode:
                raise RuntimeError(k.stderr[-800:])
            orders, qty = map(int, sql(CHECK).split())
            if i >= 3:
                sold.append(orders)
                viol += orders > 1 or qty < 0 or 1 - orders != qty
        res[f"{v}-{n}"] = {"viol": viol, "n": len(sold), "sold": sold}
        print(v, n, viol, sold, flush=True)
        (OUT / "e2.json").write_text(json.dumps(res), encoding="utf-8")
sh(["docker", "compose", "down", "-v"], {"INIT_DIR": init_dir("none", "").as_posix()})
print("E2 끝")
