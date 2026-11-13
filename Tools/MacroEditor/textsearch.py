# -*- coding: utf-8 -*-
"""목록을 글자로 거르는 규칙. 화면 도구와 무관하다 (검색 팔레트 `palette.py` 가 쓴다)."""


def filter_items(items, query):
    """`query` 의 낱말이 전부 들어 있는 항목만 남긴다.

    items 는 [(제목, 보조 설명, 값)]. 띄어 쓴 낱말은 순서와 무관하게 모두
    들어 있어야 한다. 제목이 질의로 시작하는 항목을 앞에 둔다.
    """
    words = [w for w in (query or u"").lower().split() if w]
    if not words:
        return list(items)
    hits = []
    for index, item in enumerate(items):
        title = (item[0] or u"").lower()
        text = title + u" " + (item[1] or u"").lower()
        if all(word in text for word in words):
            rank = 0 if title.startswith(words[0]) else \
                (1 if words[0] in title else 2)
            hits.append((rank, index, item))
    hits.sort(key=lambda entry: (entry[0], entry[1]))
    return [item for _rank, _index, item in hits]
