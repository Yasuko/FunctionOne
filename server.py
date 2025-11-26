from flask import Flask, render_template, request, redirect, url_for, jsonify
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SOUND_SET_PATH = os.path.join(HERE, 'sound_set')

app = Flask(__name__)


def read_sound_set():
    try:
        with open(SOUND_SET_PATH, 'r', encoding='utf-8') as f:
            v = f.read().strip()
            if v in {'1', '2', '3', '4'}:
                return v
    except FileNotFoundError:
        pass
    return '1'


def write_sound_set(value: str):
    if value not in {'1', '2', '3', '4'}:
        raise ValueError('invalid value')
    with open(SOUND_SET_PATH, 'w', encoding='utf-8') as f:
        f.write(value)


@app.route('/')
def index():
    current = read_sound_set()
    return render_template('index.html', current=current)


@app.route('/set', methods=['POST'])
def set_sound():
    # Accept form POST or JSON
    choice = None
    if request.is_json:
        data = request.get_json(silent=True) or {}
        choice = str(data.get('choice', '')).strip()
    else:
        choice = str(request.form.get('choice', '')).strip()

    if choice not in {'1', '2', '3', '4'}:
        # Return friendly error for AJAX, else redirect back
        if request.is_json:
            return jsonify({'ok': False, 'error': 'invalid choice'}), 400
        return redirect(url_for('index'))

    try:
        write_sound_set(choice)
    except Exception:
        if request.is_json:
            return jsonify({'ok': False, 'error': 'write_failed'}), 500
        return redirect(url_for('index'))

    if request.is_json:
        return jsonify({'ok': True, 'choice': choice})
    return redirect(url_for('index'))


@app.route('/health')
def health():
    return jsonify({'status': 'ok', 'current': read_sound_set()})


if __name__ == '__main__':
    print(f"[server] starting: file={__file__}, here={HERE}")
    print(f"[server] templates dir: {os.path.join(HERE, 'templates')} | static dir: {os.path.join(HERE, 'static')}")
    # Development server only. On Raspberry Pi, run via python server.py or use gunicorn if preferred.
    app.run(host='0.0.0.0', port=5000, debug=True)
