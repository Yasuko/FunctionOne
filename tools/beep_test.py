#!/usr/bin/env python3
"""オーディオ経路の自己診断スクリプト。

- pygame を使って 880Hz/150ms のビープを 3 回鳴らします。
- 実際に音が出るか、遅延はないかを切り分ける用途です。
- 既存の初期化ユーティリティを利用し、設定や I2S デバイス選択も反映します。

使い方:
    python tools\beep_test.py

環境変数:
    MPU_OUTPUT_VOLUME=1.0   # 0.0〜1.0。必要に応じて変更
    MPU_AUDIO_DEVICE=       # Linux で ALSA の hw 指定を行いたい場合
"""
from __future__ import annotations

import time
import logging

try:
    import pygame  # type: ignore
except Exception:
    pygame = None  # type: ignore

import sys
from pathlib import Path

# リポジトリ直下以外から実行された場合も import できるように、プロジェクトルートを sys.path に追加
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.pygame_setup import ensure_pygame_initialized
from services.config import CONFIG


def main():
    logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(levelname)s: %(message)s')
    try:
        ensure_pygame_initialized()

        if pygame is None:
            logging.error("pygame がインストールされていません。")
            return

        # 音量適用
        vol = float(CONFIG.OUTPUT_VOLUME)
        try:
            pygame.mixer.music.set_volume(vol)
            for ch_id in range(pygame.mixer.get_num_channels()):
                pygame.mixer.Channel(ch_id).set_volume(vol)
            logging.info("volume=%.2f を適用", vol)
        except Exception as e:
            logging.warning("音量設定失敗: %s", e)

        # 880Hz の短いビープを 3 回
        import math
        sr = 44100
        dur = 0.15
        freq = 880.0
        n = int(sr * dur)
        buf = bytearray()
        for i in range(n):
            s = int(32767 * 0.5 * math.sin(2 * math.pi * freq * (i / sr)))
            lo = s & 0xFF
            hi = (s >> 8) & 0xFF
            buf.extend((lo, hi, lo, hi))  # stereo
        snd = pygame.mixer.Sound(buffer=bytes(buf))

        for i in range(3):
            ch = pygame.mixer.find_channel()
            if ch:
                ch.play(snd)
                logging.info("Beep %d", i + 1)
                time.sleep(0.25)
            else:
                logging.error("空きチャンネルが見つかりませんでした")
                break

        time.sleep(0.4)
    finally:
        try:
            if pygame:
                pygame.mixer.stop()
                pygame.quit()
                logging.info("pygame を終了しました")
        except Exception:
            pass


if __name__ == "__main__":
    main()
