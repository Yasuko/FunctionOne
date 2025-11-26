"""HC-SR04 超音波距離センサ サービスモジュール。

機能概要:
    - 任意数のセンサーを扱える (インスタンス複数生成)
    - GPIO ピン (TRIG / ECHO) を引数で指定
    - 判定距離しきい値: デフォルト 30cm (環境変数 `ULTRASONIC_THRESHOLD_CM` または引数で上書き)
    - 単発計測 / 閾値内判定 API と、ループ監視 (コールバック) の 2 方式

環境変数:
    ULTRASONIC_THRESHOLD_CM: 既定しきい値 (float, 例: 25.0)。未設定時 30.0。

基本的な計測アルゴリズム:
    1. TRIG ピンを 10µs High パルス
    2. ECHO ピンの High 継続時間を計測
    3. 距離(cm) = (パルス幅[秒] * 34300) / 2  (音速 343m/s)

依存ライブラリ:
    RPi.GPIO (実機 Raspberry Pi)。なければ警告を出しダミー (距離取得 None) で動作します。

使用例 (単発判定):
    >>> from services.ultrasonic import create_ultrasonic_sensor
    >>> sensor = create_ultrasonic_sensor(trig_pin=23, echo_pin=24)  # BCM 番号
    >>> if sensor.is_object_within_threshold():
    ...     print("しきい値内に物体あり")

使用例 (しきい値変更 15cm):
    >>> sensor = create_ultrasonic_sensor(23, 24, threshold_cm=15.0)
    >>> dist = sensor.measure_distance()
    >>> print(dist)

ループ監視例:
    >>> def on_detect(d):
    ...     print(f"検知 {d:.1f}cm")
    >>> sensor.watch(on_detect, interval=0.2)  # Ctrl+C で停止

テスト用 (1回のみ計測して終了):
    >>> sensor.watch(lambda d: print(d), run_forever=False)

複数センサー:
    >>> sensors = [create_ultrasonic_sensor(23,24), create_ultrasonic_sensor(5,6,40.0)]
    >>> any(s.is_object_within_threshold() for s in sensors)

後片付け (任意):
    >>> sensor.cleanup()

設計上の注意点 / 制約:
    - タイムアウト (デフォルト 0.03s) を過ぎた場合 None を返し判定 False
    - 環境ノイズによる瞬間的な誤検知を避けたい場合は、呼び出し側で複数回平均を取るなど拡張してください
    - `watch` はブロッキングループ。非同期化したい場合は Thread / asyncio.run_in_executor 等でラップ

将来的拡張候補:
    - 中央値/移動平均フィルタ
    - ヒステリシス (エントリ/エグジット閾値差)
    - asyncio 対応版 API
"""
from __future__ import annotations
import time
import logging
from dataclasses import dataclass
from typing import Callable, Optional

try:  # pragma: no cover - 実機依存
    import RPi.GPIO as GPIO  # type: ignore
except ImportError:  # pragma: no cover
    GPIO = None  # type: ignore

from .config import CONFIG

DistanceCallback = Callable[[float], None]


@dataclass
class UltrasonicConfig:
    trig_pin: int
    echo_pin: int
    threshold_cm: float | None = None  # None の場合 CONFIG からデフォルト採用
    settle_time: float = 0.02  # センサ安定待ち
    timeout: float = 0.03      # Echo 待機タイムアウト秒 (~5m 以上不要想定)

    def normalized_threshold(self) -> float:
        return self.threshold_cm if self.threshold_cm is not None else CONFIG.ULTRASONIC_THRESHOLD_CM


class UltrasonicSensor:
    def __init__(self, cfg: UltrasonicConfig):
        self.cfg = cfg
        self._initialized = False
        if GPIO is None:  # ライブラリ非存在環境ではダミー
            logging.warning("RPi.GPIO が見つからないため UltrasonicSensor はダミー動作になります")
        else:
            self._setup_gpio()

    # --- GPIO 初期化 -----------------------------------------------------
    def _setup_gpio(self):  # pragma: no cover - 実機依存
        if GPIO is None:
            return
        if not self._initialized:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(self.cfg.trig_pin, GPIO.OUT)
            GPIO.setup(self.cfg.echo_pin, GPIO.IN)
            GPIO.output(self.cfg.trig_pin, False)
            time.sleep(0.05)
            self._initialized = True
            logging.getLogger(__name__).info(
                "UltrasonicSensor init trig=%d echo=%d threshold=%.1fcm", self.cfg.trig_pin, self.cfg.echo_pin, self.cfg.normalized_threshold()
            )

    # --- 単発計測 -------------------------------------------------------
    def measure_distance(self) -> Optional[float]:
        """距離(cm) を返す。異常/未初期化/タイムアウト時は None。"""
        if GPIO is None:
            return None
        if not self._initialized:
            self._setup_gpio()
        # センサ安定待ち (複数連続取得時は最小限)
        if self.cfg.settle_time > 0:
            time.sleep(self.cfg.settle_time)
        # トリガパルス 10us
        GPIO.output(self.cfg.trig_pin, True)
        time.sleep(0.00001)
        GPIO.output(self.cfg.trig_pin, False)

        start_time = time.time()
        timeout_at = start_time + self.cfg.timeout

        # echo High 立ち上がり待ち
        while GPIO.input(self.cfg.echo_pin) == 0:
            if time.time() > timeout_at:
                return None
        pulse_start = time.time()

        # echo High 終了待ち
        while GPIO.input(self.cfg.echo_pin) == 1:
            if time.time() > timeout_at:
                return None
        pulse_end = time.time()

        pulse_duration = pulse_end - pulse_start
        distance_cm = (pulse_duration * 34300.0) / 2.0
        return distance_cm

    # --- 判定 API -------------------------------------------------------
    def is_object_within_threshold(self) -> bool:
        """現在の計測でしきい値内 (例: <=30cm) に物体があるか。"""
        d = self.measure_distance()
        if d is None:
            return False
        return d <= self.cfg.normalized_threshold()

    # --- ループ監視 -----------------------------------------------------
    def watch(self, callback: DistanceCallback, interval: float = 0.1, run_forever: bool = True, max_loops: int | None = None):
        """一定間隔で距離を計測し、閾値内を検知したら callback(distance_cm) を呼び出す。

        interval: 計測間隔秒
        run_forever: True の場合停止条件なし (KeyboardInterrupt で停止想定)
        max_loops: テスト用途などでループ回数制限したい場合指定
        """
        loops = 0
        threshold = self.cfg.normalized_threshold()
        logger = logging.getLogger(__name__)
        logger.debug("UltrasonicSensor.watch start interval=%.3fs threshold=%.1fcm", interval, threshold)
        try:
            while True:
                dist = self.measure_distance()
                if dist is not None and dist <= threshold:
                    logger.info("UltrasonicSensor detect dist=%.1fcm <= %.1fcm", dist, threshold)
                    try:
                        callback(dist)
                    except Exception as e:  # noqa: BLE001
                        logger.exception("callback 実行中に例外: %s", e)
                time.sleep(interval)
                loops += 1
                if not run_forever:
                    # max_loops が None の場合は 1 回のみで終了、とする (テスト支援)
                    if max_loops is None or loops >= max_loops:
                        break
        except KeyboardInterrupt:  # pragma: no cover
            logger.info("UltrasonicSensor.watch interrupted by user")
        finally:  # pragma: no cover
            logger.debug("UltrasonicSensor.watch end loops=%d", loops)

    # --- 後片付け -------------------------------------------------------
    def cleanup(self):  # pragma: no cover - 実機依存
        if GPIO is None:
            return
        try:
            GPIO.cleanup((self.cfg.trig_pin, self.cfg.echo_pin))
        except Exception:  # noqa: BLE001
            pass


# ヘルパー関数 -------------------------------------------------------------

def create_ultrasonic_sensor(trig_pin: int, echo_pin: int, threshold_cm: float | None = None) -> UltrasonicSensor:
    return UltrasonicSensor(UltrasonicConfig(trig_pin=trig_pin, echo_pin=echo_pin, threshold_cm=threshold_cm))
