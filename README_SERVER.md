# Sound Set Web UI (server)

このファイルは `server.py` を使った sound_set の表示 / 更新方法を説明します。

依存パッケージは既に `requirements.txt` に `Flask>=2.3` が含まれています。

Raspberry Pi 上で実行する場合の簡単な手順:

Windows / RPi (pwsh/bash) 共通:
```bash
python3 -m venv .venv
source .venv/bin/activate   # or .\.venv\Scripts\Activate on Windows
pip install -r requirements.txt
python server.py
```

ブラウザで `http://<raspberry-pi-ip>:5000/` にアクセスすると UI が表示されます。

注意:
- `sound_set` が存在しない場合は自動的に `1` が使われます。
- サーバはデフォルトで開発用サーバ（debug=True）を起動します。運用環境では gunicorn 等を推奨します。
