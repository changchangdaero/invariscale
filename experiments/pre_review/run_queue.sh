#!/usr/bin/env bash
# E4 → E1 → E5 → E2 → E3 를 하나씩 돌린다. 끝난 단계는 results/<이름>.done 이 있어 건너뛰므로, 꺼져도 다시 실행하면 이어진다.
# 실패·강제 종료(종료 코드가 0이 아님)나 STOP 파일이 있으면 다음 단계로 넘어가지 않는다.
# 멈추는 법: touch STOP (지금 단계가 끝난 뒤 멈춤)
cd "$(dirname "$0")" || exit 1
export PYTHONIOENCODING=utf-8 BASH_EXE="$(cygpath -w /usr/bin/bash)"
log() { echo "$(date '+%F %T') $*" | tee -a run_all.log; }
for s in e4_run e1 e5 e2 e3; do
  [ -f results/$s.done ] && continue
  [ -f STOP ] && { log "STOP 파일이 있어 $s 앞에서 멈춤"; exit 0; }
  # 도중에 끊긴 E1 결과가 새 결과와 섞이지 않게 옮겨 둔다 (E4·E3 은 스스로 이어서 돈다)
  case $s in e1) [ -d results/$s ] && mv results/$s "results/_${s}_aborted_$(date +%H%M%S)";; esac
  log "$s 시작"
  python -u $s.py >> $s.out 2>&1; rc=$?
  log "$s 종료 코드 $rc"
  [ $rc -eq 0 ] || { log "$s 가 비정상 종료해 중단"; exit 1; }
  touch results/$s.done
done
log "전부 끝"
