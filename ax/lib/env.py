"""설정·비밀값·시간·로그 도우미.

- 비밀이 아닌 설정: ax/config.json (없으면 ax/config.example.json 으로 동작)
- 비밀값(API 키·토큰·비밀번호): 환경변수에서만 읽는다. 로컬에서는 ax/.env(KEY=VALUE)도 읽는다(.gitignore 처리).
- 드라이런: AX_DRY_RUN=1 이거나 run.py --dry-run 이면 메일·카톡·노션에 아무것도 쓰지 않고 "할 일"만 출력한다.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

AX_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KST = timezone(timedelta(hours=9))


def _load_dotenv():
    path = os.path.join(AX_DIR, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _load_config():
    for name in ("config.json", "config.example.json"):
        path = os.path.join(AX_DIR, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    raise RuntimeError("ax/config.json 이 없습니다. config.example.json 을 복사해 만드세요.")


_load_dotenv()
CONFIG = _load_config()


def is_dry_run():
    """실행 중에 run.py가 --dry-run 을 켤 수 있어서 상수 대신 함수로 확인한다."""
    return os.environ.get("AX_DRY_RUN", "").lower() in ("1", "true", "yes")


def secret(name, required=False):
    v = os.environ.get(name, "").strip()
    if required and not v:
        raise RuntimeError("환경변수 %s 가 없습니다. README의 '비밀값' 표를 보세요." % name)
    return v


def now_kst():
    return datetime.now(KST)


def today_kst():
    return now_kst().date()


LOG_LINES = []  # 이번 실행의 로그(작업별 결과 기록용)


def log(*args):
    print("[%s]" % now_kst().strftime("%m-%d %H:%M:%S"), *args, file=sys.stdout, flush=True)
    if len(LOG_LINES) < 5000:
        LOG_LINES.append(" ".join(str(a) for a in args))


def sample(name):
    """드라이런용 가짜 자료(ax/samples/). 모든 이름·회사는 지어낸 것이다."""
    path = os.path.join(AX_DIR, "samples", name)
    with open(path, encoding="utf-8") as f:
        return json.load(f) if name.endswith(".json") else f.read()
