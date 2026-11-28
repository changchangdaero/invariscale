"""회차 하나의 요청을 보낸다. 동시 조건에서는 모든 스레드가 장벽(Barrier)에서 기다렸다가 함께 출발한다."""
import http.client
import json
import threading
import time


def now_us() -> int:
    return time.time_ns() // 1000


def _header_int(headers, name):
    v = headers.get(name)
    return int(v) if v else None


def _send(conn, req, idx):
    body = json.dumps(req.get("body", {}))
    t0 = now_us()
    try:
        conn.request(req["method"], req["path"], body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = resp.read().decode("utf-8", "replace")
        h = resp.headers
        return {
            "idx": idx, "status": resp.status, "server": h.get("X-Server-Id"),
            "app_start_us": _header_int(h, "X-Start-Us"), "app_end_us": _header_int(h, "X-End-Us"),
            "lock_enter_us": _header_int(h, "X-Lock-Enter-Us"), "lock_exit_us": _header_int(h, "X-Lock-Exit-Us"),
            "client_send_us": t0, "client_recv_us": now_us(), "body": data, "error": None,
        }
    except Exception as e:  # 실패한 요청도 기록에 남긴다
        return {"idx": idx, "status": 0, "server": None, "app_start_us": None, "app_end_us": None,
                "lock_enter_us": None, "lock_exit_us": None, "client_send_us": t0,
                "client_recv_us": now_us(), "body": "", "error": repr(e)}
    finally:
        conn.close()


def send_round(target, req, n: int, concurrent: bool):
    host, port = target
    if not concurrent:
        return [_send(http.client.HTTPConnection(host, port, timeout=30), req, i) for i in range(n)]

    results = [None] * n
    barrier = threading.Barrier(n)

    def worker(i):
        conn = http.client.HTTPConnection(host, port, timeout=30)
        conn.connect()          # 연결은 미리 맺어 두고
        barrier.wait()          # 모든 스레드가 모이면 동시에 출발
        results[i] = _send(conn, req, i)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()                # 모든 응답이 끝나야 채점한다
    return results
