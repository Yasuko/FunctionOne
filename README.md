# MPU6050 加速度パターン検知 & サウンド再生

Raspberry Pi 上で MPU6050 から x, y 加速度を 0.1 秒間隔で取得し、パターン (A-F) と急激/緩やか判定でサウンドを再生します。 

## 特徴
- 閾値: x, y それぞれ ±1.5 g
- 急激/緩やか: 0.3 秒前との差 |Δx| ≥ 0.5 または |Δy| ≥ 0.5 で "sharp"、未満で "soft"
- パターン A-F + (sharp|soft) で 12 種類のサウンド
- pygame による非ブロッキング再生
- Ctrl+C / SIGTERM で安全に終了

## パターン (実装上の採用定義)
依頼仕様内に一部矛盾があったため、以下の自然な運動解釈で再定義しています。必要なら `mpu6050_sound_player.py` の `decide_pattern` を編集してください。

| Pattern | 条件 | 意味 |
|---------|------|------|
| A | x ≥ +1.5g かつ y ≥ +1.5g | 加速しながら右コーナー |
| B | x ≤ -1.5g かつ y ≥ +1.5g | 減速しながら右コーナー |
| C | x ≥ +1.5g かつ y ≤ -1.5g | 加速しながら左コーナー |
| D | x ≤ -1.5g かつ y ≤ -1.5g | 減速しながら左コーナー |
| E | x ≥ +1.5g かつ |y| < 1.5g | ストレート加速 |
| F | x ≤ -1.5g かつ |y| < 1.5g | ストレート減速 |

## サウンドファイル配置
```
sounds/
  sound_A_sharp.mp3
  sound_A_soft.mp3
  ... (以下同様 B-F)
```
ファイルが存在しない場合は警告ログが出ますが動作は継続します。

mp3 再生には pygame/SDL_mixer が mp3 対応でビルドされている必要があります。もし再生エラーになる場合は wav 形式へ変換するか、`sudo apt install libsdl2-mixer-2.0-0` を確認してください。

### サウンドセットの切り替え (1〜4)
プロジェクトルートに `sound_set` というテキストファイルを置き、1〜4 の数字を1文字で記述すると、`sounds/<数字>` フォルダを読み込み対象にします。

例: `sound_set` の内容が `3` の場合は `sounds/3/` 配下のファイルを使用します。

- `sound_set` が存在しない、または 1〜4 以外の値の場合は既定で `sounds/1` を使用します。

## 依存関係インストール
I2C を有効化し、ユーザを `i2c` グループへ追加:
```bash
sudo raspi-config   # Interface Options -> I2C を有効化
sudo usermod -aG i2c $USER
newgrp i2c
```

Python パッケージ:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

dtoverlay=hifiberry-dac
### MAX98357A (I2S) 出力について
Raspberry Pi + MAX98357A を I2S で接続し、pygame から直接再生できます。最新版では `services/audio_device.py` により、明示指定が無い場合でも自動検出を試みます。

#### 配線 (例)
| Raspberry Pi ピン | 役割 (I2S) | MAX98357A |
|-------------------|-----------|-----------|
| PIN 2 (5V)        | 5V        | VIN       |
| PIN 6 (GND)       | GND       | GND       |
| PIN 12 GPIO18     | BCLK      | BCLK      |
| PIN 35 GPIO19     | LRCLK/FS  | LRC       |
| PIN 40 GPIO21 (*) | PCM_DIN?  | DIN       |

(*) 一般的な I2S 出力(DATA) は GPIO20 (PIN 38, PCM_DOUT) を使用します。仕様や参考資料によって記述が揺らぐことがあるため、もし音が出ない場合は MAX98357A の DIN を PIN 38 (GPIO20) に接続し直してください。

#### 設定手順
1. I2S を有効化:
```bash
sudo raspi-config  # Interface Options -> I2S (または Audio -> I2S) を有効化
```
2. `/boot/config.txt` に以下を追加 (再起動後有効):
```text
dtparam=i2s=on
dtoverlay=hifiberry-dac
```
3. 再起動後デバイス確認:
```bash
aplay -l
```
  例: `card 0: sndrpihifiberry, device 0: ...`

#### 実行方法
自動検出に任せる (推奨):
```bash
python mpu6050_sound_player.py
```
特定の hw を強制したい場合:
```bash
MPU_AUDIO_DEVICE="hw:0,0" python mpu6050_sound_player.py
```
SDL 経路の強制 (PulseAudio 無効化環境などで必要な場合):
```bash
SDL_AUDIODRIVER=alsa MPU_AUDIO_DEVICE="hw:0,0" python mpu6050_sound_player.py
```

#### 仕組み
`MPU_AUDIO_DEVICE` 未指定時、`aplay -l` の出力から "MAX98357A", "HiFiBerry" など既知キーワードを含む行を探索し、最初に見つかった `card N device M` を `hw:N,M` として SDL/pygame に適用します。

#### トラブルシュート
- 自動検出失敗: `aplay -l` の出力を添えて `MPU_AUDIO_DEVICE` を手動指定。
- 音が歪む/出ない: 配線 (特に DIN のピン) / GND 共通 / 5V 電源容量を確認。
- 48kHz で動かしたい: `pygame.mixer.pre_init(frequency=48000, ...)` に変更可能。

## 実行
```bash
python mpu6050_sound_player.py
```
ログレベルを変えたい場合:
```bash
MPU_PLAYER_LOG=DEBUG python mpu6050_sound_player.py
```

## ログ例
```
[2025-09-30 10:00:00] INFO: MPU6050 サウンドプレーヤ開始
[2025-09-30 10:00:02] INFO: Play A-sharp
```

## よくある問題
- pygame が ALSA デバイスを開けない: `sudo apt install python3-pygame` や `sudo apt install libsdl2-mixer-2.0-0` を確認。
- I2C 読み取り失敗: 配線 (VCC, GND, SDA, SCL) / 3.3V 使用を確認。
- 常に 0 付近: MPU6050 の姿勢 (重力方向) と軸定義の差異に注意。閾値調整やオフセット補正を検討。

## カスタマイズ
- 急激判定を合成加速度で行いたい場合: `decide_intensity` 内で sqrt(dx^2 + dy^2) を計算し閾値比較に変更。
- 連続同一パターン時の再生頻度: `MIN_PLAY_INTERVAL` や再生条件部分を調整。

## ライセンス
このサンプルは自由に改変利用可能です。サウンドファイルのライセンスは別途ご注意ください。
