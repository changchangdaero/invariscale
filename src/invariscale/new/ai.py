"""AI 를 불러 JSON 답을 받는다 (③-2 시나리오 작성, invariscale fix 의 수정 제안).

지금은 OpenAI API(Chat Completions)를 쓴다. 키는 환경 변수(기본 OPENAI_API_KEY)에서 읽고,
파일이나 로그에는 남기지 않는다. 모델은 invariscale.toml 의 [ai] model 로 바꿀 수 있다.

대화는 이어서 보낸다: 첫 답이 점검에서 떨어지면, 그 답과 '무엇이 틀렸는지'를 덧붙여 다시 쓰게 한다.
"""
from __future__ import annotations

import json
import os

from invariscale.errors import EnvError


class JsonChat:
    """AI 와의 대화 하나. write() 를 부를 때마다 앞 대화를 이어서 보내고, 답을 JSON 으로 받는다.

    invariscale new(시나리오 작성)와 invariscale fix(고칠 위치·수정안)가 함께 쓴다.
    """

    def __init__(self, ai_cfg: dict, system: str):
        if ai_cfg.get("provider") != "openai":
            raise EnvError(f"지원하지 않는 AI provider: {ai_cfg.get('provider')} (지금은 openai 만)")
        key_env = ai_cfg.get("api_key_env", "OPENAI_API_KEY")
        if not os.environ.get(key_env):
            raise EnvError(f"AI API 키가 없습니다. 환경 변수 {key_env} 를 설정한 뒤 다시 실행해 주세요 "
                           f"(모은 재료는 결과 폴더에 저장했습니다)")
        from openai import OpenAI          # 키가 있을 때만 불러온다 (new 를 안 쓰면 openai 가 없어도 된다)
        self.client = OpenAI(api_key=os.environ[key_env])
        self.model = ai_cfg["model"]
        self.messages: list[dict] = [{"role": "system", "content": system}]
        self.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0}

    def write(self, user_text: str) -> tuple[dict, str]:
        """user_text 를 보내고 (파싱한 JSON, 원문) 을 돌려준다.

        JSON 모드(response_format=json_object)로 받아 문법 오류를 줄인다.
        그래도 JSON 이 아니면 EnvError 대신 빈 dict 를 돌려주고, 호출한 쪽이 형식 오류로 다시 요청하게 한다.
        """
        import openai

        self.messages.append({"role": "user", "content": user_text})
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=self.messages,
                response_format={"type": "json_object"},
            )
        except openai.AuthenticationError as e:
            raise EnvError(f"AI API 키가 거부됐습니다: {e}") from e
        except openai.NotFoundError as e:
            raise EnvError(f"AI 모델을 찾을 수 없습니다 ({self.model}): {e}") from e
        except openai.APIError as e:
            raise EnvError(f"AI 호출 실패: {e}") from e

        text = resp.choices[0].message.content or ""
        self.messages.append({"role": "assistant", "content": text})
        if resp.usage:
            self.usage["input_tokens"] += resp.usage.prompt_tokens or 0
            self.usage["output_tokens"] += resp.usage.completion_tokens or 0
        self.usage["calls"] += 1
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {}
        return (data if isinstance(data, dict) else {}), text


# 예전 이름 (invariscale new 가 처음 쓰던 이름) — 같은 클래스
ScenarioWriter = JsonChat
