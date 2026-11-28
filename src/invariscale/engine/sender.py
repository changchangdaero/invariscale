"""회차 하나의 요청들을 보내고, 요청마다 무슨 일이 있었는지 기록한다.

전체 흐름에서의 위치
    runner.py 가 회차마다 send_round() 를 한 번 부른다. 모든 응답이 돌아온 뒤에야 돌아온다.
    (응답을 다 받기 전에 채점하면 아직 처리 중인 요청이 빠져 결과가 틀어진다)

'동시에' 보내는 방법
    스레드 N개가 각자 미리 연결을 맺어 둔 뒤 장벽(threading.Barrier)에서 기다린다.
    N번째 스레드가 도착하는 순간 모두 함께 출발한다.
    연결을 미리 맺는 이유: TCP 연결 맺는 시간(수 ms)이 스레드마다 달라 출발이 어긋나는 것을 막는다.

요청 기록에 남기는 값 (리포트의 '증거'와 원인 판정에 쓰인다)
    status          HTTP 응답 코드 (201 성공, 409 거절, 0 = 연결 자체 실패)
    server          처리한 서버의 호스트명 (응답 헤더 X-Server-Id)
    app_start_us    앱이 처리를 시작한 시각 (X-Start-Us, epoch 마이크로초)
    app_end_us      앱이 처리를 끝낸 시각 (X-End-Us)
    lock_enter_us   앱이 잠금에 들어간 시각 (X-Lock-Enter-Us, 잠금이 없으면 None)
    lock_exit_us    앱이 잠금에서 나온 시각 (X-Lock-Exit-Us)
    client_send_us  실행기가 보낸 시각
    client_recv_us  실행기가 응답을 받은 시각
    body            응답 본문
    error           실패했을 때 예외 내용 (성공이면 None)
    잠금 시각은 verdict.py 가 "잠금이 없음"과 "잠금이 커밋 전에 풀림"을 가르는 데 쓴다.
"""
from __future__ import annotations

import http.client
import json
import random
import threading
import time


def now_us() -> int:
    """현재 시각(epoch 마이크로초). 앱이 헤더로 주는 시각과 같은 기준이다."""
    return time.time_ns() // 1000


def _header_int(headers, name: str) -> int | None:
    """응답 헤더 값을 정수로. 헤더가 없으면 None (잠금이 없는 버전은 잠금 헤더를 안 보낸다)."""
    v = headers.get(name)
    return int(v) if v else None


def _send(conn: http.client.HTTPConnection, req: dict, idx: int) -> dict:
    """요청 하나를 보내고 기록(dict)을 돌려준다. 실패해도 예외를 던지지 않고 기록에 남긴다.

    실패한 요청을 빼 버리면 "10개 중 몇 개가 처리됐나"가 틀어지므로, 실패도 한 건으로 남긴다.
    """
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
    except Exception as e:
        return {"idx": idx, "status": 0, "server": None, "app_start_us": None, "app_end_us": None,
                "lock_enter_us": None, "lock_exit_us": None, "client_send_us": t0,
                "client_recv_us": now_us(), "body": "", "error": repr(e)}
    finally:
        conn.close()


def send_round(target: tuple[str, int], req: dict, n: int, concurrent: bool, jitter_ms: float = 0) -> list[dict]:
    """같은 요청 n 개를 보내고, 요청 순서(idx)대로 기록 목록을 돌려준다.

    인자
        target      (host, port) — 실험 구성에서는 nginx 주소
        req         시나리오의 request {method, path, body}
        n           보낼 요청 수 (시나리오의 concurrency)
        concurrent  True 면 n 개를 같은 순간에, False 면 하나씩 차례로 (앞 응답을 받은 뒤 다음)
        jitter_ms   도착 간격 실험용 (기본 0). 0 보다 크면 장벽에서 함께 출발한 뒤
                    요청마다 0 ~ jitter_ms 밀리초 사이에서 무작위로 늦게 보낸다.
                    실제 트래픽처럼 요청이 조금씩 흩어져 들어오는 상황을 흉내 내서,
                    "요청이 얼마나 가까이 몰려야 결함이 드러나나"를 잰다.
    반환
        길이 n 의 요청 기록 목록 (모듈 설명 참고)
    """
    host, port = target
    if not concurrent:
        # C1 (순차): 앞 요청이 끝난 뒤 다음 요청. 동시성이 전혀 없는 기준 조건이다.
        return [_send(http.client.HTTPConnection(host, port, timeout=30), req, i) for i in range(n)]

    results: list[dict | None] = [None] * n
    barrier = threading.Barrier(n)

    # 요청마다 늦출 시간을 미리 정해 둔다 (스레드 안에서 난수를 뽑으면 출발 직후 순서가 흔들린다)
    delays = [random.uniform(0, jitter_ms) / 1000 for _ in range(n)] if jitter_ms > 0 else [0.0] * n

    def worker(i: int) -> None:
        conn = http.client.HTTPConnection(host, port, timeout=30)
        conn.connect()          # 연결은 미리 맺어 두고 (출발 시각 어긋남 방지)
        barrier.wait()          # n 개 스레드가 모두 모이면 동시에 출발
        if delays[i]:
            time.sleep(delays[i])   # 도착 간격 실험: 이 요청만 조금 늦게
        results[i] = _send(conn, req, i)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()                # 모든 응답이 끝나야 채점한다
    return results  # type: ignore[return-value]
