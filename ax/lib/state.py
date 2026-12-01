"""실행 사이에 유지할 작은 상태(이미 처리한 메일·공고 ID).

GitHub Actions에서는 actions/cache 로 ax/.state 폴더를 다음 실행에 넘겨준다.
캐시가 날아가도 노션 쪽 중복 검사(원본ID·공고번호)가 한 번 더 막아 준다 → "두 겹 방어".
"""
import json
import os

from .env import AX_DIR, is_dry_run

STATE_DIR = os.path.join(AX_DIR, ".state")


class SeenSet:
    """처리한 키를 기억하는 집합. 오래된 것부터 잘라 keep 개만 남긴다."""

    def __init__(self, name, keep=3000):
        self.path = os.path.join(STATE_DIR, name + ".json")
        self.keep = keep
        try:
            with open(self.path, encoding="utf-8") as f:
                self.items = json.load(f)
        except (OSError, ValueError):
            self.items = []
        self._set = set(self.items)

    def __contains__(self, key):
        return key in self._set

    def __len__(self):
        return len(self.items)

    def add(self, key):
        if key not in self._set:
            self.items.append(key)
            self._set.add(key)

    def save(self):
        if is_dry_run():  # 드라이런은 몇 번을 돌려도 같은 결과가 나오게 기록하지 않는다
            return
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.items[-self.keep:], f, ensure_ascii=False)
