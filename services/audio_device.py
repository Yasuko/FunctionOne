"""I2S (MAX98357A など) 用 ALSA デバイス検出ユーティリティ。

目的:
  - Raspberry Pi で I2S DAC を dtoverlay (例: hifiberry-dac, i2s-mmap) で有効化した際の ALSA カード番号を自動取得
  - `CONFIG.AUDIO_DEVICE` が空の場合に `hw:<card>,<device>` 形式を推定
  - SDL / pygame 初期化前に環境変数を設定する補助関数を提供

手法:
  - `aplay -l` (arecord ではなく再生デバイス一覧) をサブプロセスで取得し、既知のキーワードをマッチ
  - 代表的なオーバーレイ名や記述: "sndrpihifiberry", "MAX98357A", "HiFiBerry", "i2s" など

使用例:
  >>> from services.audio_device import prepare_audio_environment
  >>> dev = prepare_audio_environment("", prefer_keywords=("MAX98357A",))
  >>> # dev が None でなければ I2S デバイスが選択された

制約:
  - `aplay` コマンドが存在しない環境では検出せず None
  - 複数候補がある場合は最初にマッチしたものを採用
  - 高度なカード優先順位付けは未実装 (必要なら拡張)

環境変数:
    - MPU_AUDIO_DEVICE
            * 明示的に ALSA デバイス名を指定 (例: "plughw:0,0")
            * 特別値 "default" / "system" を指定すると自動検出を無効化し、
                SDL/ALSA の既定出力を使用 (環境変数を設定しない)
    - MPU_AUDIO_AUTODETECT
            * "0"/"false"/"no"/"off" のいずれかで自動検出を無効化
                (CONFIG.AUDIO_DEVICE が未指定でも自動検出を行わない)
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
import os
import re
import subprocess
from typing import Iterable, Optional


DEFAULT_KEYWORDS = (
    "MAX98357",
    "MAX98357A",
    "HiFiBerry",
    "hifiberry",
    "sndrpihifiberry",
    # Google voiceHAT 系
    "voicehat",
    "googlevoicehat",
    "snd_rpi_googlevoicehat",
    "sndrpigooglevoi",
)


@dataclass
class DetectedDevice:
    card: int
    device: int
    raw_line: str

    @property
    def hw_string(self) -> str:
        # 互換性のため plughw を既定にし、自動的なフォーマット/レート変換を許可
        return f"plughw:{self.card},{self.device}"


CARD_LINE_RE = re.compile(r"^card (\d+): .*?device (\d+):", re.IGNORECASE)


def _run_aplay_list() -> Optional[str]:
    try:
        out = subprocess.check_output(["aplay", "-l"], stderr=subprocess.STDOUT, text=True)
        return out
    except (OSError, subprocess.CalledProcessError):  # pragma: no cover - ランタイム依存
        return None


def detect_i2s_device(prefer_keywords: Iterable[str] | None = None) -> Optional[DetectedDevice]:
    """ALSA 再生デバイス一覧から I2S DAC と思われるデバイスを返す。

    優先キーワード `prefer_keywords` が指定されればそれを優先し、無ければ `DEFAULT_KEYWORDS`。
    最初に *行全体* にキーワードが (大小無視で) 含まれる行を採用。
    見つからなければ None。
    """
    listing = _run_aplay_list()
    if not listing:
        logging.debug("I2S 検出: aplay -l 実行不可または出力なし")
        return None
    kws = [k.lower() for k in (prefer_keywords or DEFAULT_KEYWORDS)]
    for line in listing.splitlines():
        # まず "card x: ..., device y:" 形式の行のみを対象にする
        m = CARD_LINE_RE.search(line)
        if not m:
            continue
        low = line.lower()
        if any(k in low for k in kws):
            # 例: 'card 0: sndrpihifiberry [snd_rpi_hifiberry_dac], device 0: ...'
            card = int(m.group(1))
            device = int(m.group(2))
            logging.info("I2S デバイス候補検出: card=%d device=%d line=%s", card, device, line.strip())
            return DetectedDevice(card, device, line.strip())
    logging.debug("I2S 検出: 該当キーワード行なし")
    return None


def detect_named_device(name_keywords: Iterable[str]) -> Optional[DetectedDevice]:
    """`aplay -l` から名前にキーワードを含むデバイス (card, device) を検出。

    最初にマッチしたものを返す。見つからなければ None。
    """
    listing = _run_aplay_list()
    if not listing:
        return None
    kws = [k.lower() for k in name_keywords]
    for line in listing.splitlines():
        m = CARD_LINE_RE.search(line)
        if not m:
            continue
        low = line.lower()
        if any(k in low for k in kws):
            card = int(m.group(1))
            device = int(m.group(2))
            logging.info("デバイス候補検出: card=%d device=%d line=%s", card, device, line.strip())
            return DetectedDevice(card, device, line.strip())
    return None


def detect_headphones_device() -> Optional[DetectedDevice]:
    """ヘッドフォン出力を優先的に検出。

    - 名前に "Headphones" を含む行を優先
    - 見つからなければ card 0, device 0 が存在すればそれを使用
    """
    d = detect_named_device(["headphones"])  # 例: bcm2835 Headphones
    if d:
        return d
    # フォールバック: card 0, device 0 が存在するか簡易確認
    listing = _run_aplay_list()
    if listing and re.search(r"^card 0: .*?device 0:", listing, re.MULTILINE | re.IGNORECASE):
        return DetectedDevice(card=0, device=0, raw_line="card 0, device 0 (fallback)")
    return None


def detect_hdmi_device() -> Optional[DetectedDevice]:
    """HDMI 出力を優先的に検出。

    - 名前に "hdmi" を含む行を優先 (例: vc4-hdmi)
    - 見つからなければ card 2, device 0 が存在すればそれを使用
    """
    d = detect_named_device(["hdmi"])  # 例: vc4-hdmi
    if d:
        return d
    listing = _run_aplay_list()
    if listing and re.search(r"^card 2: .*?device 0:", listing, re.MULTILINE | re.IGNORECASE):
        return DetectedDevice(card=2, device=0, raw_line="card 2, device 0 (fallback)")
    return None


def prepare_audio_environment(
    config_audio_device: str,
    strategy: Optional[str] = None,
    prefer_keywords: Iterable[str] | None = None,
) -> Optional[str]:
    """pygame 初期化前に I2S デバイス選択を行い環境変数を設定。

    優先順位:
      1. 明示指定 (config_audio_device != "")
      2. 自動検出 (detect_i2s_device)
      3. 何も無ければ None

    戻り値: 実際に使用する hw 文字列 (例 'hw:0,0') か None
    """
    # 1) 明示指定の扱い
    if config_audio_device:
        lower = config_audio_device.strip().lower()
        if lower in ("default", "system"):
            # 既定出力を使用 (SDL/ALSA の環境変数を設定しない)
            logging.info("AUDIO_DEVICE=default/system 指定: システムデフォルト出力を使用します")
            return None
        _apply_env(config_audio_device, reason="CONFIG 指定")
        return config_audio_device

    # 2) 自動検出の有効/無効 (環境変数で抑制可)
    auto_env = os.getenv("MPU_AUDIO_AUTODETECT", "1").strip().lower()
    if auto_env in ("0", "false", "no", "off"):
        logging.info("MPU_AUDIO_AUTODETECT=%s により自動検出を無効化: システムデフォルト出力を使用します", auto_env)
        return None

    # 3) 戦略に基づく検出
    st = (strategy or os.getenv("MPU_AUDIO_STRATEGY", "headphones")).strip().lower()
    if st == "headphones":
        d = detect_headphones_device()
        if d:
            _apply_env(d.hw_string, reason="戦略=headphones")
            return d.hw_string
        logging.info("戦略=headphones だが検出できませんでした: システムデフォルト使用")
        return None
    elif st == "hdmi":
        d = detect_hdmi_device()
        if d:
            _apply_env(d.hw_string, reason="戦略=hdmi")
            return d.hw_string
        logging.info("戦略=hdmi だが検出できませんでした: システムデフォルト使用")
        return None
    elif st == "i2s":
        detected = detect_i2s_device(prefer_keywords)
        if detected:
            _apply_env(detected.hw_string, reason="戦略=i2s 自動検出")
            return detected.hw_string
        logging.info("戦略=i2s だが検出できませんでした: システムデフォルト使用")
        return None
    else:  # "system"
        logging.info("戦略=system: システムデフォルト出力を使用します")
        return None


def _apply_env(hw_string: str, reason: str):
    # SDL が PulseAudio などを優先し意図せず別経路になるのを避けるため ALSA を明示
    if not os.getenv("SDL_AUDIODRIVER"):
        os.environ["SDL_AUDIODRIVER"] = "alsa"
    os.environ["AUDIODEV"] = hw_string
    # 一部の pygame バージョンは SDL_AUDIODRIVER + AUDIODEV を参照、最新 SDL2 では SDL_AUDIODRIVER=alsa で ALSA のデフォルト .asoundrc ルートを掴む
    logging.info("オーディオデバイス設定 (%s): %s SDL_AUDIODRIVER=%s", reason, hw_string, os.environ.get("SDL_AUDIODRIVER"))


__all__ = [
    "detect_i2s_device",
    "prepare_audio_environment",
    "DetectedDevice",
]
