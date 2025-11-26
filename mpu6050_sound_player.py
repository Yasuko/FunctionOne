#!/usr/bin/env python3
"""メインエントリ。サービスモジュールへ分割後の統括スクリプト。

役割:
  - 各サービス (設定, ログ, センサ, フィルタ, パターン判定, サウンド再生) を初期化
  - メインループでサンプル取得 -> フィルタ -> 判定 -> 再生 のフローを実行
  - Ctrl+C / SIGTERM で安全に終了

元の詳細実装は `services/` 以下に移動しました。
"""
from __future__ import annotations

import time
import signal
import logging
import os
try:
    import pygame  # type: ignore
except ImportError:  # pragma: no cover
    pygame = None  # type: ignore

from services.config import CONFIG
from services.logging_setup import setup_logging
from services.sensor import init_mpu, get_accel, AccelSample
from services.smoothing import MovingAverageFilter, apply_filters
from services.patterns import decide, PatternDecision
from services.sound_loader import load_sounds, get_active_sound_dir
from services.player import CrossFadePlayer
from services.audio_device import prepare_audio_environment
from services.ultrasonic import create_ultrasonic_sensor, UltrasonicSensor


def main():
    setup_logging()
    logging.info("MPU6050 サウンドプレーヤ開始")

    # pygame 初期化を専用関数に統合 (mixer not initialized 対策)
    from services.pygame_setup import ensure_pygame_initialized  # 遅延 import で循環防止
    ensure_pygame_initialized()

    sounds = load_sounds()
    player = CrossFadePlayer()

    # --- アイドルサウンド読み込み（指定のファイル名を優先、無ければフォールバック）---
    idle_sound = None
    idle_candidates = ("sound_A.mp3", "sound_A.mp3")  # 指示名を優先、存在しなければ一般的な綴りへ
    if pygame:
        try:
            import os as _os
            idle_path = None
            for fname in idle_candidates:
                # ./sound_set の値に応じたサウンドディレクトリを使用
                p = _os.path.join(get_active_sound_dir(), fname)
                if _os.path.isfile(p):
                    idle_path = p
                    break
            if idle_path:
                try:
                    idle_sound = pygame.mixer.Sound(idle_path)
                except Exception as e:  # noqa: BLE001
                    # pydub フォールバック
                    try:
                        from pydub import AudioSegment  # type: ignore
                        from services.pygame_setup import PygameInitParams
                        logging.info("idle 読み込みに pydub フォールバック: %s (%s)", idle_path, e)
                        seg = AudioSegment.from_file(idle_path)
                        target_rate = PygameInitParams().frequency
                        seg = seg.set_frame_rate(target_rate).set_sample_width(2).set_channels(2)
                        idle_sound = pygame.mixer.Sound(buffer=seg.raw_data)
                    except Exception as e2:  # noqa: BLE001
                        logging.warning("idle サウンド読み込み失敗 %s: %s", idle_path, e2)
            else:
                logging.warning("idle サウンドファイルが見つかりません (%s)", ", ".join(idle_candidates))
        except Exception as e:  # noqa: BLE001
            logging.warning("idle サウンド初期化時に例外: %s", e)

    # --- 超音波センサー初期化 (A, B) ---
    # A: trig=13 echo=11, B: trig=18 echo=16 (BCM 番号想定)
    try:
        ultrasonic_a: UltrasonicSensor = create_ultrasonic_sensor(trig_pin=24, echo_pin=23)
        ultrasonic_b: UltrasonicSensor = create_ultrasonic_sensor(trig_pin=22, echo_pin=27)
    except Exception as e:  # noqa: BLE001
        logging.warning("超音波センサー初期化失敗: %s", e)
        ultrasonic_a = None  # type: ignore
        ultrasonic_b = None  # type: ignore

    # 可搬なフィルタ構成 (必要なら他フィルタを追加)
    filters = [MovingAverageFilter(window_size=5)]

    try:
        sensor = init_mpu()
    except Exception as e:  # noqa: BLE001
        logging.error("MPU6050 初期化失敗: %s", e)
        return

    history: list[AccelSample] = []
    # --- 連続パターン検出用の状態 ---
    # 同一 pattern が連続した回数を計測。変更があれば全リセット。
    last_key: str | None = None
    repeat_count: int = 0
    idle_triggered: bool = False
    running = True

    def handle_sig(sig, frame):  # noqa: ANN001
        nonlocal running
        logging.info("シグナル受信 (%s) -> 終了フラグ", sig)
        running = False

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    # --- 超音波センサー パルス判定用 状態管理 ---
    # 2秒以内に False -> True -> False の遷移が起きたらそのセンサーを一時的にアクティブとする
    PULSE_WINDOW_SEC = 2.0
    # 各センサーについて現在の FSM ステージと遷移開始時刻を記録
    # stage 0: 待機 (初期 / 最終 False 状態)
    # stage 1: False->True を検出し True 継続観測中
    # stage 2: False->True->False 完了 (アクティブフラグを1ループだけ立てて stage0 に戻す)
    sensor_fsm = {
        'A': {'stage': 0, 't0': 0.0},
        'B': {'stage': 0, 't0': 0.0},
    }

    def update_ultrasonic_fsm(label: str, sensor: UltrasonicSensor | None, now: float) -> bool:
        """センサーの距離しきい値内/外を bool として取得し F-T-F パターンを判定。

        戻り値: 今ループでアクティブ判定が成立したら True。
        """
        if sensor is None:
            return False
        within = sensor.is_object_within_threshold()
        fsm = sensor_fsm[label]
        stage = fsm['stage']
        # stage 遷移
        if stage == 0:
            # False を確認しつつ True 立ち上がり待ち
            if within:  # False->True
                fsm['stage'] = 1
                fsm['t0'] = now
        elif stage == 1:
            # True の後 False に戻れば完了。ただし時間制限あり
            if not within:  # True->False
                if (now - fsm['t0']) <= PULSE_WINDOW_SEC:
                    # 完了: アクティブ扱い (次ループで stage 0 に戻る)
                    fsm['stage'] = 2
                else:
                    # タイムアウト -> リセット
                    fsm['stage'] = 0
            elif (now - fsm['t0']) > PULSE_WINDOW_SEC:
                # True 継続で時間超過 -> リセット
                fsm['stage'] = 0
        elif stage == 2:
            # 1 ループだけアクティブを返しリセット
            fsm['stage'] = 0
            return True
        return False

    try:
        while running:
            loop_start = time.time()
            try:
                raw_sample = get_accel(sensor)
                sample = apply_filters(raw_sample, filters)
                history.append(sample)
                if len(history) > 200:
                    history[:] = history[-200:]
            except Exception as e:  # noqa: BLE001
                logging.warning("センサ読み取り失敗: %s", e)
                time.sleep(CONFIG.SAMPLE_INTERVAL)
                continue

            # 超音波センサー状態更新
            now = time.time()
            sensor_a_active = update_ultrasonic_fsm('A', ultrasonic_a, now)
            sensor_b_active = update_ultrasonic_fsm('B', ultrasonic_b, now)

            decision: PatternDecision = decide(history, sensor_a=sensor_a_active, sensor_b=sensor_b_active)
            logging.debug(
                "ax=%.3f ay=%.3f pattern=%s reason=%s sensorA=%s sensorB=%s fsmA=%s fsmB=%s",
                sample.x, sample.y,
                decision.pattern, decision.reason,
                sensor_a_active, sensor_b_active,
                sensor_fsm['A']['stage'], sensor_fsm['B']['stage']
            )

            if decision.pattern:
                key = decision.pattern
                # 連続パターンのカウントと再生制御
                if last_key is None or key != last_key:
                    # パターンが変わった -> カウント全リセットし、今回を初回として扱う
                    last_key = key
                    repeat_count = 1
                    idle_triggered = False

                    snd = sounds.get(key)

                    # 最低再生時間ロジック: 再生中かつ経過がしきい値未満ならスキップ
                    now = time.time()
                    is_playing = False
                    last_started = 0.0
                    try:
                        is_playing = player.is_playing()
                        last_started = player.last_play_time()
                    except Exception:  # noqa: BLE001
                        pass

                    elapsed = now - last_started if last_started > 0 else float("inf")
                    if is_playing and elapsed < CONFIG.MIN_PLAY_SECONDS:
                        logging.debug(
                            "min-play guard: 再生中%.2fs < 最低%.2fs のため次をスキップ key=%s",
                            elapsed, CONFIG.MIN_PLAY_SECONDS, key,
                        )
                    else:
                        player.play(snd, key)
                else:
                    # 同一パターンが継続 -> 再生は常にスキップ（2秒を超えても再生しない）
                    repeat_count += 1
                    logging.debug("同一パターン継続: key=%s count=%d", key, repeat_count)
                    # 11回目以降は idle をループ再生し続ける（既に再生中なら何もしない）
                    if repeat_count > 10 and idle_sound is not None:
                        if not idle_triggered:
                            try:
                                player.play_loop(idle_sound, "IDLE")
                                idle_triggered = True
                                logging.info("idle ループ開始: 同一パターンが %d 回を超過", repeat_count)
                            except Exception as e:  # noqa: BLE001
                                logging.warning("idle ループ開始失敗: %s", e)
                        else:
                            # 念のため、停止していたら再開
                            try:
                                if not player.is_playing():
                                    player.play_loop(idle_sound, "IDLE")
                            except Exception:
                                pass
            else:
                # パターンが無い / 未確定 -> カウント全リセット
                if last_key is not None or repeat_count != 0:
                    logging.debug("パターン未検出のためカウントリセット")
                # idle 継続条件から外れるため停止（idle 継続要件: 同一パターンが続くこと）
                try:
                    if idle_triggered:
                        player.stop()
                except Exception:
                    pass
                last_key = None
                repeat_count = 0
                idle_triggered = False

            elapsed = time.time() - loop_start
            remaining = CONFIG.SAMPLE_INTERVAL - elapsed
            if remaining > 0:
                time.sleep(remaining)
    finally:
        logging.info("終了処理中...")
        # 超音波 GPIO の解放
        try:
            if 'ultrasonic_a' in locals() and ultrasonic_a is not None:
                ultrasonic_a.cleanup()
            if 'ultrasonic_b' in locals() and ultrasonic_b is not None:
                ultrasonic_b.cleanup()
        except Exception:  # noqa: BLE001
            pass
        if pygame:
            try:
                pygame.mixer.stop()
            except Exception:  # noqa: BLE001
                pass
            pygame.quit()
        logging.info("終了")


if __name__ == "__main__":
    main()
