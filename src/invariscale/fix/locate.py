"""② 증거에 나온 표·요청 주소로 앱 소스에서 관련 코드를 찾는다 (Java/Spring 앱 기준).

찾는 순서
    1) 엔티티:     @Table(name = "PRODUCT_AVAILABILITY") 처럼 경합한 표에 매핑된 클래스
    2) 컨트롤러:   요청 주소의 마지막 고정 부분(예: /checkout)을 매핑하는 @RequestMapping / @PostMapping
    3) 서비스:     그 엔티티 클래스를 이름으로 부르고, 값을 바꾸는(set…/save/update) 파일 —
                  경합한 표의 엔티티를 많이 다룰수록, 이름이 Service/Impl 일수록 점수가 높다
    점수 순으로 글자 수 한도(budget) 안에서 파일 전체를 줄 번호와 함께 넣는다.

한계
    이름 찾기(grep) 수준이다. 엔티티를 다른 이름으로 감싸거나, 표 이름을 코드에 직접 쓰지 않는 앱은 놓칠 수 있다.
    그때는 --file 로 직접 넣을 파일을 지정한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from invariscale.fix.evidence import Evidence

SKIP_DIRS = ("/test/", "/target/", "/build/", "/node_modules/", "/.git/")


@dataclass
class SourceFile:
    path: str          # 소스 루트 기준 경로 (patch 경로와 같게)
    reason: str        # 왜 골랐는지 (AI 와 사람에게 보여 줌)
    text: str


def _java_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*.java") if not any(s in p.as_posix() for s in SKIP_DIRS)]


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def find(root: Path, ev: Evidence, budget: int = 90_000, extra: list[str] | None = None) -> list[SourceFile]:
    """관련 파일을 골라 돌려준다 (점수 순, budget 글자 안에서)."""
    files = _java_files(root)
    texts = {p: _read(p) for p in files}
    rel = lambda p: p.relative_to(root).as_posix()        # noqa: E731

    # 1) 표 → 엔티티 클래스
    table_re = re.compile(r'@Table\s*\(\s*name\s*=\s*"(\w+)"', re.I)
    entity_of: dict[str, Path] = {}
    for p, t in texts.items():
        m = table_re.search(t)
        if m:
            entity_of[m.group(1).lower()] = p
    contested = [entity_of[t] for t in ev.contested_tables if t in entity_of]
    written = [entity_of[t] for t in ev.written_tables if t in entity_of and entity_of[t] not in contested]
    contested_names = [p.stem for p in contested]
    written_names = [p.stem for p in written]

    picked: list[SourceFile] = []

    # 2) 요청 주소 → 컨트롤러
    path = ev.scenario.get("request", {}).get("path", "").split("?")[0]
    literals = [s for s in path.split("/") if s and not s.startswith("{")]
    if literals:
        last = literals[-1]
        map_re = re.compile(r'Mapping\s*\([^)]*"[^"]*/' + re.escape(last) + r'"', re.S)
        handlers = [p for p, t in texts.items() if map_re.search(t)]
        for p in handlers[:1]:
            picked.append(SourceFile(rel(p), f"요청 {path} 를 받는 컨트롤러", texts[p]))

    # 3) 엔티티를 바꾸는 서비스 (점수 순)
    scores = []
    for p, t in texts.items():
        if p in contested or p in written or any(rel(p) == s.path for s in picked):
            continue
        score = 0
        for name in contested_names:
            n = len(re.findall(r"\b" + re.escape(name) + r"\b", t))
            score += 5 * n
            if n and re.search(r"\.set\w+\(|\.save\(|\.update\(", t):
                score += 10
            # 그 엔티티 타입의 변수를 선언하고(for 루프 포함) 그 변수의 setter 를 부르는 파일 = 값을 실제로 바꾸는 곳.
            # 예) for(ProductAvailability availability : …) { … availability.setProductQuantity(qty); }
            #     이름만 많이 나오는 큰 파일보다 이런 파일이 결함 위치일 가능성이 훨씬 높다.
            for var in set(re.findall(r"\b" + re.escape(name) + r"\s+(\w+)\s*[:=;)]", t)):
                if re.search(r"\b" + re.escape(var) + r"\.set\w+\(", t):
                    score += 100
        for name in written_names:
            score += len(re.findall(r"\b" + re.escape(name) + r"\b", t))
        if score and re.search(r"(Service|Facade)\w*Impl\.java$|Service\.java$", p.name):
            score += 15
        if score:
            scores.append((score, p))
    for _, p in sorted(scores, key=lambda x: -x[0])[:3]:
        picked.append(SourceFile(rel(p), "경합한 표의 엔티티를 다루고 값을 바꾸는 코드", texts[p]))

    # 경합한 표의 엔티티 자체 (작으니 넣는다)
    for p in contested:
        picked.append(SourceFile(rel(p), "경합한 표에 매핑된 엔티티", texts[p]))

    # 그 엔티티의 저장소(Spring Data Repository) — 조건부 UPDATE·DB 잠금으로 고치려면 여기에 메서드를 더하게 된다
    for name in contested_names:
        repo_re = re.compile(r"interface\s+\w+\s+extends\s+\w*Repository\s*<\s*" + re.escape(name) + r"\b")
        for p, t in texts.items():
            if repo_re.search(t) and not any(rel(p) == s.path for s in picked):
                picked.append(SourceFile(rel(p), f"{name} 저장소 (조건부 UPDATE·잠금 메서드를 둘 곳)", t))

    # 사람이 직접 지정한 파일
    for e in extra or []:
        p = root / e
        if p.exists() and not any(s.path == e for s in picked):
            picked.insert(0, SourceFile(e, "직접 지정", _read(p)))

    # 글자 수 한도
    out, used = [], 0
    for s in picked:
        if used + len(s.text) > budget and out:
            continue
        out.append(s)
        used += len(s.text)
    return out


def numbered(text: str) -> str:
    """AI 가 줄 번호로 위치를 말할 수 있게 줄 번호를 붙인다."""
    return "\n".join(f"{i:4}| {line}" for i, line in enumerate(text.splitlines(), 1))
