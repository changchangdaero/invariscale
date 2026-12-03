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
import re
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


_VAR = re.compile(r"\{(\w+)\}")


def _fill(text: str, values: dict) -> str:
    """'{cart}' 같은 자리를 values 의 값으로 바꾼다. 모르는 이름은 그대로 둔다 (JSON 의 중괄호와 헷갈리지 않게 \\w 만)."""
    return _VAR.sub(lambda m: str(values.get(m.group(1), m.group(0))), text)


def _dig(data, path: str):
    """'a.b.0.c' 모양의 경로로 JSON 안의 값을 꺼낸다. 없으면 None."""
    cur = data
    for part in path.split("."):
        if isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


_PREP_STATUS = re.compile(r"준비 단계 실패 \((\d+)\)")


def _failed(idx: int, error: str) -> dict:
    """준비 또는 연결 단계에서 실패해 본 요청을 보내지 못한 경우의 기록 (응답 코드 0).

    prepare_status: 준비 단계가 HTTP 응답을 받고 실패했다면 그 코드 (예: 재고가 없어 장바구니 담기가 400 으로 거절).
    연결 오류·응답 형식 오류면 None. 판정(verdict.failure_counts)이 '정상 거절'과 '예상 밖 실패'를 가를 때 쓴다
    — 예전에는 둘 다 응답 코드 0 이라 구분할 수 없었다.
    """
    now = now_us()
    m = _PREP_STATUS.match(error)
    return {"idx": idx, "status": 0, "server": None, "app_start_us": None, "app_end_us": None,
            "lock_enter_us": None, "lock_exit_us": None, "client_send_us": now, "client_recv_us": now,
            "body": "", "error": error, "prepare_status": int(m.group(1)) if m else None}


def _prepare(target: tuple[str, int], req: dict, idx: int) -> tuple[dict | None, str]:
    """요청 하나의 준비 단계(request.prepare)를 실행하고, 값이 채워진 본 요청을 돌려준다.

    준비 단계가 필요한 예 — 실제 쇼핑몰(Shopizer)의 주문:
        사람마다 먼저 장바구니를 만들고(POST /api/v1/cart → 응답의 code),
        그 code 로 결제한다(POST /api/v1/cart/{cart}/checkout).
    시나리오 모양:
        request:
          prepare:
            method: POST
            path: /api/v1/cart?store=DEFAULT
            body: {"product": "IS-1", "quantity": 1}
            save: {cart: code}        # 응답 JSON 의 code 값을 {cart} 로 저장 (점으로 깊이 지정 가능)
          method: POST
          path: /api/v1/cart/{cart}/checkout?store=DEFAULT
          body: {...  "emailAddress": "buyer{i}@example.com" ...}
    {i} 는 요청 번호(0부터)로 항상 채워진다 (사람마다 다른 이메일 등).
    request.prepare_all_first: true 면 한 명씩 조건에서도 모든 사람의 준비를 먼저 끝낸 뒤 본 요청을 차례로 보낸다
    (기본은 한 사람씩 준비→본 요청. 동시 조건은 항상 모두 준비한 뒤 본 요청만 동시에).

    반환: (본 요청 dict, "") 또는 준비 실패 시 (None, 실패 이유)
    """
    values: dict = {"i": idx}
    prep = req.get("prepare")
    if prep:
        host, port = target
        conn = http.client.HTTPConnection(host, port, timeout=30)
        try:
            body = _fill(json.dumps(prep.get("body", {}), ensure_ascii=False), values)
            conn.request(prep["method"], _fill(prep["path"], values), body=body.encode("utf-8"),
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            text = resp.read().decode("utf-8", "replace")
            if not 200 <= resp.status < 300:
                return None, f"준비 단계 실패 ({resp.status}): {text[:200]}"
            data = json.loads(text) if text else {}
            for name, path in (prep.get("save") or {}).items():
                value = _dig(data, path)
                if value is None:
                    return None, f"준비 단계 응답에 '{path}' 가 없음"
                values[name] = value
        except Exception as e:
            return None, f"준비 단계 오류: {e!r}"
        finally:
            conn.close()
    ready = {
        "method": req["method"],
        "path": _fill(req["path"], values),
        "body": json.loads(_fill(json.dumps(req.get("body", {}), ensure_ascii=False), values)),
    }
    return ready, ""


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
        if req.get("prepare_all_first"):
            # 모든 사람이 먼저 준비를 끝낸 뒤(예: 10명 모두 장바구니에 담아 둠), 본 요청만 한 명씩 차례로.
            # "담아 두고 나중에 결제"처럼 시간 차가 있는 상황 — 동시성 없이도 깨지는 로직 결함을 드러낸다.
            prepared = [_prepare(target, req, i) for i in range(n)]
            return [_send(http.client.HTTPConnection(host, port, timeout=30), ready, i) if ready
                    else _failed(i, err) for i, (ready, err) in enumerate(prepared)]
        # 기본: "사람 한 명이 준비 → 본 요청"을 끝낸 뒤 다음 사람이 시작한다.
        out = []
        for i in range(n):
            ready, err = _prepare(target, req, i)
            out.append(_send(http.client.HTTPConnection(host, port, timeout=30), ready, i) if ready
                       else _failed(i, err))
        return out

    # 동시 조건: 모든 사람의 준비 단계를 먼저 차례로 끝낸 뒤(예: 모두 장바구니에 담음),
    # 본 요청만 같은 순간에 보낸다 (예: 모두 동시에 결제). 준비 단계는 동시성 측정 대상이 아니다.
    prepared = [_prepare(target, req, i) for i in range(n)]
    results: list[dict | None] = [None] * n
    for i, (ready, err) in enumerate(prepared):
        if ready is None:
            results[i] = _failed(i, err)
    live = [i for i in range(n) if results[i] is None]
    if not live:
        return results  # type: ignore[return-value]
    # 준비에 실패한 요청은 스레드를 시작하지 않으므로 장벽의 인원에서도 뺀다.
    barrier = threading.Barrier(len(live))

    # 요청마다 늦출 시간을 미리 정해 둔다 (스레드 안에서 난수를 뽑으면 출발 직후 순서가 흔들린다)
    delays = [random.uniform(0, jitter_ms) / 1000 for _ in range(n)] if jitter_ms > 0 else [0.0] * n

    def worker(i: int) -> None:
        """연결을 미리 시도하고, 모든 시도가 끝난 시점에 연결된 요청만 함께 보낸다."""
        conn = http.client.HTTPConnection(host, port, timeout=30)
        try:
            conn.connect()
        except Exception as e:
            results[i] = _failed(i, f"연결 오류: {e!r}")

        # 연결에 실패한 스레드도 장벽에 도착해야 나머지가 함께 출발할 수 있다.
        barrier.wait()
        if results[i] is not None:
            conn.close()
            return
        if delays[i]:
            time.sleep(delays[i])   # 도착 간격 실험: 이 요청만 조금 늦게
        results[i] = _send(conn, prepared[i][0], i)

    threads = [threading.Thread(target=worker, args=(i,)) for i in live]
    for t in threads:
        t.start()
    for t in threads:
        t.join()                # 모든 응답이 끝나야 채점한다
    return results  # type: ignore[return-value]
