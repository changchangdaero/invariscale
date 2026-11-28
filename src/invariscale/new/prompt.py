"""③-1 AI 에게 보낼 요청문을 만든다 (발표자료 슬라이드 10 의 [규칙][기능][DB 표][주문 흐름][요청]).

AI 가 돌려줄 것 (JSON 한 덩어리)
    {
      "name":        "시나리오 이름 (한국어, 짧게)",
      "slug":        "파일 이름용 영문 소문자_밑줄",
      "labels":      {"표 이름": "화면에 쓸 한국어 말"},
      "setup":       ["매 회차 시작 전에 실행할 SQL", ...],
      "invariants":  [{"name": "규칙 설명", "sql": "SELECT <참이면 1, 거짓이면 0>"}],
      "observe":     [{"name": "보여 줄 값", "sql": "SELECT ..."}],
      "assumptions": ["AI 가 짐작한 것 (개발자가 확인)", ...]
    }

AI 에게 주지 않는 것
    - 앱 소스 코드: 기업에서는 코드를 외부로 보내기 어렵다. 대신 예시 요청 1번의 SQL 을 준다.
    - 정답 시나리오: 예시는 다른 업무(쿠폰)로 보여 줘서, 재고·결제 정답을 베끼지 못하게 한다.
    - 실험 조건(동시 요청 수, 반복 횟수, 서버 수): 도구가 정해 둔 값을 쓴다.
"""
from __future__ import annotations

import json

from invariscale.new.collect import Materials

SYSTEM = """너는 백엔드 동시성 테스트 시나리오를 쓰는 도구의 일부다.
개발자가 지켜야 할 업무 규칙 한 줄과, 검사할 API, 테스트 DB 의 표 구조, 그 API 를 한 번 호출했을 때 실행된 SQL 을 준다.
너는 이 API 에 같은 요청 10개가 '동시에' 들어와도 규칙이 지켜지는지 확인할 시나리오를 JSON 으로 쓴다.
요청은 도구가 보낸다. 너는 DB 상태만 다룬다.

반드시 지킬 것
1. setup: 매 회차 시작 전에 실행할 SQL 목록. 동시에 요청이 오면 규칙이 깨지기 쉬운 '경계 상태'를 만든다
   (예: 남은 수량이 딱 1, 아직 처리되지 않은 대상 1건). 요청 본문에 나오는 ID 를 그대로 쓴다.
   이전 회차가 남긴 데이터를 먼저 지우고(DELETE) 다시 만들어서, 몇 번을 실행해도 같은 상태가 되게 한다.
2. invariants: 요청이 모두 끝난 뒤 DB 에 물어볼 규칙. 각 sql 은 SELECT 한 문장이고,
   규칙이 지켜지면 1, 깨지면 0 을 한 값으로 돌려준다 (예: SELECT COUNT(*) <= 1 FROM ...).
   한 명씩 차례로 요청하면 반드시 1 이 나오고, 같은 요청이 두 번 처리된 것처럼 기록되면 0 이 나와야 한다.
   개발자가 적은 규칙을 가장 직접 표현하는 것을 첫 번째에 둔다. 2~3개면 충분하다.
3. observe: 결과를 이해하는 데 도움이 되는 값 1~3개 (예: 남은 수량, 성공 건수). 각 sql 은 값 하나를 돌려준다.
4. labels: SQL 에 나오는 표 이름마다, 화면에 쓸 짧은 한국어 이름.
5. assumptions: 네가 짐작해서 정한 것 (예: "주문 1건은 재고 1개를 줄인다", "처음 재고는 1개"). 한국어 문장.
6. 표·열 이름은 주어진 표 구조에 있는 것만 쓴다. SQL 은 MySQL 8 문법이다.
7. 출력은 JSON 객체 하나뿐이다. 설명 문장을 덧붙이지 않는다.

출력 모양 예시 (다른 업무의 예시다. 이번 규칙에 맞게 새로 써라):
{
  "name": "쿠폰 초과 발급",
  "slug": "coupon_overissue",
  "labels": {"coupons": "쿠폰", "coupon_issues": "발급 기록"},
  "setup": [
    "DELETE FROM coupon_issues WHERE coupon_id = 7",
    "UPDATE coupons SET remaining = 1 WHERE id = 7"
  ],
  "invariants": [
    {"name": "발급 수 ≤ 처음 수량 1", "sql": "SELECT COUNT(*) <= 1 FROM coupon_issues WHERE coupon_id = 7"},
    {"name": "남은 수량 음수 아님", "sql": "SELECT remaining >= 0 FROM coupons WHERE id = 7"}
  ],
  "observe": [
    {"name": "발급 수", "sql": "SELECT COUNT(*) FROM coupon_issues WHERE coupon_id = 7"}
  ],
  "assumptions": ["쿠폰 발급 1건은 남은 수량을 1 줄인다", "처음 남은 수량은 1개로 둔다"]
}
"""


def user_message(m: Materials) -> str:
    """재료를 슬라이드 10 의 [규칙][기능][DB 표][예시 데이터][실행된 SQL][요청] 순서로 적는다."""
    tables = []
    for t, cols in m.schema.items():
        desc = ", ".join(f"{c['column']} {c['type']}" + (f" {c['key']}" if c["key"] else "")
                         + (" AUTO_INCREMENT" if "auto_increment" in c["extra"] else "") for c in cols)
        tables.append(f"- {t}({desc})")
    samples = json.dumps(m.samples, ensure_ascii=False, default=str)
    sql = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(m.flow_sql)) or "(실행된 SQL 없음)"
    return f"""[규칙]
{m.rule}

[기능]
{m.method} {m.path}  본문 {json.dumps(m.body, ensure_ascii=False)}

[DB 표] (PRI = 기본키, UNI = 유일 제약)
{chr(10).join(tables)}

[예시 데이터] (요청 보내기 전, 표마다 최대 5행)
{samples}

[이 API 를 한 번 호출했을 때 실행된 SQL] (응답: {m.response.get('status')} {m.response.get('body')})
{sql}

[요청]
위 정보로, 같은 요청 10개가 동시에 와도 [규칙]이 지켜지는지 검사할 시나리오를 출력 모양대로 JSON 으로 써라."""


def feedback_message(problems: list[str]) -> str:
    """앞 답이 형식 검사나 자동 점검에서 떨어졌을 때 덧붙이는 말. 무엇이 틀렸는지 그대로 알려 준다."""
    return ("앞의 시나리오는 다음 이유로 쓸 수 없다. 고쳐서 JSON 전체를 다시 써라.\n- " + "\n- ".join(problems))
