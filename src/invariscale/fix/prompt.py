"""③ AI 에게 보낼 요청문 — 증거와 코드를 주고 고칠 위치·원인·patch 를 JSON 으로 받는다.

AI 가 돌려줄 것
    {
      "cause":     "코드의 어느 부분이 왜 규칙을 깨는지 (한국어 2~4문장)",
      "locations": [{"file": "소스 루트 기준 경로", "start_line": 190, "end_line": 210, "why": "…"}],
      "fix":       "어떻게 고치는지, 왜 그것으로 동시·순차 둘 다 막히는지 (한국어)",
      "patch":     "git apply 로 적용할 unified diff (경로 a/…, b/…)",
      "risks":     ["이 수정의 부작용이나 확인할 점", …]
    }

수정 원칙 (요청문에 적는다)
    - 서버가 여러 대여도 막혀야 한다 → JVM 안의 잠금(synchronized)은 쓰지 않는다
    - DB 한 곳에서 막는다: 조건부 UPDATE(… WHERE 수량 >= :n) 또는 행 잠금(SELECT … FOR UPDATE)
    - 판정이 '로직 오류'면 확인 자체가 빠진 것이니 확인을 '쓰는 시점'에 둔다
    - API 모양과 응답은 바꾸지 않는다. 바꾸는 줄은 최소로.
"""
from __future__ import annotations

from invariscale.fix.evidence import Evidence
from invariscale.fix.locate import SourceFile, numbered

SYSTEM = """너는 백엔드 개발자를 돕는 도구(InvariScale)의 일부다.
InvariScale 은 같은 요청을 '한 명씩·서버 1대', '동시·서버 1대', '동시·서버 3대'로 보내 업무 규칙(불변식)이 깨지는지 보고,
어느 조건부터 깨졌는지와 DB 쿼리 기록으로 원인 종류를 판정한다.
너는 그 판정·증거와 앱 소스 코드를 보고, 결함이 있는 코드 위치와 최소 수정안을 낸다.

수정 원칙
1. 서버가 여러 대여도 막혀야 한다. synchronized, ReentrantLock 같은 JVM 안의 잠금은 쓰지 마라.
2. DB 한 곳에서 막는다. 예: 조건부 UPDATE(… SET 수량 = 수량 - :n WHERE … AND 수량 >= :n, 바뀐 행 수 0 이면 실패 처리),
   또는 행 잠금(SELECT … FOR UPDATE / JPA PESSIMISTIC_WRITE)으로 읽고 확인하고 쓰기.
3. 판정이 '동시성과 무관한 로직 오류'이거나 확인 코드가 빠져 있으면, 규칙 확인을 실제로 쓰는 시점(같은 트랜잭션 안)에 둔다.
   실패하면 이 코드베이스가 이미 쓰는 예외 방식(보이는 예외 클래스)을 따른다.
4. API 경로·요청·응답 모양은 바꾸지 않는다. 바꾸는 줄은 최소로. 보이는 코드에 있는 클래스·메서드·import 만 쓰고,
   새로 쓰는 표준 라이브러리(Spring Data JPA, javax.persistence 등)는 import 를 정확히 넣는다.
5. patch 는 git apply 로 바로 적용되는 unified diff 다. 경로는 아래 파일 경로 그대로, 앞에 a/ b/ 를 붙인다.
   각 hunk 의 문맥 줄은 원본과 글자 하나까지 같아야 한다 (줄 번호 표시 'NNNN| ' 는 원본에 없다. 빼고 써라).
6. 출력은 JSON 객체 하나뿐이다: {"cause", "locations", "fix", "patch", "risks"}. 설명 문장을 덧붙이지 않는다.
"""


def user_message(ev: Evidence, files: list[SourceFile]) -> str:
    scn, v = ev.scenario, ev.verdict
    conds = "\n".join(f"- {cid} {c['label']}: 위반 {c['violations']}/{c['rounds']}" for cid, c in ev.conditions.items())
    invs = "\n".join(f"- {i['name']}: {i['sql']}" for i in scn.get("invariants", []))
    obs = ", ".join(f"{k} {val}" for k, val in ev.observed.items()) or "-"
    timeline = "\n".join(f"{t.strip():>8}ms {conn:<10} {server:<8} {sql}" for t, conn, server, sql in ev.timeline) \
        or "(경합 SQL 없음)"
    req = scn.get("request", {})
    code = "\n\n".join(f"### 파일: {f.path}\n(고른 이유: {f.reason})\n```java\n{numbered(f.text)}\n```" for f in files)
    return f"""[규칙]
{scn.get('rule', scn.get('name'))}

[검사한 요청]
{req.get('method')} {req.get('path')}{'  (요청마다 먼저: ' + req['prepare']['method'] + ' ' + req['prepare']['path'] + ')' if req.get('prepare') else ''}

[불변식] (1 이면 지켜짐)
{invs}

[조건별 결과]
{conds}

[판정]
종류: {v.get('kind')}
관찰: {v.get('observed')}
의심 원인: {v.get('cause')}
근거: {v.get('basis')}

[첫 위반 회차 관찰값] ({ev.first_condition} {ev.first_round}회차)
{obs}

[경합한 표] {', '.join(ev.contested_tables) or '-'}
[경합 쌍의 SQL, 시간순] (시각: 먼저 시작한 쪽 기준 ms)
{timeline}

[관련 코드] (줄 번호 'NNNN| ' 는 보기용이다)
{code}

[요청]
결함이 있는 코드 위치와, 수정 원칙에 맞는 최소 수정안을 JSON 으로 내라."""


def feedback_message(problem: str) -> str:
    """patch 가 적용되지 않거나 확인 명령(빌드)이 실패했을 때 덧붙이는 말."""
    return ("앞의 수정안은 다음 이유로 쓸 수 없다. 원인을 고쳐 JSON 전체를 다시 내라.\n" + problem[-4000:])
