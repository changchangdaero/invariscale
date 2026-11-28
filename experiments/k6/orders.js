// 실험 5 — 기존 방법 비교: 현업에서 흔히 쓰는 k6 부하 테스트를 그대로 재현한 것.
//
// 서버 3대(nginx 뒤)에 가상 사용자 10명이 20초 동안 계속 주문을 보낸다.
// 부하 테스트가 보통 확인하는 것: 응답 코드가 정상인지, 실패율·응답 시간이 기준 안인지.
//
// 이 테스트가 보여 주려는 한계
//   - k6 는 HTTP 응답만 본다. "재고보다 많이 팔렸나"는 DB 를 봐야 알 수 있는데, k6 는 DB 를 보지 않는다.
//   - 그래서 결함 버전(V2)과 정상 버전(F1)이 똑같이 '통과'로 나온다.
//   - 실제로 잘못됐는지는 사람이 끝난 뒤 DB 를 열어 봐야 안다 (exp5_baselines.sh 가 그 조회를 대신 보여 준다).
//
// 실행: experiments/exp5_baselines.sh 가 grafana/k6 컨테이너로 돌린다. BASE 는 nginx 주소.

import http from 'k6/http';
import { check } from 'k6';

export const options = {
  vus: 10,            // 동시 사용자 10명 (InvariScale 의 동시 요청 수와 같게)
  duration: '20s',
  thresholds: {
    // 흔히 거는 합격 기준: 거의 모든 응답이 정상, 실패율 1% 미만
    checks: ['rate>0.99'],
    http_req_failed: ['rate<0.01'],
  },
};

// 201(주문 성공)과 409(품절)는 둘 다 '정상 응답'이다. 품절을 오류로 세지 않게 한다.
http.setResponseCallback(http.expectedStatuses(201, 409));

export default function () {
  const r = http.post(`${__ENV.BASE}/orders`, JSON.stringify({ productId: 1 }), {
    headers: { 'Content-Type': 'application/json' },
  });
  check(r, { '응답이 201(주문) 또는 409(품절)': (x) => x.status === 201 || x.status === 409 });
}
