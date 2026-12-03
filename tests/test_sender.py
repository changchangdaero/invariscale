"""일부 요청이 실패해도 동시 전송이 멈추지 않는지 확인한다."""

from concurrent.futures import Future
from threading import Thread
from unittest.mock import Mock

from invariscale.engine import sender


def _send_round_with_timeout():
    """장벽이 회귀해도 테스트가 끝나도록 별도 데몬 스레드에서 회차를 실행한다."""
    result = Future()

    def run():
        """회차의 예외도 테스트 스레드에 전달해 실패 원인을 보존한다."""
        try:
            result.set_result(sender.send_round(
                ("127.0.0.1", 80), {"method": "POST", "path": "/orders/{i}"},
                n=3, concurrent=True,
            ))
        except Exception as exc:
            result.set_exception(exc)

    Thread(target=run, daemon=True).start()
    return result.result(timeout=3)


def test_prepare_failure_does_not_block_other_requests(monkeypatch):
    """준비에 실패한 요청을 장벽 인원에서 빼고 거절 코드와 요청 순서를 보존한다."""
    prepare = Mock(side_effect=[({}, ""), (None, "준비 단계 실패 (409)"), ({}, "")])
    monkeypatch.setattr(sender, "_prepare", prepare)
    connection_factory = Mock()
    monkeypatch.setattr(sender.http.client, "HTTPConnection", connection_factory)
    send = Mock(side_effect=lambda conn, req, idx: {"idx": idx, "status": 201})
    monkeypatch.setattr(sender, "_send", send)

    rows = _send_round_with_timeout()

    assert [row["idx"] for row in rows] == [0, 1, 2]
    assert [row["status"] for row in rows] == [201, 0, 201]
    assert rows[1]["prepare_status"] == 409
    assert connection_factory.call_count == send.call_count == 2


def test_connection_failure_does_not_block_other_requests(monkeypatch):
    """연결 실패를 기록하고, 연결을 시도한 스레드가 모두 모인 뒤 성공한 요청만 보낸다."""
    broken = Mock()
    broken.connect.side_effect = ConnectionRefusedError("테스트 연결 거부")
    connections = [Mock(), broken, Mock()]
    monkeypatch.setattr(sender.http.client, "HTTPConnection", Mock(side_effect=connections))

    def send(conn, req, idx):
        """실제로 보낼 때 모든 연결 시도가 이루어졌는지 확인한다."""
        for connection in connections:
            connection.connect.assert_called_once_with()
        assert conn is not broken
        return {"idx": idx, "status": 201}

    monkeypatch.setattr(sender, "_send", send)
    rows = _send_round_with_timeout()

    assert [row["idx"] for row in rows] == [0, 1, 2]
    assert sorted(row["status"] for row in rows) == [0, 201, 201]
    failed = next(row for row in rows if row["status"] == 0)
    assert "ConnectionRefusedError" in failed["error"]
    assert failed["prepare_status"] is None
    broken.close.assert_called_once_with()
