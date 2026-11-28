"""도구가 직접 일으키는 오류 종류와, 각 오류에 대응하는 종료 코드.

왜 오류를 나누나
    CI(GitHub Actions 등)는 종료 코드만 보고 성공/실패를 정한다.
    "결함을 찾았다(1)"와 "도구가 제대로 못 돌았다(2, 3)"가 같은 코드면,
    Docker가 꺼져 있어도 "버그 있음"으로 보이고 개발자는 엉뚱한 곳을 찾게 된다.

종료 코드 표 (cli.py 가 이 값을 그대로 돌려준다)
    0  모든 조건에서 불변식이 지켜짐
    1  불변식 위반 발견            ← 도구가 정상적으로 결함을 찾은 경우
    2  실행 환경 오류 (EnvError)    ← Docker 없음/꺼짐, 컨테이너가 안 뜸, DB 접속 실패
    3  시나리오 오류 (ScenarioError) ← YAML 문법, 필수 항목 누락, SQL 오류, 잘못된 옵션
  130  사용자가 Ctrl+C로 중단 (유닉스 관례: 128 + SIGINT 2)

예상하지 못한 오류(도구 자체의 버그)도 2 로 돌려준다 (cli.py).
파이썬이 예외로 끝나면 기본 종료 코드가 1 이라 '위반 발견'과 헷갈리기 때문이다.
"""

EXIT_PASS = 0
EXIT_VIOLATION = 1
EXIT_ENV = 2
EXIT_SCENARIO = 3
EXIT_INTERRUPTED = 130


class InvariScaleError(Exception):
    """도구가 의도적으로 일으키는 오류의 공통 부모.

    message 는 사용자에게 그대로 한 줄로 보여 줄 문장이다.
    exit_code 는 이 오류로 끝날 때 쓸 종료 코드다.
    """

    exit_code = EXIT_ENV

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class EnvError(InvariScaleError):
    """실행 환경 문제. 시나리오나 앱 코드가 아니라 '돌릴 곳'이 준비되지 않았을 때.

    예: Docker Desktop이 꺼져 있음, docker 명령이 없음, 서버가 제한 시간 안에 안 뜸,
        MySQL 접속 실패.
    """

    exit_code = EXIT_ENV


class ScenarioError(InvariScaleError):
    """시나리오 파일이나 명령 옵션 문제. 고쳐야 할 곳은 시나리오/명령이다.

    예: YAML 문법 오류, invariants 항목 없음, 불변식 SQL에 없는 열 이름, --only C9.
    """

    exit_code = EXIT_SCENARIO
