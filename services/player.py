"""サウンド再生（シンプル: find_channel 方式）モジュール。

目的:
    - 安定して確実に音が出ることを最優先し、固定2チャネルのクロスフェード制御を廃止
    - 毎回空きチャネルを見つけて再生し、切替時は一括フェードアウトで衝突回避

機能:
    - `play(sound, key)`: 最小切替間隔 `CONFIG.MIN_SWITCH_INTERVAL` によるスパム抑止
    - 同一 key 連打は再生し直さず抑止
    - 切替時は pygame.mixer.fadeout で既存再生をフェードアウト→ 新規を fade-in で再生
    - `stop()`: すべてフェードアウト

設定パラメータ (`CONFIG`):
    - `FADE_IN_MS`, `FADE_OUT_MS`, `MIN_SWITCH_INTERVAL`, `OUTPUT_VOLUME`

注意:
    - クロスフェードの厳密制御は行いません（動作安定と簡潔性を優先）
"""
from __future__ import annotations
import time
import logging
from typing import Optional, Any

try:
    import pygame  # type: ignore
except ImportError:  # pragma: no cover
    pygame = None  # type: ignore

from .config import CONFIG


class CrossFadePlayer:
    def __init__(self):
        if pygame is None:
            raise RuntimeError("pygame 未初期化で CrossFadePlayer を生成しようとしました")
        self._current_sound: Optional[Any] = None
        self._current_key: Optional[str] = None
        self._last_switch_time: float = 0.0
        # 出力音量設定 (0.0〜1.0)。チャンネルとミキサーの両方に適用。
        try:
            vol = float(CONFIG.OUTPUT_VOLUME)
            pygame.mixer.music.set_volume(vol)  # BGM チャネルは未使用だが念のため
            logging.info("CrossFadePlayer: volume=%.2f を適用", vol)
        except Exception as e:  # noqa: BLE001
            logging.warning("CrossFadePlayer: 音量設定に失敗: %s", e)

    def is_playing(self) -> bool:
        """現在、何らかのサウンドが再生中かを返す。

        pygame.mixer.get_busy() はいずれかのチャネルで再生中なら True。
        """
        try:
            return bool(pygame.mixer.get_busy())
        except Exception:
            return False

    def last_play_time(self) -> float:
        """最後に play() を開始した時刻 (epoch 秒) を返す。未再生なら 0.0。"""
        return self._last_switch_time

    def play(self, sound: Optional[Any], key: str) -> bool:
        if sound is None:
            logging.debug("CrossFadePlayer: サウンド None のため再生せず key=%s", key)
            return False
        now = time.time()
        if (now - self._last_switch_time) < CONFIG.MIN_SWITCH_INTERVAL and key != self._current_key:
            logging.debug("CrossFadePlayer: 最小切替間隔未満で別サウンド要求を抑制")
            return False
        if key == self._current_key:
            # 同一キー連打は再生し直さない
            return False

        # 既存再生を一括フェードアウトして衝突回避
        try:
            pygame.mixer.fadeout(CONFIG.FADE_OUT_MS)
        except Exception:
            pass

        next_ch = pygame.mixer.find_channel()
        if next_ch is None:
            logging.warning("CrossFadePlayer: 空きチャネルがありません")
            return False
        try:
            # サウンド個別ボリュームも適用（デフォルト1.0だが明示）
            try:
                sound.set_volume(float(CONFIG.OUTPUT_VOLUME))  # type: ignore[attr-defined]
            except Exception:
                pass
            next_ch.play(sound, fade_ms=CONFIG.FADE_IN_MS)
            try:
                next_ch.set_volume(float(CONFIG.OUTPUT_VOLUME))
            except Exception:
                pass
        except Exception as e:  # noqa: BLE001
            logging.warning("CrossFadePlayer: 再生失敗 %s", e)
            return False
        self._current_sound = sound
        self._current_key = key
        self._last_switch_time = now
        logging.info("CrossFadePlayer: play -> %s fade_in=%dms fade_out=%dms", key, CONFIG.FADE_IN_MS, CONFIG.FADE_OUT_MS)
        return True

    def play_loop(self, sound: Optional[Any], key: str, loops: int = -1) -> bool:
        """指定サウンドをループ再生する。

        - 最小切替間隔や同一キー抑制のルールは play() と同様
        - loops の既定は -1（無限ループ）
        """
        if sound is None:
            logging.debug("CrossFadePlayer: サウンド None のためループ再生せず key=%s", key)
            return False
        now = time.time()
        if (now - self._last_switch_time) < CONFIG.MIN_SWITCH_INTERVAL and key != self._current_key:
            logging.debug("CrossFadePlayer: 最小切替間隔未満で別サウンド要求を抑制(loop)")
            return False
        if key == self._current_key:
            # 同一キーは再生し直さない（既にループ中想定）
            return False

        try:
            pygame.mixer.fadeout(CONFIG.FADE_OUT_MS)
        except Exception:
            pass

        next_ch = pygame.mixer.find_channel()
        if next_ch is None:
            logging.warning("CrossFadePlayer: 空きチャネルがありません(loop)")
            return False
        try:
            try:
                sound.set_volume(float(CONFIG.OUTPUT_VOLUME))  # type: ignore[attr-defined]
            except Exception:
                pass
            next_ch.play(sound, loops=loops, fade_ms=CONFIG.FADE_IN_MS)
            try:
                next_ch.set_volume(float(CONFIG.OUTPUT_VOLUME))
            except Exception:
                pass
        except Exception as e:  # noqa: BLE001
            logging.warning("CrossFadePlayer: ループ再生失敗 %s", e)
            return False
        self._current_sound = sound
        self._current_key = key
        self._last_switch_time = now
        logging.info("CrossFadePlayer: play_loop -> %s loops=%d fade_in=%dms", key, loops, CONFIG.FADE_IN_MS)
        return True

    def stop(self):
        try:
            pygame.mixer.fadeout(CONFIG.FADE_OUT_MS)
        except Exception:
            pass
        self._current_sound = None
        self._current_key = None
