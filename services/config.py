"""アプリ全体で共有する設定値定義モジュール。

環境変数で上書き可能なものはモジュール import 時に確定させ `CONFIG` シングルトンで参照します。

主な環境変数一覧 (括弧内はデフォルト):
    MPU_THRESH_G (1.5)                 : パターン判定しきい値 (G)
    MPU_DELTA_SHARP_G (0.5)            : sharp 強度判定差分 (G)
    MPU_SAMPLE_INTERVAL (0.1)          : センサポーリング間隔 (秒)
    MPU_HISTORY_COMPARE_SEC (0.3)      : 強度判定過去参照時間 (秒)
    MPU_FADE_IN_MS (50)               : フェードイン時間 (ms)
    MPU_FADE_OUT_MS (50)              : フェードアウト時間 (ms)
    MPU_MIN_SWITCH_INTERVAL (0.2)      : サウンド切替最小間隔 (秒)
    MPU_MIN_PLAY_SECONDS (2.0)         : 最低再生時間 (秒)
    MPU_PLAYER_LOG (INFO)              : ログレベル
    MPU_SOUND_DIR (./sounds)           : サウンドディレクトリ
    MPU_AUDIO_DEVICE (空文字)          : pygame / ALSA 出力デバイス指定
    MPU_OUTPUT_VOLUME (1.0)            : 出力音量 (0.0〜1.0)
    ULTRASONIC_THRESHOLD_CM (30.0)     : 超音波センサ距離しきい値 (cm)

使用例:
    >>> from services.config import CONFIG
    >>> CONFIG.THRESH_G
    1.5

注意:
    - 値は import 時に固定されるため、動的変更したい場合は再ロード関数 (`load_config`) を直接呼ぶ / 再 import が必要
    - 型変換失敗時はデフォルトにフォールバック
"""
from __future__ import annotations
import os
from dataclasses import dataclass


def _get_float(env: str, default: float) -> float:
    try:
        return float(os.getenv(env, default))
    except ValueError:
        return default


def _get_int(env: str, default: int) -> int:
    try:
        return int(os.getenv(env, default))
    except ValueError:
        return default


def _get_str(env: str, default: str) -> str:
    return os.getenv(env, default)

def _get_float_clamped(env: str, default: float, min_v: float = 0.0, max_v: float = 1.0) -> float:
    try:
        v = float(os.getenv(env, default))
        if v < min_v:
            return min_v
        if v > max_v:
            return max_v
        return v
    except ValueError:
        return default


@dataclass(frozen=True)
class AppConfig:
    # 閾値関連
    THRESH_G: float = _get_float("MPU_THRESH_G", 1.5)
    DELTA_SHARP_G: float = _get_float("MPU_DELTA_SHARP_G", 0.5)
    SAMPLE_INTERVAL: float = _get_float("MPU_SAMPLE_INTERVAL", 0.5)
    HISTORY_COMPARE_SEC: float = _get_float("MPU_HISTORY_COMPARE_SEC", 0.3)
    # フェード
    FADE_IN_MS: int = _get_int("MPU_FADE_IN_MS", 50)
    FADE_OUT_MS: int = _get_int("MPU_FADE_OUT_MS", 50)
    MIN_SWITCH_INTERVAL: float = _get_float("MPU_MIN_SWITCH_INTERVAL", 1.0)
    # 最低再生時間 (秒)
    MIN_PLAY_SECONDS: float = _get_float("MPU_MIN_PLAY_SECONDS", 2.0)
    # ログ
    LOG_LEVEL: str = _get_str("MPU_PLAYER_LOG", "INFO").upper()
    # サウンドディレクトリ
    SOUND_DIR: str = _get_str("MPU_SOUND_DIR", os.path.join(os.path.dirname(__file__), "..", "sounds"))
    # I2S / ALSA 出力デバイス (例: "hw:0,0" / "plughw:1,0" / 空文字でシステムデフォルト)
    AUDIO_DEVICE: str = _get_str("MPU_AUDIO_DEVICE", "")
    # オーディオ出力戦略: 'headphones' | 'hdmi' | 'i2s' | 'system'
    # 既定は 'headphones' とし、Raspberry Pi の card0(ヘッドフォン) を優先利用します。
    AUDIO_STRATEGY: str = _get_str("MPU_AUDIO_STRATEGY", "headphones").lower()
    # 出力音量 (0.0〜1.0)
    OUTPUT_VOLUME: float = _get_float_clamped("MPU_OUTPUT_VOLUME", 1.0)
    # 超音波 (HC-SR04) 距離判定しきい値 (cm)
    ULTRASONIC_THRESHOLD_CM: float = _get_float("ULTRASONIC_THRESHOLD_CM", 30.0)


def load_config() -> AppConfig:
    return AppConfig()

CONFIG = load_config()
