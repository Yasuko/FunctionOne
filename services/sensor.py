"""MPU6050 加速度センサ取得ユーティリティ。

提供:
    - `init_mpu(address=0x68)`: センサ初期化 (I2C アドレス指定可)
    - `get_accel(sensor)`: 1 サンプル取得 (x,y,z[G] と取得時刻)
    - `AccelSample`: データコンテナ dataclass

例:
    >>> from services.sensor import init_mpu, get_accel
    >>> sensor = init_mpu()  # 0x68 / 0x69 など環境に合わせる
    >>> sample = get_accel(sensor)
    >>> sample.x, sample.y, sample.z
    (0.01, 0.02, 0.98)  # 例

エラー処理:
    - `mpu6050` ライブラリ未インストール時は RuntimeError を送出

拡張候補:
    - 温度/ジャイロ値取得 API 追加
    - 連続バッチ取得 (FIFO) 対応
    - 簡易キャリブレーション
"""
from __future__ import annotations
import time
import os
from dataclasses import dataclass
from typing import Optional

# --- smbus フォールバック対策 + バス自動切替 ---
# mpu6050-raspberrypi は 'smbus' を要求しますが、pip で入るのは通常 'smbus2' です。
# ラズパイで OS パッケージ python3-smbus が未導入だと `from mpu6050 import mpu6050`
# が ImportError になります。ここで smbus2 を "smbus" として注入して回避します。
import sys
from types import ModuleType

_smbus_import_chain_error: Optional[BaseException] = None
try:
    import smbus  # type: ignore  # noqa: F401
except Exception as _smbus_err:  # pragma: no cover - 実機でのみ発生しうる
    try:
        import smbus2 as _smbus2  # type: ignore
        _orig_SMBus = _smbus2.SMBus  # 元のクラスを退避（上書き後の再帰を防ぐ）

        # バス番号自動切替ラッパ。指定バスが無ければ 1->0 の順で試行。
        class _AutoSMBus:  # noqa: D401 - シンプルなラッパ
            """smbus2.SMBus を内包し、/dev/i2c-{bus} が無ければ代替バスを試す。"""

            def __init__(self, bus: int | None = None):
                default_bus = int(os.getenv("MPU_I2C_BUS", "1"))
                candidates: list[int] = []
                b = default_bus if bus is None else bus
                candidates.append(b)
                # よくある 1 と 0 をフォールバック候補に追加
                if b == 1:
                    candidates.append(0)
                elif b == 0:
                    candidates.append(1)
                else:
                    candidates.extend([1, 0])

                last_err: Optional[BaseException] = None
                for cand in candidates:
                    try:
                        self._bus = _orig_SMBus(cand)
                        self.bus = cand  # type: ignore[attr-defined]
                        break
                    except FileNotFoundError as e:
                        last_err = e
                        continue
                    except Exception as e:
                        # ほかの例外（PermissionError 等）も最後にまとめて報告
                        last_err = e
                        continue
                else:
                    # どれも開けない
                    if last_err is not None:
                        raise last_err
                    raise FileNotFoundError("I2C バスが見つかりませんでした (/dev/i2c-*)")

            def __getattr__(self, name):  # デリゲート
                return getattr(self._bus, name)

        # smbus2 を smbus として差し替えつつ、自動バス切替ラッパを適用
        _smbus2.SMBus = _AutoSMBus  # type: ignore[assignment]
        sys.modules['smbus'] = _smbus2
    except Exception as _smbus2_err:  # pragma: no cover
        _smbus_import_chain_error = _smbus2_err if _smbus2_err else _smbus_err
    else:
        _smbus_import_chain_error = None
else:
    _smbus_import_chain_error = None

# mpu6050 のインポート (上記の smbus シム後に実施)
try:
    from mpu6050 import mpu6050 as _mpu6050  # type: ignore
except Exception as _mpu_err:  # pragma: no cover
    mpu6050 = None  # type: ignore
    _mpu_import_error: Optional[BaseException] = _mpu_err
else:
    mpu6050 = _mpu6050  # type: ignore
    _mpu_import_error = None


@dataclass
class AccelSample:
    t: float
    x: float
    y: float
    z: float


def init_mpu(address: int = 0x68):
    if mpu6050 is None:
        # もう少し状況が分かるように詳細を出す
        details = []
        if _smbus_import_chain_error is not None:
            details.append(
                "smbus の読み込みに失敗しました。Raspberry Pi では 'sudo apt-get install -y python3-smbus i2c-tools' を実行してください。"
            )
        if _mpu_import_error is not None:
            details.append(f"mpu6050 インポート失敗: {_mpu_import_error}")
        details.append("'pip install mpu6050-raspberrypi' が実行されているか、実行中の Python と同じ環境に入っているかも確認してください。")
        raise RuntimeError("mpu6050 の初期化に失敗しました。" + (" ".join(details)))
    sensor = mpu6050(address)
    return sensor


def get_accel(sensor) -> AccelSample:  # type: ignore
    data = sensor.get_accel_data()
    t = time.time()
    return AccelSample(t=t, x=data['x'], y=data['y'], z=data['z'])
