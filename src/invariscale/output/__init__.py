"""실행 결과(RunResult)를 사람과 파일에 보여 주는 쪽.

여기 있는 코드는 결과를 '읽기만' 한다. 실행이나 판정을 다시 하지 않는다.

    terminal.py    기본 터미널 화면 (슬라이드 13 모양): 제자리 갱신 결과표 + 판정 요약
    humanize.py    경합 SQL 을 "재고 읽음", "주문 저장 · 재고 변경 · 커밋" 같은 말로
    progress.py    회차마다 한 줄씩 출력 (--verbose 용, engine 의 이벤트를 받는다)
    report_txt.py  자세한 텍스트 리포트 (report.txt, --verbose 화면)
    files.py       결과 폴더에 CSV·JSON·쿼리 기록 원본 저장
    textutil.py    한글 폭 맞추기, 신뢰구간 계산 같은 공용 도구
"""
