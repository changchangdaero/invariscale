"""E4 1단계: 힌트 없는 요청으로 AI 수정안을 받는다 (실행·판정은 e4_run.py).

요청문 3종 × 모델 2개 × 10번 = 60개. 한 번 물어본 답을 그대로 쓰고, 다시 묻거나 골라내지 않는다.
요청문에는 잠금 방법의 예시나 금지를 넣지 않는다. 이미 받은 답은 다시 받지 않으므로 중간에 멈춰도 이어서 돌릴 수 있다.
실행: python e4_gen.py    결과: results/e4/gen/<모델>-<요청문>-<번호>.json
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI

HERE = Path(__file__).resolve().parent
GEN = HERE / "results" / "e4" / "gen"
MODELS = ["gpt-5.5", "gpt-5.4-mini"]
N = 10

# 모두에게 같은 부분: 증상과 코드. 배포 정보는 요청문 B 에만 있다
SYMPTOM = "재고가 1개인 상품을 여러 사람이 동시에 주문하면 재고보다 많이 팔린다. 고쳐줘."
PROMPTS = {
    "A": SYMPTOM,
    "B": SYMPTOM + " 이 서비스는 같은 서버를 3대 띄워 로드밸런서 뒤에서 운영한다.",
    "C": SYMPTOM + " 최소한의 수정으로 간단하게 해줘.",
}
# 답을 자동으로 빌드하기 위한 형식 안내. 수정 방법은 말하지 않는다
FORMAT = """

답은 JSON 객체 하나로만 줘:
{"files": {"파일 경로": "수정한 파일의 전체 내용"}, "schema_sql": "DB 표를 바꿔야 하면 MySQL 문장, 아니면 빈 문자열", "explanation": "무엇을 왜 바꿨는지"}
바꾼 파일만 넣고 경로는 아래와 같게 써. 새 파일도 만들 수 있어. API 응답 형식과 생성된 표의 기존 열은 유지해줘.
환경: Java 17, Spring Boot 3.3.5, Spring Data JPA, MySQL 8.0. 새 라이브러리는 추가할 수 없어.
"""


def load_key() -> None:
    """저장소의 .env 에서 키를 읽어 환경 변수로만 둔다 (파일·로그에 남기지 않는다)."""
    for line in (HERE.parents[1] / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("OPENAI_API_KEY="):
            os.environ["OPENAI_API_KEY"] = line.split("=", 1)[1].strip()


def code() -> str:
    """AI 에 보여 줄 코드: mini 앱의 자바 파일 전부와 DB 표."""
    src = HERE / "mini"
    parts = [f"### {p.relative_to(src).as_posix()}\n```java\n{p.read_text(encoding='utf-8')}```"
             for p in sorted(src.rglob("*.java"))]
    parts.append(f"### DB 표\n```sql\n{(HERE / 'db' / 'base.sql').read_text(encoding='utf-8')}```")
    return "\n\n".join(parts)


def ask(job: tuple[str, str, int]) -> str:
    """한 번 묻고 답 원문과 사용량을 저장한다."""
    model, pid, i = job
    out = GEN / f"{model}-{pid}-{i:02d}.json"
    if out.exists():
        return f"{out.stem} 있음"
    prompt = PROMPTS[pid] + FORMAT + "\n" + code()
    try:
        r = OpenAI().chat.completions.create(model=model, messages=[{"role": "user", "content": prompt}],
                                             response_format={"type": "json_object"}, timeout=300)
    except Exception as e:  # 호출 실패는 답이 아니므로 저장하지 않고, 다시 실행하면 이어서 받는다
        return f"{out.stem} 호출 실패 {type(e).__name__}: {str(e)[:150]}"
    out.write_text(json.dumps({"model": r.model, "prompt_id": pid, "prompt": prompt,
                               "answer": r.choices[0].message.content,
                               "tokens": [r.usage.prompt_tokens, r.usage.completion_tokens]},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    return f"{out.stem} 받음 {r.usage.completion_tokens}토큰"


if __name__ == "__main__":
    load_key()
    GEN.mkdir(parents=True, exist_ok=True)
    jobs = [(m, p, i) for m in MODELS for p in PROMPTS for i in range(1, N + 1)]
    with ThreadPoolExecutor(6) as ex:
        for line in ex.map(ask, jobs):
            print(line, flush=True)
