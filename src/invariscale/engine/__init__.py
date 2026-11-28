"""실행 엔진: 환경을 띄우고, 요청을 보내고, DB 로 채점하고, 경합을 찾는다.

이 패키지 안의 코드는 화면에 아무것도 출력하지 않는다.
진행 상황은 runner.run_scenario() 에 넘긴 on_event 함수로만 알리고,
최종 결과는 model.RunResult 로 돌려준다.

    stack.py   Docker Compose 로 앱 N대 + nginx + MySQL 띄우기/내리기
    sender.py  같은 요청 N개를 같은 순간에 보내기
    db.py      초기화 SQL, 불변식 채점, DB 쿼리 기록 읽기
    sqllog.py  쿼리 기록에서 경합 쌍 찾기
    runner.py  위 넷을 묶어 조건 × 회차를 돌린다
"""
