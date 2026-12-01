"""표준 라이브러리만 쓰는 작은 HTTP 도우미 (JSON·폼 요청 + 일시 오류 재시도)."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request


class HttpError(Exception):
    def __init__(self, status, body, url):
        super().__init__("HTTP %s %s: %s" % (status, url, body[:300]))
        self.status = status
        self.body = body


def request(method, url, *, headers=None, json_body=None, form=None, params=None, timeout=30, retries=2):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    headers = dict(headers or {})
    body = None
    if json_body is not None:
        body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        headers.setdefault("Content-Type", "application/json; charset=utf-8")
    elif form is not None:
        body = urllib.parse.urlencode(form).encode("utf-8")
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
                return json.loads(raw) if raw.strip().startswith(("{", "[")) else raw
        except urllib.error.HTTPError as e:
            last = HttpError(e.code, e.read().decode("utf-8", "replace"), url)
            if e.code < 500 and e.code != 429:  # 4xx는 다시 해도 같으니 바로 포기
                raise last
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
        time.sleep(2 * (attempt + 1))  # 2초, 4초 … 쉬었다 다시
    raise last
