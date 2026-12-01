"""실행 결과를 담는 데이터 구조.

engine/runner.py 가 이 구조를 채워 돌려주고,
verdict.py(판정)와 output/(화면·파일)는 이 구조만 읽는다.
그래서 화면이나 파일 모양을 바꿔도 실행 코드는 그대로 둘 수 있다.

구조 한눈에 보기

    RunResult                       실행 한 번 전체
    ├─ scenario   dict              읽어 들인 시나리오 (옵션으로 덮어쓴 값 포함)
    ├─ meta       dict              실행 정보 (시작 시각, 걸린 시간, 앱 환경 변수, 결과 폴더 …)
    ├─ conditions [ConditionResult] 조건(C1/C2/C3)마다 하나
    │     ├─ condition  dict        시나리오의 조건 정의 {id, label, servers, concurrent}
    │     ├─ round_records [dict]   회차마다 하나 (아래 '회차 기록' 참고)
    │     └─ violations, first_violation, by_invariant, …  회차 기록을 집계한 값
    └─ verdict    Verdict           어느 조건부터 깨졌는지로 고른 의심 원인

회차 기록(round_records 의 한 항목)은 지금은 dict 로 둔다 (예전 코드와 같은 모양).
    {
      "round": 3,                      # 몇 번째 회차인지 (1부터)
      "violated": ["초과 판매 없음"],    # 이 회차에 깨진 불변식 이름들 (없으면 빈 목록)
      "observed": {"남은 재고": 0, …},  # observe 항목 값 (리포트용)
      "requests": [ {...}, … ],        # sender.send_round 가 돌려준 요청별 기록
      "sql_rows": [...] 또는 None,      # 위반 회차의 DB 쿼리 기록 원본 (기록을 껐거나 통과 회차면 None)
      "races": [...] 또는 None,         # sqllog.races 결과 (경합 쌍 목록)
    }
"""
from __future__ import annotations

from dataclasses import dataclass, field

# 판정 종류 코드. 화면 문구는 바뀔 수 있지만 이 코드는 바뀌지 않는다.
# 2단계 터미널 화면과 --json 출력, CI 연동이 문장 대신 이 코드로 분기한다.
KIND_PASS = "pass"                    # 모든 조건 통과 (미재현)
KIND_LOGIC = "logic"                  # C1(순차)부터 깨짐 → 동시성과 무관한 로직 오류
KIND_NO_GUARD = "no_guard"            # C2부터 깨짐, 잠금 기록 없음 → 막는 장치 없음
KIND_EARLY_RELEASE = "early_release"  # C2부터 깨짐, 잠금은 차례로 지남 → 잠금이 커밋 전에 풀림
KIND_C2_UNKNOWN = "c2_unknown"        # C2부터 깨졌지만 위 둘 중 무엇인지 단서 부족
KIND_LOCAL_LOCK = "local_lock"        # 서버 여러 대(C3)에서만 깨짐 → 잠금이 서버 안에서만 통함
KIND_INVALID = "invalid"              # 위반은 없지만 검사가 제대로 되지 않음 → 검사 무효 (종료 코드 3)
                                      #   ① 어떤 조건에서 요청이 한 번도 성공하지 않음
                                      #   ② 정상 거절이 아닌 '예상 밖 실패'(5xx·인증 오류·연결 실패 등)가 있음
                                      # (예: setup 이 이전 회차의 흔적을 다 지우지 못해 모든 요청이 거절됨)


@dataclass
class Verdict:
    """판정 결과. '확정된 원인'이 아니라 근거와 함께 내놓는 '의심 원인'이다.

    kind            위의 KIND_* 중 하나
    first_condition 처음 위반이 나온 조건 정의(dict). 통과면 None
    observed        관찰한 사실 한 줄   예) "서버 3대(C3)에서만 관찰"
    cause           의심 원인 한 줄     예) "서버(프로세스) 안에서만 막는 잠금 …"
    next_step       고치는 방향 한 줄
    basis           왜 그렇게 판단했는지 한 줄
    warnings        판정은 그대로지만 함께 알려야 할 점 (예: 위반은 관측됐지만 일부 요청이 예상 밖 이유로 실패)
    """

    kind: str
    first_condition: dict | None
    observed: str
    cause: str
    next_step: str
    basis: str
    warnings: list[str] = field(default_factory=list)

    @property
    def violated(self) -> bool:
        """위반이 하나라도 관찰됐는지. 종료 코드(1 또는 0)를 정할 때 쓴다. 검사 무효는 위반이 아니다 (종료 코드 3)."""
        return self.kind not in (KIND_PASS, KIND_INVALID)


@dataclass
class ConditionResult:
    """조건 하나(C1, C2, C3 중 하나)를 repeat 회 돌린 결과.

    condition        시나리오의 조건 정의 {id, label, servers, concurrent}
    round_records    회차 기록 목록 (모듈 설명의 '회차 기록' 모양)
    violations       위반이 하나라도 난 회차 수
    first_violation  처음 위반이 난 회차 번호 (없으면 None)
    by_invariant     불변식 이름 → 위반한 회차 수
    server_names     컨테이너 호스트명(앞 12자리) → "app-1" 같은 읽기 쉬운 이름
    ip_names         컨테이너 IP → "app-1" (DB 쿼리 기록의 접속 주소를 서버 이름으로 바꿀 때)
    distribution     서버 이름 → 처리한 요청 수 (nginx 가 고르게 나눴는지 확인용)
    """

    condition: dict
    round_records: list[dict]
    violations: int
    first_violation: int | None
    by_invariant: dict[str, int]
    server_names: dict[str, str]
    ip_names: dict[str, str]
    distribution: dict[str, int]

    @property
    def id(self) -> str:
        """조건 ID ("C1" 등). 자주 쓰므로 줄여 부를 수 있게 둔다."""
        return self.condition["id"]

    @property
    def rounds(self) -> int:
        """실제로 돈 회차 수."""
        return len(self.round_records)

    def first_violation_record(self) -> dict | None:
        """처음 위반이 난 회차의 기록. 리포트의 '증거' 부분이 이 회차를 보여 준다."""
        if self.first_violation is None:
            return None
        return self.round_records[self.first_violation - 1]


@dataclass
class RunResult:
    """실행 한 번(invariscale run 한 번)의 전체 결과.

    scenario    시나리오 dict (옵션으로 덮어쓴 repeat·concurrency 반영)
    meta        실행 정보. 키: started, elapsed, app_env, sql_log, scenario_file, out_dir
    conditions  실제로 돌린 조건들의 결과 (시나리오에 적힌 순서)
    verdict     판정
    """

    scenario: dict
    meta: dict
    conditions: list[ConditionResult]
    verdict: Verdict
    # 조건 ID로 바로 찾을 수 있게 만든 색인. 생성 뒤 자동으로 채운다.
    by_id: dict[str, ConditionResult] = field(init=False, repr=False)

    def __post_init__(self):
        self.by_id = {c.id: c for c in self.conditions}
