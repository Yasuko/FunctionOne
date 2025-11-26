"""パターン判定ロジック (新仕様 A〜J)。

目的:
    - 加速度サンプル列から「新加速状況パターン A〜J」を決定（soft/sharp 廃止）

新パターン定義（優先順の概略）:
    J: 高速通過 -> 超音波センサーA/Bのいずれかがアクティブ
    A: アイドリング -> |x|≤0.2 かつ |y|≤0.2
    B: 急加速 -> x≥1.5 かつ |y|≤0.2 かつ 過去からのΔx≥CONFIG.DELTA_SHARP_G
    C: 急減速 -> x≤-1.5 かつ |y|≤0.2 かつ 過去からのΔx≤-CONFIG.DELTA_SHARP_G
    I: 高速旋回 -> x≥1.5 かつ |y|≥1.5
    H: 中速旋回 -> 1.0≤x<1.5 かつ 0.2≤|y|<1.5
    G: 低速旋回 -> 0.5≤x<1.0 かつ 0.2≤|y|<1.5
    F: 高速走行 -> x≥1.5 かつ |y|≤0.2（Bに該当しない場合）
    E: 中速走行 -> 1.0≤x<1.5 かつ |y|≤0.2
    D: 低速走行 -> 0.5≤x<1.0 かつ |y|≤0.2

備考:
    - 急加速/急減速のみヒストリ比較 (過去サンプルとの差分) を使用
    - 旧パターン X/Y/Z, 強度 soft/sharp は廃止
    - 足りない履歴がある場合は急加速/急減速判定をスキップ
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, List
from .sensor import AccelSample
from .config import CONFIG


@dataclass
class PatternDecision:
    pattern: Optional[str]  # 'A'〜'J' or None
    reason: str


def decide_pattern_new(
    x: float,
    y: float,
    past_x: Optional[float] = None,
    sensor_a: bool = False,
    sensor_b: bool = False,
) -> Optional[str]:
    """新パターン (A〜J) を返す。

    優先順位:
        J(高速通過) > A(アイドリング) > B/C(急加速/急減速) > I/H/G(旋回) > F/E/D(走行)
    """
    # センサー優先: 高速通過
    if sensor_a or sensor_b:
        return "J"

    ABS_Y_IDLE = 0.2
    X_L = 0.5
    X_M = 1.0
    X_H = CONFIG.THRESH_G  # 1.5
    ABS_Y_TURN_MIN = 0.2
    ABS_Y_TURN_MAX = CONFIG.THRESH_G  # < 1.5

    ax = x
    ay = y
    abs_y = abs(ay)

    # アイドリング
    if abs(ax) <= ABS_Y_IDLE and abs_y <= ABS_Y_IDLE:
        return "A"

    # 急加速/急減速（履歴がある場合のみ）
    if past_x is not None and abs_y <= ABS_Y_IDLE:
        dx = ax - past_x
        if ax >= X_H and dx >= CONFIG.DELTA_SHARP_G:
            return "B"  # 急加速
        if ax <= -X_H and dx <= -CONFIG.DELTA_SHARP_G:
            return "C"  # 急減速

    # 旋回（y の絶対値がしきい値以上）
    if ax >= X_H and abs_y >= X_H:
        return "I"  # 高速旋回
    if X_M <= ax < X_H and ABS_Y_TURN_MIN <= abs_y < ABS_Y_TURN_MAX:
        return "H"  # 中速旋回
    if X_L <= ax < X_M and ABS_Y_TURN_MIN <= abs_y < ABS_Y_TURN_MAX:
        return "G"  # 低速旋回

    # 直進（|y| が低い帯域）
    if ax >= X_H and abs_y <= ABS_Y_IDLE:
        return "F"  # 高速走行（非急加速）
    if X_M <= ax < X_H and abs_y <= ABS_Y_IDLE:
        return "E"  # 中速走行
    if X_L <= ax < X_M and abs_y <= ABS_Y_IDLE:
        return "D"  # 低速走行

    return None


# 旧 strong/soft は廃止


def find_past_sample(history: List[AccelSample], current_time: float, delta_sec: float) -> Optional[AccelSample]:
    target_time = current_time - delta_sec
    candidates = [s for s in history if s.t <= target_time]
    if not candidates:
        return None
    return max(candidates, key=lambda s: s.t)


def decide(history: List[AccelSample], sensor_a: bool = False, sensor_b: bool = False) -> PatternDecision:
    if not history:
        return PatternDecision(None, "history empty")
    current = history[-1]
    past = find_past_sample(history, current.t, CONFIG.HISTORY_COMPARE_SEC)
    past_x = past.x if past is not None else None
    pattern = decide_pattern_new(current.x, current.y, past_x=past_x, sensor_a=sensor_a, sensor_b=sensor_b)
    if pattern is None:
        reason = "no pattern"
    else:
        reason = "ok"
    return PatternDecision(pattern, reason)
