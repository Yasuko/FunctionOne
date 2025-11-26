"""サウンドファイルロードユーティリティ（新仕様）。

目的:
    - `sounds/` から新パターン (A〜J) の mp3 を読み込み辞書化（強度 sharp/soft 廃止）
    - 無いファイルは `None` 登録し欠損をログ警告

命名規則:
    sound_<Pattern>.mp3  例: sound_A.mp3, sound_J.mp3

戻り値:
    Dict[pattern -> pygame.mixer.Sound | None]

使用例:
    >>> from services.sound_loader import load_sounds
    >>> mapping = load_sounds()
    >>> snd = mapping.get(('A','sharp'))
    >>> if snd: snd.play()

注意:
    - `pygame` が未インポート (未インストール) の場合は空 dict を返す
    - 読み込み失敗時 (デコード不可など) は警告し None 登録
    - 実行前に `pygame.mixer.init()` が必要（呼び出し側で行う）

拡張案:
    - フォーマット自動列挙 (mp3 / wav / ogg)
    - Lazy ロード (要求時ロード)
    - 音量メタデータ (正規化) 対応
"""
from __future__ import annotations
import os
import logging
from typing import Dict, Optional, Any

try:
    import pygame  # type: ignore
except ImportError:  # pragma: no cover
    pygame = None  # type: ignore

from .config import CONFIG
from .pygame_setup import PygameInitParams  # デフォルトのミキサー設定参照用


def _read_sound_set_number(base_sounds_dir: str) -> int:
    """プロジェクトルートの `sound_set` を読み取り、1〜4 の番号を返す。

    - ファイルが存在しない、または内容が不正な場合は 1 を返す
    - 余分な空白や改行は無視
    """
    try:
        # base_sounds_dir の親ディレクトリがプロジェクトルート
        project_root = os.path.abspath(os.path.join(base_sounds_dir, os.pardir))
        selector_path = os.path.join(project_root, "sound_set")
        if not os.path.isfile(selector_path):
            return 1
        with open(selector_path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        n = int(content)
        if 1 <= n <= 4:
            return n
    except Exception:
        # どんなエラーでも既定の 1
        pass
    return 1


def get_active_sound_dir() -> str:
    """現在有効なサウンドディレクトリを返す。

    ./sound_set の値 (1〜4) に応じて ./sounds/<n> を選択。
    フォルダが存在しない場合や不正時は ./sounds/1 にフォールバック。
    戻り値は絶対パス。
    """
    base = os.path.abspath(CONFIG.SOUND_DIR)
    n = _read_sound_set_number(base)
    candidate = os.path.join(base, str(n))
    if os.path.isdir(candidate):
        return candidate
    # フォルダが無い場合は 1 にフォールバック
    fallback = os.path.join(base, "1")
    return fallback if os.path.isdir(fallback) else base


def load_sounds() -> Dict[str, Optional[Any]]:
    mapping: Dict[str, Optional[Any]] = {}
    if not pygame:
        return mapping
    # 選択されたサウンドセットのディレクトリを決定
    sound_dir = get_active_sound_dir()
    # 新パターン A〜J
    for pattern in list("ABCDEFGHIJ"):
        candidates = [
            f"sound_{pattern}.mp3",
            # 互換: 旧命名（sharp/soft）存在時は sharp を優先
            f"sound_{pattern}_sharp.mp3",
            f"sound_{pattern}_soft.mp3",
        ]
        loaded = False
        for fname in candidates:
            path = os.path.join(sound_dir, fname)
            if not os.path.isfile(path):
                continue
            try:
                mapping[pattern] = pygame.mixer.Sound(path)
                loaded = True
                if fname != candidates[0]:
                    logging.info("互換ロード: %s -> %s", pattern, fname)
                break
            except Exception as e:  # noqa: BLE001
                try:
                    from pydub import AudioSegment  # type: ignore
                    logging.info("pygame 直接読み込み失敗のため pydub フォールバック: %s (%s)", path, e)
                    seg = AudioSegment.from_file(path)
                    target_rate = PygameInitParams().frequency
                    seg = seg.set_frame_rate(target_rate).set_sample_width(2).set_channels(2)
                    mapping[pattern] = pygame.mixer.Sound(buffer=seg.raw_data)
                    loaded = True
                    if fname != candidates[0]:
                        logging.info("互換ロード(pydub): %s -> %s", pattern, fname)
                    break
                except Exception as e2:  # noqa: BLE001
                    logging.warning("サウンド読み込み失敗 %s: %s (pydub フォールバックも失敗: %s)", path, e, e2)
                    # 次候補へ
        if not loaded:
            logging.warning("サウンドファイルが見つかりません（試行: %s）", ", ".join(candidates))
            mapping[pattern] = None
    return mapping
