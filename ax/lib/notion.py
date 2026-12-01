"""노션 API 최소 클라이언트 + 속성 만들기/읽기 도우미.

노션이 이 회사의 '데이터베이스'다. 직원은 노션 화면만 보고, 자동화는 API로 같은 표를 읽고 쓴다.
준비: 노션에서 통합(Integration)을 만들고 → 자동화가 쓸 페이지에 '연결 추가' → 토큰을 NOTION_TOKEN 비밀값으로.

드라이런이면 쓰기(create/update)는 출력만 하고, 읽기(query)는 ax/samples/ 의 가짜 자료를 돌려준다.
"""
import json
import uuid

from . import http
from .env import is_dry_run, log, sample, secret

API = "https://api.notion.com/v1"
VERSION = "2022-06-28"
RICH_LIMIT = 1900  # rich_text 한 조각은 2000자까지. 이모지를 2자로 세는 경우가 있어 여유를 둔다


def _headers():
    return {"Authorization": "Bearer " + secret("NOTION_TOKEN", required=True), "Notion-Version": VERSION}


def query(db_id, filter=None, sorts=None, limit=500, dry_sample=None):
    """DB 조회. dry_sample: 드라이런 때 대신 돌려줄 ax/samples/ 파일 이름."""
    if is_dry_run():
        return sample(dry_sample) if dry_sample else []
    results, cursor = [], None
    while True:
        body = {"page_size": 100}
        if filter:
            body["filter"] = filter
        if sorts:
            body["sorts"] = sorts
        if cursor:
            body["start_cursor"] = cursor
        data = http.request("POST", "%s/databases/%s/query" % (API, db_id), headers=_headers(), json_body=body)
        results.extend(data["results"])
        if not data.get("has_more") or len(results) >= limit:
            return results
        cursor = data["next_cursor"]


def create_page(db_id, props, children=None):
    if is_dry_run():
        log("  [DRY] 노션에 새 줄:", json.dumps({k: _preview(v) for k, v in props.items()}, ensure_ascii=False))
        return {"id": "dry-" + uuid.uuid4().hex[:6], "url": ""}
    body = {"parent": {"database_id": db_id}, "properties": props}
    if children:
        body["children"] = children
    return http.request("POST", API + "/pages", headers=_headers(), json_body=body)


def update_page(page_id, props):
    if is_dry_run():
        log("  [DRY] 노션 수정 %s:" % page_id, json.dumps({k: _preview(v) for k, v in props.items()}, ensure_ascii=False))
        return {}
    return http.request("PATCH", "%s/pages/%s" % (API, page_id), headers=_headers(), json_body={"properties": props})


# ── 속성 만들기 ─────────────────────────────────────────────
def title(s):
    return {"title": [{"text": {"content": (s or "")[:RICH_LIMIT]}}]}


def text(s):
    return {"rich_text": [{"text": {"content": (s or "")[:RICH_LIMIT]}}] if s else []}


def select(s):
    return {"select": {"name": s} if s else None}


def multi(items):
    return {"multi_select": [{"name": x} for x in items or []]}


def date(iso):
    return {"date": {"start": iso} if iso else None}


def number(n):
    return {"number": n}


def url(u):
    return {"url": u or None}


def checkbox(b):
    return {"checkbox": bool(b)}


# ── 속성 읽기 ──────────────────────────────────────────────
def get(page, name):
    """페이지 속성 값을 파이썬 값으로. 드라이런 샘플은 {"props": {...}} 평범한 사전이라 그대로 돌려준다."""
    if "props" in page:
        return page["props"].get(name)
    p = page.get("properties", {}).get(name)
    if not p:
        return None
    t = p["type"]
    v = p[t]
    if t in ("title", "rich_text"):
        return "".join(x.get("plain_text", "") for x in v)
    if t in ("select", "status"):
        return v["name"] if v else None
    if t == "multi_select":
        return [x["name"] for x in v]
    if t == "date":
        return v["start"] if v else None
    if t == "relation":
        return [x["id"] for x in v]
    return v


def _preview(v):
    """로그용으로 속성 값을 짧게."""
    if not isinstance(v, dict):
        return v
    for key in ("title", "rich_text"):
        if key in v:
            return "".join(x["text"]["content"] for x in v[key])[:80]
    if "select" in v:
        return (v["select"] or {}).get("name")
    if "multi_select" in v:
        return [x["name"] for x in v["multi_select"]]
    if "date" in v:
        return (v["date"] or {}).get("start")
    for key in ("number", "url", "checkbox"):
        if key in v:
            return v[key]
    return v
