"""InvariScale — 서버 여러 대에서만 드러나는 동시성 결함을 배포 전에 재현하고, 원인 종류를 판정하는 도구.

패키지 구성 (전체 흐름 순서)

    cli.py              명령(`invariscale run ...`)을 받아 아래를 차례로 부르고, 종료 코드를 정한다
      ├─ config.py      어떤 앱을 어디에 띄우고 어느 DB에 붙을지 (기본값 + invariscale.toml)
      ├─ scenario.py    시나리오 YAML 읽기·검사 (무엇을 몇 번, 어떤 조건에서 보낼지)
      ├─ engine/        실제 실행
      │    ├─ stack.py    Docker Compose로 앱 N대 + nginx + MySQL 띄우기/내리기
      │    ├─ sender.py   같은 요청 N개를 같은 순간에 보내기
      │    ├─ db.py       초기화 SQL 실행, 불변식 채점, DB 쿼리 기록 읽기
      │    ├─ sqllog.py   쿼리 기록에서 "읽고-쓰기 사이에 끼어든" 경합 쌍 찾기
      │    └─ runner.py   위 넷을 묶어 조건 × 회차를 돌리고 RunResult를 만든다
      ├─ verdict.py     어느 조건에서부터 깨졌는지로 의심 원인을 고른다
      ├─ model.py       실행 결과를 담는 데이터 구조 (RunResult 등)
      └─ output/        결과를 사람과 파일에 보여 주기
           ├─ terminal.py    기본 화면: 제자리 갱신 결과표 + 판정 요약 (슬라이드 13 모양)
           ├─ humanize.py    경합 SQL → "재고 읽음" 같은 말
           ├─ progress.py    --verbose: 회차마다 한 줄씩
           ├─ report_txt.py  자세한 텍스트 리포트 (report.txt)
           ├─ files.py       CSV·JSON·쿼리 기록 파일 저장
           └─ textutil.py    한글 폭 맞추기, 신뢰구간 계산

핵심 원칙: engine 은 화면에 아무것도 찍지 않고 결과 데이터만 만든다.
화면·파일 모양은 output 이 그 데이터를 보고 따로 만든다.
그래서 화면을 바꿀 때 실행 코드를 건드리지 않아도 된다.
"""

__version__ = "0.1.0"
