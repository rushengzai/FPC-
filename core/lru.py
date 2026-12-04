"""限容量缓存，读取命中与写入都会更新使用顺序。"""
from collections import OrderedDict


class LRUCache:
    def __init__(self, capacity):
        self._capacity = capacity
        self._entries = OrderedDict()

    def __getitem__(self, key):
        value = self._entries[key]
        self._entries.move_to_end(key)
        return value

    def put(self, key, value):
        self._entries[key] = value
        self._entries.move_to_end(key)
        if len(self._entries) > self._capacity:
            self._entries.popitem(last=False)

    __setitem__ = put

    def get(self, key, default=None):
        return self[key] if key in self else default

    def pop(self, key, default=None):
        return self._entries.pop(key, default)

    def clear(self):
        self._entries.clear()

    def __contains__(self, key):
        return key in self._entries

    def __iter__(self):
        return iter(self._entries)

    def __len__(self):
        return len(self._entries)

    def __delitem__(self, key):
        del self._entries[key]
