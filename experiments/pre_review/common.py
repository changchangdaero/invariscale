"""추가 실험 공통: 버전 소스를 mini 에 덮어써 이미지를 만들고, invariscale 로 실행하고, 조건별 위반 수를 읽는다."""
import csv, json, os, shutil, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path

# 몇 시간 걸리는 실험 도중 PC 가 절전에 들어가지 않게 한다.
# 이 파이썬 프로세스가 살아 있는 동안만 유효하고, 윈도우 전원 설정은 바꾸지 않는다 (ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
if sys.platform == "win32":
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"


def build(tag: str, overlay: Path | None) -> tuple[bool, str]:
    """mini 에 overlay(있으면)를 덮어써 ivpre/mini:<tag> 이미지를 만든다. (성공 여부, 오류 끝부분)"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        ctx = Path(t) / "ctx"
        shutil.copytree(HERE / "mini", ctx)
        if overlay and (overlay / "src").is_dir():
            shutil.copytree(overlay / "src", ctx / "src", dirs_exist_ok=True)
        r = subprocess.run(["docker", "build", "-t", f"ivpre/mini:{tag}", str(ctx)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        return r.returncode == 0, r.stderr[-3000:]


def init_dir(tag: str, schema: str) -> Path:
    """버전별 DB 초기화 폴더. 기본 표를 만들고, 버전이 요구한 스키마 변경을 이어서 실행한다."""
    d = OUT / "_init" / tag
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "db" / "base.sql", d / "1_base.sql")
    (d / "2_extra.sql").write_text(schema or "SELECT 1;\n", encoding="utf-8", newline="\n")
    return d


def run(tag: str, scenario: str, out: Path, schema: str = "", only: str = "", repeat: int = 30,
        isolation: str = "REPEATABLE-READ") -> dict:
    """invariscale run 한 번. 조건별 위반 수, 회차당 주문 수, 응답 코드, 서버별 요청 수를 돌려준다."""
    cmd = [sys.executable, "-m", "invariscale", "run", f"scenarios/{scenario}.yaml", "--json", "--repeat", str(repeat),
           "--out", str(out), "--app-env", f"APP_IMAGE=ivpre/mini:{tag}",
           "--app-env", f"INIT_DIR={init_dir(tag, schema).as_posix()}", "--app-env", f"ISOLATION={isolation}"]
    if only:
        cmd += ["--only", only]
    r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=1800, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    s = out / "summary.json"
    if not s.exists():
        return {"error": (r.stdout + r.stderr)[-1500:]}
    d = json.loads(s.read_text(encoding="utf-8"))
    res = {"kind": d["verdict"]["kind"], "cond": {}}
    with open(out / "rounds.csv", encoding="utf-8-sig") as f:
        rounds = list(csv.DictReader(f))
    with open(out / "requests.csv", encoding="utf-8-sig") as f:
        reqs = list(csv.DictReader(f))
    for c, v in d["conditions"].items():
        res["cond"][c] = {
            "viol": v["violations"], "n": v["rounds"],
            "orders": dict(Counter(r["성공 주문 수"] for r in rounds if r["condition"] == c)),
            "status": dict(Counter(q["status"] for q in reqs if q["condition"] == c)),
            "servers": dict(Counter(q["server_name"] for q in reqs if q["condition"] == c))}
    return res
