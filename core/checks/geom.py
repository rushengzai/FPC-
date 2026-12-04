"""检查与拼版共用的二维几何运算。"""
from __future__ import annotations

import math
from collections import defaultdict


class UnionFind:
    def __init__(self, size: int):
        self.parent = list(range(size))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        self.parent[self.find(a)] = self.find(b)


class PointGrid:
    """同一索引支持点对枚举，也支持从另一组坐标查询邻域。"""

    def __init__(self, points, cell, key=None):
        if cell <= 0:
            raise ValueError("网格边长必须大于零")
        self.cell = cell
        self.buckets = defaultdict(list)
        for index, item in enumerate(points):
            x, y = key(item) if key else item[:2]
            self.buckets[self.bucket(x, y)].append(index)

    def bucket(self, x, y):
        return math.floor(x / self.cell), math.floor(y / self.cell)

    def nearby(self, x, y):
        gx, gy = self.bucket(x, y)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                yield from self.buckets.get((gx + dx, gy + dy), ())


def iter_grid_pairs(points, cell: float, key=None):
    grid = PointGrid(points, cell, key)
    for i, item in enumerate(points):
        x, y = key(item) if key else item[:2]
        for j in grid.nearby(x, y):
            if j > i:
                yield i, j


def pca_project(points) -> tuple[list[float], list[float], float]:
    if not points:
        return [], [], 0.0
    cx = sum(x for x, y in points) / len(points)
    cy = sum(y for x, y in points) / len(points)
    centered = [(x - cx, y - cy) for x, y in points]
    sxx = sum(x * x for x, y in centered)
    syy = sum(y * y for x, y in centered)
    sxy = sum(x * y for x, y in centered)
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    c, s = math.cos(theta), math.sin(theta)
    along = [x * c + y * s for x, y in centered]
    cross = [y * c - x * s for x, y in centered]
    if max(along) - min(along) < max(cross) - min(cross):
        return cross, [-v for v in along], theta + math.pi / 2
    return along, cross, theta
