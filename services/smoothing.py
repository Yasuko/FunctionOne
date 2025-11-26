"""センサーデータ平滑化 (スムージング) / フィルタ処理ユーティリティ。

提供内容:
    - `MovingAverageFilter`: 単純移動平均 (固定長) フィルタ
    - `apply_filters`: フィルタ列を直列適用

主用途:
    - 加速度/角速度など瞬間的ノイズの平滑化
    - ピーク検出前の軽微なノイズ除去

使用例:
    >>> from services.smoothing import MovingAverageFilter, apply_filters
    >>> from services.sensor import AccelSample
    >>> f = MovingAverageFilter(window_size=5)
    >>> s = AccelSample(t=0.0, x=1.0, y=2.0, z=3.0)
    >>> smoothed = f.update(s)
    >>> smoothed.x  # 初回はそのまま
    1.0

複数フィルタ適用例 (将来拡張を想定):
    >>> filters = [MovingAverageFilter(3), MovingAverageFilter(5)]
    >>> smoothed = apply_filters(s, filters)

設計メモ:
    - 軽量なため各サンプルごとにインスタンスメソッド呼び出しで問題なし
    - 過去値は `collections.deque` (maxlen) で自動的に古いものが discard
    - 時刻 `t` は変更せず透過

拡張アイデア:
    - 指数移動平均 (EMA)
    - メディアンフィルタ
    - カルマンフィルタ / コンプリメンタリフィルタ
"""
from __future__ import annotations
from collections import deque
from typing import Deque, Iterable
from .sensor import AccelSample


class MovingAverageFilter:
    """固定長移動平均フィルタ (単純平均)。"""
    def __init__(self, window_size: int = 5):
        self.window_size = window_size
        self._x: Deque[float] = deque(maxlen=window_size)
        self._y: Deque[float] = deque(maxlen=window_size)
        self._z: Deque[float] = deque(maxlen=window_size)

    def update(self, sample: AccelSample) -> AccelSample:
        self._x.append(sample.x)
        self._y.append(sample.y)
        self._z.append(sample.z)
        return AccelSample(
            t=sample.t,
            x=sum(self._x) / len(self._x),
            y=sum(self._y) / len(self._y),
            z=sum(self._z) / len(self._z),
        )

    def __len__(self):  # pragma: no cover
        return len(self._x)


def apply_filters(sample: AccelSample, filters: Iterable[MovingAverageFilter]) -> AccelSample:
    result = sample
    for f in filters:
        result = f.update(result)
    return result
