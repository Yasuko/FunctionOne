"""pygame 全体初期化ユーティリティ。

目的:
    - アプリ全体で *必ず一度だけ* 安全に pygame / mixer を初期化する
    - オーディオデバイス (I2S など) の環境変数設定を統合 ( `prepare_audio_environment` )
    - mixer 未初期化による `mixer not initialized` エラーを防止
    - 既に初期化済みの場合は冪等 (何もしない)

主な処理順序:
    1. `prepare_audio_environment()` で SDL/ALSA デバイス環境変数設定
    2. まだ mixer 未初期化なら `pygame.mixer.pre_init()` -> `pygame.init()`
    3. チャンネル数拡張 (`pygame.mixer.set_num_channels`)

使用例:
    >>> from services.pygame_setup import ensure_pygame_initialized
    >>> ensure_pygame_initialized()
    >>> # 以降は pygame.mixer.Sound(...) 利用可

注意:
    - 失敗時は RuntimeError を送出 (呼び出し側でキャッチ可能)
    - `pygame.init()` は各サブモジュールを初期化するが、platform によっては
      `pygame.mixer.pre_init` のパラメータが反映されないケースを避けるため
      必要に応じ再初期化ロジックを簡易実装
    - 追加引数でサンプルレート等を変更可能
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Optional
import os

try:  # pragma: no cover - import 可否はランタイム依存
    import pygame  # type: ignore
except ImportError:  # pragma: no cover
    pygame = None  # type: ignore

from .audio_device import prepare_audio_environment
from .config import CONFIG


@dataclass(frozen=True)
class PygameInitParams:
    frequency: int = 44100
    size: int = -16  # 16bit signed
    channels: int = 2
    buffer: int = 2048
    total_channels: int = 8  # mixer.set_num_channels で確保する再生チャンネル総数


_initialized: bool = False  # モジュール内グローバルフラグ


def ensure_pygame_initialized(params: Optional[PygameInitParams] = None) -> None:
    """pygame / mixer の初期化を一度だけ行い、以後の呼び出しはスキップ。

    Args:
        params: 初期化パラメータ (None ならデフォルト)
    Raises:
        RuntimeError: pygame がインポートできない / mixer 初期化失敗
    """
    global _initialized
    if _initialized:
        return
    if pygame is None:
        raise RuntimeError("pygame がインストールされていません。'pip install pygame' を実行してください。")

    p = params or PygameInitParams()
    # 環境変数でバッファだけ簡易上書き (ALSA underrun 対策)
    buf_env = os.getenv("MPU_AUDIO_BUFFER")
    if buf_env:
        try:
            p = PygameInitParams(
                frequency=p.frequency,
                size=p.size,
                channels=p.channels,
                buffer=int(buf_env),
                total_channels=p.total_channels,
            )
            logging.info("pygame mixer buffer を環境変数で上書き: %s", buf_env)
        except Exception as e:  # noqa: BLE001
            logging.warning("MPU_AUDIO_BUFFER の解釈に失敗: %s", e)

    # オーディオデバイス環境 (I2S 等) を設定
    try:
        used = prepare_audio_environment(CONFIG.AUDIO_DEVICE, strategy=CONFIG.AUDIO_STRATEGY)
        if used:
            logging.info("使用オーディオデバイス: %s", used)
    except Exception as e:  # noqa: BLE001
        logging.warning("オーディオデバイス環境設定失敗: %s", e)

    # Windows 環境では SDL_AUDIODRIVER=alsa は無効のため注意ログ
    if os.name == 'nt':
        drv = os.environ.get("SDL_AUDIODRIVER")
        if drv == 'alsa':
            logging.warning("Windows で SDL_AUDIODRIVER=alsa が設定されています。Windows では 'directsound' や既定デバイスが使用されます。環境変数の影響を避けるため未設定を推奨します。")

    # 既に mixer が初期化済みならスキップ (別モジュールで init 済み想定)
    if not pygame.mixer.get_init():
        logging.info(
            "pygame 初期化開始 freq=%d size=%d channels=%d buffer=%d", p.frequency, p.size, p.channels, p.buffer
        )
        try:
            # pre_init -> init で指定パラメータを反映
            pygame.mixer.pre_init(
                frequency=p.frequency, size=p.size, channels=p.channels, buffer=p.buffer
            )
            pygame.init()
            # 念のため mixer 個別初期化 (一部環境で pygame.init だけでは mixer 無効の場合)
            if not pygame.mixer.get_init():  # まだなら強制 init
                pygame.mixer.init(frequency=p.frequency, size=p.size, channels=p.channels, buffer=p.buffer)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"pygame/mixer 初期化失敗: {e}") from e
    else:
        logging.debug("pygame: mixer は既に初期化済み (再初期化スキップ)")

    # チャンネル確保 (失敗しても致命的ではないため警告止まり)
    try:
        pygame.mixer.set_num_channels(p.total_channels)
    except Exception as e:  # noqa: BLE001
        logging.warning("pygame.mixer.set_num_channels 失敗: %s", e)

    _initialized = True
    mi = pygame.mixer.get_init()
    try:
        current_channels = pygame.mixer.get_num_channels()
    except Exception:  # noqa: BLE001
        current_channels = None
    # 実際に SDL が使っているドライバ名は環境変数ではなく mixer.get_init の成否のみでは分からないため、
    # 参考として SDL_AUDIODRIVER 環境値とチャネル数、ミュート状態の可能性を出力する。
    try:
        # pygame には全体の get_volume はないため、music チャネルのボリュームを参考表示
        music_vol = pygame.mixer.music.get_volume()
    except Exception:  # noqa: BLE001
        music_vol = None
    logging.info(
        "pygame 初期化完了 (mixer=%s freq/size/ch=%s total_channels=%s backend_env=%s music_vol=%s)",
        mi, mi, p.total_channels, os.environ.get("SDL_AUDIODRIVER"), music_vol,
    )

    # 任意: 起動時自己診断の短いテストトーンを鳴らして音経路を検証 (環境変数で有効化)
    if os.getenv("MPU_SELFTEST_BEEP", "0") in ("1", "true", "TRUE", "on", "ON"):
        try:
            import math
            sample_rate = p.frequency
            dur = 0.15  # 150ms
            freq = 880.0
            n = int(sample_rate * dur)
            # 16bit signed, stereo
            buf = bytearray()
            for i in range(n):
                s = int(32767 * 0.4 * math.sin(2 * math.pi * freq * (i / sample_rate)))
                # little-endian 16bit
                lo = s & 0xFF
                hi = (s >> 8) & 0xFF
                # stereo: L,R 同一
                buf.extend((lo, hi, lo, hi))
            snd = pygame.mixer.Sound(buffer=bytes(buf))
            ch = pygame.mixer.find_channel()
            if ch:
                ch.play(snd)
                logging.info("自己診断ビープを再生しました (%.0fHz %.0fms)", freq, dur * 1000)
        except Exception as e:  # noqa: BLE001
            logging.warning("自己診断ビープ失敗: %s", e)


__all__ = [
    "ensure_pygame_initialized",
    "PygameInitParams",
]
