"""ログ設定モジュール。

目的:
    - 単一の `setup_logging()` を呼び出してロガー共通初期化
    - ログレベルは環境変数 `MPU_PLAYER_LOG` (例: DEBUG/INFO/WARNING) で制御 (`config.CONFIG.LOG_LEVEL`)

使用例:
    >>> from services.logging_setup import setup_logging
    >>> setup_logging()
    >>> import logging; logging.info("started")

出力フォーマット:
    [timestamp] LEVEL: message

注意:
    - `basicConfig` を使うため、既に他で設定済みの場合は効果がない (必要であれば `force=True` に拡張可)
"""
from __future__ import annotations
import logging
from .config import CONFIG


def setup_logging():
    logging.basicConfig(level=CONFIG.LOG_LEVEL, format='[%(asctime)s] %(levelname)s: %(message)s')
    logging.getLogger(__name__).debug("Logging initialized with level %s", CONFIG.LOG_LEVEL)
