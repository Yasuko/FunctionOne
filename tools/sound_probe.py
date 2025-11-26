#!/usr/bin/env python3
"""サウンドファイル読み込みと再生の単体確認ツール（新仕様）。

- services.sound_loader.load_sounds() で読み込み結果を一覧表示
- 任意のパターン（例: E）を指定して1秒再生

使い方:
    python tools/sound_probe.py         # ロード結果のみ
    python tools/sound_probe.py E       # パターンE を1秒再生

環境変数例:
    MPU_AUDIO_DEVICE=plughw:2,0 MPU_OUTPUT_VOLUME=1.0 python tools/sound_probe.py E
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
import logging

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import pygame  # type: ignore
except Exception:
    pygame = None  # type: ignore

from services.pygame_setup import ensure_pygame_initialized
from services.sound_loader import load_sounds
from services.config import CONFIG


def main():
    logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(levelname)s: %(message)s')
    ensure_pygame_initialized()
    mapping = load_sounds()
    ok = [(k, v) for k, v in mapping.items() if v is not None]
    ng = [k for k, v in mapping.items() if v is None]
    logging.info("読み込み成功: %d 種 / 失敗: %d 種", len(ok), len(ng))
    if ng:
        logging.info("欠損/失敗キー: %s", ", ".join(ng))
    if not ok:
        logging.warning("再生可能なサウンドがありません。ファイル配置や ffmpeg(pydub) の有無を確認してください。")

    if len(sys.argv) >= 2:
        pattern = sys.argv[1]
        snd = mapping.get(pattern)
        if snd is None:
            logging.error("指定パターンのサウンドが見つかりません: %s", pattern)
            return
        vol = float(CONFIG.OUTPUT_VOLUME)
        try:
            pygame.mixer.music.set_volume(vol)
            ch = pygame.mixer.find_channel()
            if ch is None:
                logging.error("空きチャンネルがありません")
                return
            ch.set_volume(vol)
            ch.play(snd)
            logging.info("%s を 1.0 秒再生 (volume=%.2f)", pattern, vol)
            time.sleep(1.1)
        except Exception as e:
            logging.error("再生失敗: %s", e)


if __name__ == "__main__":
    main()
