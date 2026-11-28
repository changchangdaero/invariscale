"""실행 결과(RunResult)를 사람과 파일에 보여 주는 쪽.

여기 있는 코드는 결과를 '읽기만' 한다. 실행이나 판정을 다시 하지 않는다.

    progress.py    실행 중 진행 상황을 한 줄씩 출력 (engine 의 이벤트를 받는다)
    report_txt.py  자세한 텍스트 리포트 (화면 출력 + report.txt)
    files.py       결과 폴더에 CSV·JSON·쿼리 기록 원본 저장
    textutil.py    한글 폭 맞추기, 신뢰구간 계산 같은 공용 도구
"""
