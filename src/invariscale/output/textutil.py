"""리포트를 만들 때 여러 곳에서 쓰는 작은 도구들."""
from __future__ import annotations

import math
import unicodedata


def pad(text, width: int) -> str:
    """text 를 width 칸에 맞춰 왼쪽 정렬한다. 한글처럼 두 칸을 차지하는 글자를 고려한다.

    파이썬의 f"{text:<10}" 은 글자 수로 맞추기 때문에, 한글이 섞이면 터미널에서 열이 밀린다.
    east_asian_width 가 W(넓음)·F(전각)인 글자를 2칸으로 세서 맞춘다.
        pad("조건", 6) → "조건  "   (한글 2글자 = 4칸 + 공백 2칸)
    """
    text = str(text)
    used = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(0, width - used)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """n 번 중 k 번 위반했을 때, 진짜 위반 확률의 95% 신뢰구간 (Wilson 방법).

    왜 이 계산이 필요한가
        0/30 이라고 위반 확률이 0% 인 것은 아니다. 30번 안에 우연히 안 나왔을 수 있다.
        Wilson 구간으로 0/30 의 상한을 계산하면 약 11% 다.
        그래서 리포트는 "결함 없음"이 아니라 "위반 확률 상한 약 11%"라고 말한다.
    반환
        (하한, 상한) — 0~1 사이 값
    """
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)
