"""카카오톡 '나에게 보내기'로 직원 각자의 카톡에 알림을 보낸다 (+ 실패하면 다음 실행 때 다시).

- 직원마다 카카오 로그인 1회로 refresh token을 받아 GitHub Secret에 넣어 둔다
  (config staff.<직원>.kakao_secret 에 '비밀값 이름'만 적는다. 값은 절대 config에 넣지 않는다).
- 카카오 텍스트 메시지는 200자 제한 → 줄 단위로 잘라 여러 통으로 보낸다.
- 카카오 서버가 잠깐 응답이 없으면 그 알림을 ax/.state/kakao_retry.json 에 모아 두고,
  다음 실행 맨 처음에 retry_pending()이 다시 보낸다. 24시간 지났거나 5번 실패하면 버린다.
  (대표 요청: "카톡 실패하면 다음 실행 때 다시 보내줘")
"""
import json
import os
from datetime import datetime

from . import http
from .env import CONFIG, KST, is_dry_run, log, now_kst, secret
from .state import STATE_DIR

TOKEN_URL = "https://kauth.kakao.com/oauth/token"
MEMO_URL = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
TEXT_LIMIT = 200

RETRY_FILE = os.path.join(STATE_DIR, "kakao_retry.json")
RETRY_MAX_TRIES = 5
RETRY_MAX_HOURS = 24

_access_cache = {}


def access_token(secret_name):
    """refresh token → access token. (토큰 자동 교체는 원본에 있지만 샘플에서는 뺐다)"""
    if secret_name in _access_cache:
        return _access_cache[secret_name]
    refresh, rest_key = secret(secret_name), secret("KAKAO_REST_API_KEY")
    if not (refresh and rest_key):
        return None
    data = http.request("POST", TOKEN_URL, form={
        "grant_type": "refresh_token", "client_id": rest_key, "refresh_token": refresh})
    _access_cache[secret_name] = data["access_token"]
    return data["access_token"]


def chunks(text):
    """200자 제한에 맞춰 줄 단위로 나눈다."""
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > TEXT_LIMIT:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:TEXT_LIMIT])
            line = line[TEXT_LIMIT:]
        cand = (cur + "\n" + line) if cur else line
        if len(cand) > TEXT_LIMIT:
            out.append(cur)
            cur = line
        else:
            cur = cand
    if cur:
        out.append(cur)
    return out


def send_memo(secret_name, text, link=None, button="자세히 보기"):
    link = link or CONFIG["company"]["homepage"]
    parts = chunks(text)
    if is_dry_run():
        log("  [DRY] 카톡(%s) %d통:\n      %s" % (secret_name, len(parts), "\n      ".join(text.split("\n"))))
        return True
    token = access_token(secret_name)
    if not token:
        log("카톡 건너뜀: %s 또는 KAKAO_REST_API_KEY 미설정" % secret_name)
        return False
    for i, part in enumerate(parts):
        tpl = {"object_type": "text", "text": part, "link": {"web_url": link, "mobile_web_url": link}}
        if i == len(parts) - 1:
            tpl["button_title"] = button
        http.request("POST", MEMO_URL, headers={"Authorization": "Bearer " + token},
                     form={"template_object": json.dumps(tpl, ensure_ascii=False)})
    return True


def notify(text, to=None, link=None, button="자세히 보기"):
    """역할 이름 목록(to)에게 각자 카톡으로. 기본은 config.alert_default_to(보통 '대표')."""
    names = to or CONFIG["alert_default_to"]
    if isinstance(names, str):
        names = [names]
    sent = 0
    for name in dict.fromkeys(names):
        staff = CONFIG["staff"].get(name)
        if not staff:
            continue
        try:
            if send_memo(staff["kakao_secret"], text, link, button):
                sent += 1
        except Exception as e:
            log("카톡 발송 실패(%s): %s — 다음 실행 때 다시 보냄" % (name, e))
            _queue_retry(name, text, link, button)
    return sent


# ── 재발송 대기열 ──────────────────────────────────────────
def _load_retry():
    try:
        with open(RETRY_FILE, encoding="utf-8") as f:
            items = json.load(f)
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _save_retry(items):
    if is_dry_run():
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(RETRY_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False)


def _queue_retry(name, text, link, button):
    items = _load_retry()
    items.append({"name": name, "text": text, "link": link, "button": button,
                  "at": now_kst().isoformat(), "tries": 0})
    _save_retry(items)


def retry_pending(now=None):
    """지난 실행에서 못 보낸 카톡을 다시 보낸다. 성공하면 목록에서 빼고, 실패하면 횟수를 올린다."""
    items = _load_retry()
    if not items:
        return 0
    now = now or now_kst()
    keep, sent = [], 0
    for it in items:
        try:
            at = datetime.fromisoformat(it["at"])
        except (KeyError, TypeError, ValueError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=KST)
        if (now - at).total_seconds() > RETRY_MAX_HOURS * 3600:
            log("카톡 재발송 포기(24시간 지남): %s" % (it.get("text") or "")[:30])
            continue
        staff = CONFIG["staff"].get(it.get("name"))
        if not staff:
            continue
        text = "⏰ 늦게 도착한 알림 (원래 %s)\n%s" % (at.strftime("%m/%d %H:%M"), it.get("text") or "")
        try:
            if send_memo(staff["kakao_secret"], text, it.get("link"), it.get("button") or "자세히 보기"):
                sent += 1
                continue
        except Exception as e:
            log("카톡 재발송 실패(%s): %s" % (it["name"], e))
        it["tries"] = int(it.get("tries", 0)) + 1
        if it["tries"] < RETRY_MAX_TRIES:
            keep.append(it)
    _save_retry(keep)
    return sent
