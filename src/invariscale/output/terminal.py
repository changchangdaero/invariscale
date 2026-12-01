"""`invariscale run` 의 기본 터미널 화면 (발표자료 슬라이드 13 모양).

화면은 두 부분이다.

1) 실행 중: 상황별 결과표가 그 자리에서 갱신된다 (LiveTable)

    시나리오  재고 초과 판매    규칙 3개    상황 3개 × 30회
    ──────────────────────────────────────────────────────
      상황              위반        결과
      한 명씩 · 1대       0 / 30     ✓ 통과
      동시 · 1대          0 / 30     ✓ 통과
      동시 · 3대          4 / 12     … 실행 중

2) 끝난 뒤: 판정 요약 (render_summary)

    ✕ 판정: 위반
    의심 원인    잠금이 서버 안에서만 통함 (서버마다 잠금이 따로 있음)
                 → 서버 1대에선 막혔지만 서버 3대에선 여전히 뚫림 · 아직 덜 고쳐진 상태
    깨진 규칙    초과 판매 없음 (성공 주문 ≤ 초기 재고 1)
                 그 회차 결과: 남은 재고 0 · 성공 주문 수 3
    증거 (동시 · 3대, 1회차)
      app-2  21:11:30.003   재고 읽음
      app-3  21:11:30.003   재고 읽음          ← 끼어듦 (app-2 커밋 전)
      …
    고치는 방향  …
    결과 파일    results/…  (report.txt · rounds.csv · requests.csv · sql_log/)
    종료 코드    1   (CI에 붙이면 배포 차단)

자세한 내용(요청별 시각, 신뢰구간, 원본 SQL)은 결과 폴더의 report.txt 에 그대로 남는다.

터미널이 아닐 때 (CI 로그, 파일로 넘길 때)
    제자리 갱신과 색을 쓰지 않는다. 상황이 끝날 때마다 결과 줄을 한 번씩만 찍는다.
    NO_COLOR 환경 변수가 있으면 터미널이어도 색을 끈다 (https://no-color.org 관례).
"""
from __future__ import annotations

import os
import sys
from typing import TextIO

from invariscale.model import (KIND_C2_UNKNOWN, KIND_EARLY_RELEASE, KIND_INVALID, KIND_LOCAL_LOCK, KIND_LOGIC,
                               KIND_NO_GUARD, RunResult)
from invariscale.output.humanize import clock, pick_race, race_lines
from invariscale.output.textutil import pad, wilson

RULE = "─" * 62
LABEL_W = 13          # '의심 원인    ' 처럼 왼쪽 제목 칸의 폭 (한글 폭 기준)

# 판정 종류 → 화면에 쓸 짧은 원인 문장과 한 줄 설명.
# 긴 설명(verdict.cause)은 report.txt 에 남기고, 화면에는 한눈에 읽히는 문장만 쓴다.
SHORT_CAUSE = {
    # 문구 원칙: '무엇이 잘못인가'보다 '지금 어떤 상태인가'가 읽히게.
    # 예전 문구("서버 안에서만 막는 잠금")는 잠금 자체가 오류처럼 들려, '막는 장치 없음'을 synchronized 로 고친 뒤
    # 새 오류가 생긴 것처럼 오해됐다. 실제로는 같은 문제를 반만 고친 상태라는 것을 드러낸다.
    KIND_LOCAL_LOCK: ("잠금이 서버 안에서만 통함 (서버마다 잠금이 따로 있음)",
                      "→ 서버 1대에선 막혔지만 서버 {servers}대에선 여전히 뚫림 · 아직 덜 고쳐진 상태"),
    KIND_NO_GUARD: ("동시 요청을 막는 장치가 없음 (같은 재고를 동시에 읽고 각자 처리)",
                    "→ 서버 1대에서도 동시에 오면 뚫림"),
    KIND_EARLY_RELEASE: ("잠금이 커밋 전에 풀림",
                         "→ 잠금은 차례로 지났는데도 여러 건 성공"),
    KIND_C2_UNKNOWN: ("막는 장치 없음, 또는 잠금이 커밋 전에 풀림",
                      "→ 서버 1대 동시 요청에서도 위반 (둘을 가를 잠금 기록 없음)"),
    KIND_LOGIC: ("동시성과 무관한 로직 오류",
                 "→ 한 명씩 차례로 보내도 위반"),
}


class Style:
    """색 입히기. 색을 쓸 수 없는 곳에서는 글자를 그대로 돌려준다."""

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.enabled else text

    def ok(self, text: str) -> str:      # 초록
        return self._wrap("32", text)

    def bad(self, text: str) -> str:     # 빨강
        return self._wrap("31", text)

    def dim(self, text: str) -> str:     # 흐리게
        return self._wrap("2", text)

    def bold(self, text: str) -> str:
        return self._wrap("1", text)


def supports_live(stream: TextIO) -> bool:
    """제자리 갱신·색을 쓸 수 있는 터미널인지. 파일·파이프·CI 로그면 False."""
    return hasattr(stream, "isatty") and stream.isatty()


def _row(label: str, count: str, status: str) -> str:
    """결과표 한 줄. 한글 폭을 고려해 열을 맞춘다."""
    return f"  {pad(label, 18)}{pad(count, 11)}{status}"


class LiveTable:
    """engine 이벤트를 받아 상황별 결과표를 그린다 (runner.run_scenario 의 on_event 로 넘긴다).

    터미널이면: 표 전체를 먼저 그리고, 이벤트가 올 때마다 커서를 표 첫 줄로 올려 다시 그린다.
    터미널이 아니면: 상황이 끝날 때마다 그 줄만 한 번 찍는다.
    """

    def __init__(self, scn: dict, conditions: list[dict], out: TextIO | None = None):
        self.out = out or sys.stdout
        self.live = supports_live(self.out)
        self.style = Style(self.live and "NO_COLOR" not in os.environ)
        self.scn = scn
        self.conditions = conditions
        self.repeat = scn["repeat"]
        # 상황 ID → 지금 보여 줄 (위반 칸, 결과 칸)
        self.cells = {c["id"]: ("", self.style.dim("대기")) for c in conditions}
        self.violations = {c["id"]: 0 for c in conditions}
        self._drawn = False

    # ── 이벤트 처리 ──────────────────────────────────────────────

    def __call__(self, kind: str, cond: dict, *args) -> None:
        cid = cond["id"]
        if kind == "condition_start":
            self.cells[cid] = ("", self.style.dim(f"… 서버 {cond['servers']}대 띄우는 중"))
        elif kind == "env_ready":
            self.cells[cid] = ("0 / 0", self.style.dim("… 실행 중"))
        elif kind == "round_done":
            k, violated = args
            if violated:
                self.violations[cid] += 1
            self.cells[cid] = (f"{self.violations[cid]} / {k}", self.style.dim("… 실행 중"))
        elif kind == "condition_done":
            result = args[0]
            status = self.style.bad("✕ 위반") if result.violations else self.style.ok("✓ 통과")
            self.cells[cid] = (f"{result.violations} / {result.rounds}", status)
            if not self.live:
                # 터미널이 아니면 끝난 상황만 한 줄 찍는다 (제자리 갱신을 못 하므로)
                self._header_once()
                print(_row(cond["label"], *self.cells[cid]), file=self.out, flush=True)
        if self.live:
            self._redraw()

    # ── 그리기 ──────────────────────────────────────────────────

    def header(self) -> list[str]:
        """표 위의 머리줄 (시나리오 이름, 규칙 수, 상황 수 × 회차)."""
        scn = self.scn
        title = (f"시나리오  {scn['name']}    규칙 {len(scn['invariants'])}개    "
                 f"상황 {len(self.conditions)}개 × {self.repeat}회")
        if scn["concurrency"] != 10:
            title += f"    동시 요청 {scn['concurrency']}개"
        if scn.get("jitter_ms"):
            title += f"    도착 간격 0~{scn['jitter_ms']:g}ms"
        return [title, RULE, _row("상황", "위반", "결과")]

    def _header_once(self) -> None:
        if not self._drawn:
            print("\n".join(self.header()), file=self.out, flush=True)
            self._drawn = True

    def _redraw(self) -> None:
        rows = [_row(c["label"], *self.cells[c["id"]]) for c in self.conditions]
        if not self._drawn:
            self._header_once()
        else:
            # 커서를 표의 첫 줄로 올린다 (ESC[nF: n줄 위 줄의 맨 앞)
            self.out.write(f"\x1b[{len(rows)}F")
        for line in rows:
            # ESC[2K: 그 줄을 지우고 다시 쓴다 (이전 글자가 길었을 때 남지 않게)
            self.out.write("\x1b[2K" + line + "\n")
        self.out.flush()

    def finish(self) -> None:
        """실행이 끝난 뒤 표 아래 구분선을 긋는다. 한 번도 그리지 못했으면 표를 그린다."""
        if not self._drawn:
            self._header_once()
            for c in self.conditions:
                print(_row(c["label"], *self.cells[c["id"]]), file=self.out)
        print(RULE, file=self.out, flush=True)


def render_summary(result: RunResult, style: Style, exit_code: int) -> str:
    """끝난 뒤 보여 줄 판정 요약 (모듈 설명의 2번)."""
    v, scn, meta = result.verdict, result.scenario, result.meta
    labels = scn.get("labels", {})
    lines: list[str] = []
    w = lines.append

    def field(title: str, text: str) -> None:
        """'의심 원인    …' 처럼 왼쪽 제목 칸을 맞춘 한 줄."""
        w(f"{pad(title, LABEL_W)}{text}")

    def cont(text: str) -> None:
        """제목 없이 이어지는 줄 (제목 칸만큼 들여 쓴다)."""
        w(" " * LABEL_W + text)

    if v.kind == KIND_INVALID:
        # ── 검사 무효: 위반은 없지만 요청이 처리되지 않았거나 예상 밖 이유로 실패함 ──
        w(style.bad("⚠ 판정: 검사 무효") + " (요청이 제대로 처리되지 않아 검사가 성립하지 않음)")
        w("")
        field("관찰", v.observed)
        field("원인", v.cause)
        field("고칠 곳", v.next_step)
    elif not v.violated:
        # ── 통과 ──
        w(style.ok("✓ 판정: 통과") + " (모든 상황에서 규칙이 지켜짐)")
        w("")
        hi = max(wilson(0, c.rounds)[1] for c in result.conditions)
        n = min(c.rounds for c in result.conditions)
        field("주의", f"결함이 없다는 증명은 아님 — 상황당 위반 확률 상한 약 {hi * 100:.0f}% ({n}회 기준)")
        cont("더 확인하려면 --repeat 를 늘리세요")
    else:
        # ── 위반 ──
        first = result.by_id[v.first_condition["id"]]
        rec = first.first_violation_record()

        w(style.bad("✕ 판정: 위반"))
        w("")
        short, why = SHORT_CAUSE.get(v.kind, (v.cause, ""))
        field("의심 원인", style.bold(short))
        if why:
            cont(why.format(servers=v.first_condition["servers"]))

        # 처음 위반 회차에서 깨진 첫 규칙 + 그 회차의 관찰값
        field("깨진 규칙", rec["violated"][0])
        if len(rec["violated"]) > 1:
            cont(f"외 {len(rec['violated']) - 1}개: " + ", ".join(rec["violated"][1:]))
        if rec["observed"]:
            cont(style.dim("그 회차 결과: " + " · ".join(f"{k} {val}" for k, val in rec["observed"].items())))
        w("")

        w(f"증거 ({first.condition['label']}, {first.first_violation}회차)")
        for line in _evidence(first, rec, labels):
            w(line)
        w("")
        field("고치는 방향", v.next_step)
        for note in v.warnings:
            # 위반은 사실이지만, 예상 밖 실패로 동시 요청이 줄었을 수 있음을 함께 알린다
            field("주의", style.bad(note))

    w("")
    out = meta.get("out_dir", "")
    has_sql = any(r.get("sql_rows") for c in result.conditions for r in c.round_records)
    names = "report.txt · rounds.csv · requests.csv" + (" · sql_log/" if has_sql else "")
    field("결과 파일", f"{out}")
    cont(style.dim(f"({names})"))
    note = {1: "CI에 붙이면 배포 차단", 3: "시나리오를 고쳐야 함"}.get(exit_code, "통과")
    field("종료 코드", f"{exit_code}   ({note})")
    return "\n".join(lines)


def _evidence(first, rec: dict, labels: dict[str, str]) -> list[str]:
    """증거 줄. 경합 SQL 이 있으면 그것을, 없으면 요청 기록으로 대신한다."""
    race = pick_race(rec)
    if race:
        a, b, table = race
        out = []
        for t, server, text, marker in race_lines(a, b, table, labels):
            out.append(f"  {pad(server, 7)}{clock(t)}   {pad(text, 28)}{marker}".rstrip())
        more = len(rec["races"]) - 1
        if more > 0:
            out.append(f"  (같은 모양의 경합 쌍 {more}개 더 · 자세히는 report.txt [5])")
        return out

    # 쿼리 기록을 껐거나, SQL 로는 경합이 안 보일 때: 어느 서버에서 몇 건 성공했는지라도 보여 준다
    ok = [q for q in rec["requests"] if 200 <= q["status"] < 300]
    by_server: dict[str, int] = {}
    for q in ok:
        name = first.server_names.get(q["server"], q["server"]) or "서버 알 수 없음"
        by_server[name] = by_server.get(name, 0) + 1
    lines = [f"  성공 {len(ok)}건: " + ", ".join(f"{s} {n}건" for s, n in sorted(by_server.items()))]
    if rec.get("races") is None:
        lines.append("  (DB 쿼리 기록을 끄고 실행해 SQL 증거 없음 — --no-sql-log 없이 다시 실행하면 보임)")
    else:
        if not first.condition["concurrent"]:
            # 한 명씩 보낸 조건이라 애초에 동시 경합이 없다 — '경합 못 찾음'은 원인 단서가 아니다
            lines.append("  (요청을 한 명씩 보냈으므로 동시 경합은 없음 — 요청 하나하나가 규칙을 어긴 것)")
        else:
            lines.append("  (SQL 에서 읽기-쓰기 경합을 찾지 못함 — SQL 을 거치지 않는 원인일 수 있음)")
    return lines
