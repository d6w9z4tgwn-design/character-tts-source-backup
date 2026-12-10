"""Tailscale Serve の背後で使う、ローカル専用の操作画面。"""
import json
import base64
from io import BytesIO
import os
import threading
import time
import wave
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .generate import EXPRESSIONS, generate_trivia_segments
from .api import get_json
from .tts import synthesize


PAGE = '''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Character TTS</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#141b32;color:#f8f5ed;font:16px system-ui,sans-serif}
main{max-width:52rem;margin:auto;min-height:100svh;display:grid;grid-template-rows:auto 1fr auto}
header{position:relative;z-index:1;display:flex;align-items:center;justify-content:space-between;padding:.75rem 1rem}
h1{font-size:1rem;margin:0}
button,summary,select,input{font:inherit}
button,summary{cursor:pointer}
button:disabled{opacity:.5;cursor:default}
.settings>summary{padding:.65rem .8rem;border-radius:.75rem;background:#293451}
.settings-panel{position:absolute;right:1rem;top:100%;width:min(21rem,calc(100% - 2rem));padding:1rem;background:#202b45;border:1px solid #45516d;border-radius:1rem;box-shadow:0 12px 28px #0006}
.settings-panel label{display:grid;gap:.35rem;margin-bottom:1rem}
.settings-panel :is(select,input){width:100%;min-height:2.75rem;padding:.45rem;border-radius:.5rem}
.settings-panel a{color:#c8ddff}
.scene{position:relative;min-height:26rem;display:grid;grid-template-rows:1fr auto;overflow:hidden;background:radial-gradient(ellipse at 50% 40%,#4a526d,#202842 72%)}
.stage{min-height:18rem;position:relative}
.stage img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;object-position:center bottom;filter:drop-shadow(0 .4rem .8rem #10142399)}
.subtitle{margin:0;min-height:6.5rem;display:grid;place-items:center;padding:.65rem 1.1rem;text-align:center;overflow-wrap:anywhere;font-size:clamp(1.05rem,4.7vw,1.4rem);line-height:1.55;background:#131a2b}
.controls{padding:.65rem 1rem max(.8rem,env(safe-area-inset-bottom));display:grid;gap:.45rem}
.buttons{display:grid;grid-template-columns:2fr 1fr;gap:.6rem}
.buttons button{padding:.7rem;border:0;border-radius:.75rem;font-weight:650}
#play{background:#f6dc9d;color:#221b10}
#stop{background:#313d5b;color:#fff}
#state{margin:0;min-height:1.4em;text-align:center;color:#e0e4ef;font-size:.875rem;overflow-wrap:anywhere}
</style>
<main>
<header><h1>Character TTS</h1>
<details class="settings" id="settings"><summary>設定</summary><div class="settings-panel">
<label>キャラクター <select id="character" disabled></select></label>
<label>次の話までの待ち時間（秒） <input id="interval" type="number" min="0" value="10"></label>
<details><summary>つくよみちゃんについて</summary>
<p>このアプリでは、フリー素材キャラクター「つくよみちゃん」（© Rei Yumesaki）を使用しています。</p>
<ul>
<li><a href="https://tyc.rei-yumesaki.net/">つくよみちゃん公式サイト</a></li>
<li>イラスト素材：<a href="https://tyc.rei-yumesaki.net/material/illust/">花兎*様</a></li>
<li>音声合成ソフト：つくよみちゃん@COEIROINK</li>
</ul></details>
</div></details></header>
<section class="scene" aria-label="キャラクターと字幕">
<div class="stage" id="stage" aria-hidden="true"></div><p class="subtitle" id="subtitle"></p>
</section>
<div class="controls">
<div class="buttons"><button id="play" disabled>連続再生を開始</button><button id="stop" disabled>停止</button></div>
<p id="state" role="status">読み込み中…</p>
<audio id="audio" preload="auto"></audio>
</div></main>
<script>
const character = document.querySelector('#character');
const player = document.querySelector('#audio');
const stage = document.querySelector('#stage');
const intervalInput = document.querySelector('#interval');
const subtitle = document.querySelector('#subtitle');
const playButton = document.querySelector('#play');
const stopButton = document.querySelector('#stop');
const stateLabel = document.querySelector('#state');
let remoteState;
let updating = false;
let polling = false;
let playbackBlocked = false;
let errorMessage = '';
let audioId;
let characters = [];
let portraitKey;
let portraits = {};
let cues = [];
let displayed;
let playing = false;

function showPortrait() {
    const time = player.currentTime;
    const active = playing && !player.paused && !player.ended;
    const cue = active && cues.find(item => time >= item.start && time < item.end);
    const line = cue?.text || '';
    if (subtitle.textContent !== line) subtitle.textContent = line;
    const normal = portraits.normal || [];
    const frames = (cue && portraits[cue.expression]) || normal;
    const tick = Math.floor((time - (cue ? cue.start : 0)) / 0.16);
    const index = !active || frames.length < 2 ? 0 :
        frames.length === 2 ? tick % 2 : 1 + tick % (frames.length - 1);
    const image = [frames[index], frames[0], normal[0]].find(
        candidate => candidate?.complete && candidate.naturalWidth
    );
    if (image === displayed) return;
    if (displayed) displayed.hidden = true;
    if (image) image.hidden = false;
    displayed = image;
}

function loadPortrait() {
    const selected = characters.find(item => item.key === character.value);
    if (!selected || portraitKey === selected.key) return;
    portraitKey = selected.key;
    portraits = Object.fromEntries(Object.entries({
        normal: selected.frames, ...selected.expressions
    }).map(([expression, frames]) => [expression, frames.map(src => {
        const image = new Image();
        image.alt = '';
        image.hidden = true;
        image.addEventListener('load', showPortrait);
        image.src = src;
        return image;
    })]));
    displayed = undefined;
    stage.replaceChildren(...Object.values(portraits).flat());
    showPortrait();
}

player.addEventListener('playing', () => {
    playing = true;
    playbackBlocked = false;
    showPortrait();
    renderControls();
});
for (const event of ['pause', 'ended', 'waiting', 'emptied', 'error']) {
    player.addEventListener(event, () => {
        playing = false;
        showPortrait();
        renderControls();
    });
}
player.addEventListener('seeked', showPortrait);
setInterval(showPortrait, 40);

function renderControls() {
    const running = Boolean(remoteState?.running);
    character.disabled = !remoteState || running || updating;
    intervalInput.disabled = running || updating;
    playButton.disabled = !remoteState || updating || (running && !playbackBlocked);
    playButton.textContent = playbackBlocked && running ? '音声を再生' : '連続再生を開始';
    stopButton.disabled = !running || updating;
    stateLabel.textContent = errorMessage || remoteState?.error || (playbackBlocked && running
        ? '「音声を再生」を押してください'
        : remoteState?.state === 'スマホで再生中'
            ? playing ? '再生中' : player.ended ? '次の話を待っています' : '音声を読み込み中…'
            : remoteState?.state || '読み込み中…');
}

async function playAudio() {
    const source = player.src;
    try {
        await player.play();
    } catch {
        if (player.src === source && remoteState?.running && !updating) {
            playbackBlocked = true;
            renderControls();
        }
    }
}

function applyStatus(state) {
    remoteState = state;
    const previous = character.value;
    if (!characters.length) {
        characters = state.characters;
        character.replaceChildren(...characters.map(item => new Option(item.name, item.key)));
    }
    character.value = (state.running && state.character) || previous || characters[0]?.key;
    loadPortrait();
    if (state.running && state.audio_id && state.audio_id !== audioId) {
        playing = false;
        playbackBlocked = false;
        cues = state.cues;
        audioId = state.audio_id;
        player.src = '/api/audio?v=' + audioId;
        playAudio();
    }
    if (!state.running) {
        playbackBlocked = false;
        player.pause();
    }
    renderControls();
}

async function command(path, body) {
    updating = true;
    errorMessage = '';
    renderControls();
    try {
        const response = await fetch(path, {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
        const state = await response.json();
        if (!response.ok) throw new Error(state.error || '操作できませんでした');
        applyStatus(state);
    } catch (error) {
        errorMessage = error.message;
    } finally {
        updating = false;
        renderControls();
    }
}

character.addEventListener('change', loadPortrait);
playButton.addEventListener('click', () => {
    if (remoteState.running) {
        playAudio();
    } else {
        document.querySelector('#settings').open = false;
        command('/api/start', {character: character.value, interval: Number(intervalInput.value)});
    }
});
stopButton.addEventListener('click', () => {
    player.pause();
    if (audioId) player.currentTime = 0;
    command('/api/stop', {});
});

async function status() {
    if (polling || updating) return;
    polling = true;
    const previous = remoteState;
    try {
        const response = await fetch('/api/status', {cache: 'no-store'});
        if (!response.ok) throw new Error();
        const state = await response.json();
        if (!updating && previous === remoteState) {
            errorMessage = '';
            applyStatus(state);
        }
    } catch {
        if (!updating && previous === remoteState) {
            errorMessage = 'サーバーに接続できません。再接続しています…';
            renderControls();
        }
    } finally {
        polling = false;
    }
}
status();
setInterval(status, 1000);
</script></html>'''


class RemoteController:
    def __init__(self, characters, output_dir):
        self.characters = characters
        self.output_dir = Path(output_dir)
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.data = {'state': '停止中', 'character': None, 'text': '', 'error': None, 'audio_id': None}
        self.data['cues'] = []
        self.audio_path = None
        self.asset_dir = Path(__file__).resolve().parents[1] / 'assets' / 'remote'
        self.portrait_cache = {}

    def status(self):
        with self.lock:
            data = dict(self.data)
            data['running'] = self.thread is not None and self.thread.is_alive() and not self.stop_event.is_set()
        data['characters'] = [
            {
                'key': key,
                'name': value['name'],
                'frames': [
                    f'/assets/character/{quote(key, safe="")}?frame={index}'
                    for index, _ in enumerate(self.character_frames(key))
                ],
            }
            for key, value in self.characters.items()
        ]
        for entry in data['characters']:
            key = entry['key']
            base = f'/assets/character/{quote(key, safe="")}'
            expressions = {
                name: [f'{base}?expression={name}&frame=0', f'{base}?expression={name}&frame=1']
                for name in EXPRESSIONS[1:] if self.expression_frames(key, name)
            }
            if expressions:
                entry['expressions'] = expressions
        return data

    def latest_audio(self, audio_id=None):
        with self.lock:
            if audio_id is None or audio_id == self.data['audio_id']:
                return self.audio_path

    def character_frames(self, key):
        custom = self.asset_dir / 'characters' / key
        idle = custom / 'idle.png'
        talking = sorted(path for path in custom.glob('talk-*.png') if path.is_file())
        if idle.is_file():
            return [idle, *talking]

        third_party = self.asset_dir / 'third_party'
        legacy = third_party / key
        closed = legacy / f'{key}-mouth-closed.png'
        opened = legacy / f'{key}-mouth-open.png'
        if closed.is_file() and opened.is_file():
            return [closed, opened]
        for path in (
            third_party / f'official-{key}' / f'{key}-default.png',
            closed,
            legacy / f'{key}-default.png',
            self.asset_dir / 'original' / 'narrator-mouth-closed.png',
        ):
            if path.is_file():
                return [path]
        return [None]

    def expression_frames(self, key, expression):
        folder = self.asset_dir / 'characters' / key / 'expressions'
        paths = [folder / f'{expression}-{mouth}.png' for mouth in ('closed', 'open')]
        return paths if all(path.is_file() for path in paths) else []

    def voicevox_portrait(self, key):
        if key in self.portrait_cache:
            return self.portrait_cache[key]
        character = self.characters[key]
        if character['engine'] != 'voicevox':
            return None
        url = os.getenv('VOICEVOX_URL', 'http://127.0.0.1:50021').rstrip('/')
        try:
            speakers = get_json(f'{url}/speakers')
            speaker = next(item for item in speakers if item['name'] == character['name'])
            info = get_json(f'{url}/speaker_info?speaker_uuid={speaker["speaker_uuid"]}')
            image = base64.b64decode(info['portrait'])
            self.portrait_cache[key] = image
            return image
        except (KeyError, StopIteration, ValueError, RuntimeError):
            return None

    def start(self, character, interval=10):
        if character not in self.characters:
            raise ValueError('不明なキャラクターです')
        if interval < 0:
            raise ValueError('間隔は0以上です')
        with self.lock:
            self.stop_event.set()
            self.stop_event = threading.Event()
            self.audio_path = None
            self.data.update(state='開始準備中', character=character, text='', error=None,
                             audio_id=None, cues=[])
            self.thread = threading.Thread(target=self._run, args=(character, interval, self.stop_event), daemon=True)
            self.thread.start()

    def stop(self):
        with self.lock:
            self.stop_event.set()
            self.data['state'] = '停止中'

    def _run(self, character_key, interval, stop_event):
        history = []
        number = 0
        character = self.characters[character_key]
        try:
            while True:
                with self.lock:
                    if stop_event.is_set():
                        break
                    self.data['state'] = '文章を生成中'
                segments = generate_trivia_segments(character, history)
                text = '\n'.join(line for _, line in segments)
                history.append(text[:150].replace('\n', ' '))
                with self.lock:
                    if stop_event.is_set():
                        break
                    self.data.update(state='音声を合成中', text=text)
                result = BytesIO()
                cues = []
                frame_count = 0
                audio_format = None
                with wave.open(result, 'wb') as output:
                    for expression, line in segments:
                        if stop_event.is_set():
                            break
                        with wave.open(BytesIO(synthesize(line, character)), 'rb') as segment:
                            params = (segment.getnchannels(), segment.getsampwidth(), segment.getframerate())
                            if audio_format is None:
                                audio_format = params
                                output.setparams(segment.getparams())
                            if audio_format != params:
                                raise RuntimeError('セリフごとのWAV形式が一致しません')
                            start = frame_count / params[2]
                            pcm = segment.readframes(segment.getnframes())
                            output.writeframesraw(pcm)
                            frame_count += len(pcm) // (params[0] * params[1])
                            cues.append({'start': start, 'end': frame_count / params[2],
                                         'expression': expression, 'text': line})
                    if audio_format is None:
                        return
                with self.lock:
                    if stop_event.is_set():
                        break
                    number += 1
                    audio_id = str(time.time_ns())
                    self.output_dir.mkdir(parents=True, exist_ok=True)
                    path = self.output_dir / f'{datetime.now():%Y%m%d_%H%M%S}_{audio_id}_{number:03d}_{character_key}.wav'
                    path.write_bytes(result.getvalue())
                    self.audio_path = path
                    self.data.update(state='スマホで再生中', audio_id=audio_id, cues=cues)
                if stop_event.wait(cues[-1]['end'] + interval):
                    break
        except Exception as exc:
            with self.lock:
                if not stop_event.is_set():
                    self.data.update(state='エラー', error=str(exc))


def create_server(controller, host='127.0.0.1', port=8765):
    class Handler(BaseHTTPRequestHandler):
        def _json(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

        def do_GET(self):
            request = urlsplit(self.path)
            if request.path == '/api/status':
                self._json(200, controller.status()); return
            if request.path == '/api/audio':
                path = controller.latest_audio(parse_qs(request.query).get('v', [None])[0])
                if not path or not path.is_file():
                    self.send_error(404, '音声はまだ生成されていません'); return
                body = path.read_bytes()
                self.send_response(200); self.send_header('Content-Type', 'audio/wav'); self.send_header('Content-Length', str(len(body))); self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body); return
            if request.path == '/assets/background':
                path = controller.asset_dir / 'backgrounds' / 'night-study.png'
                if not path.is_file():
                    self.send_error(404); return
                body = path.read_bytes()
                self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
            if request.path.startswith('/assets/character/'):
                key = unquote(request.path.rsplit('/', 1)[-1])
                if key not in controller.characters:
                    self.send_error(404); return
                query = parse_qs(request.query)
                expression = query.get('expression', ['normal'])[0]
                if expression not in EXPRESSIONS:
                    self.send_error(404); return
                frames = (controller.character_frames(key) if expression == 'normal'
                          else controller.expression_frames(key, expression))
                default_index = min(1, len(frames) - 1) if query.get('mouth') == ['open'] else 0
                try:
                    index = int(query.get('frame', [default_index])[0])
                    if not 0 <= index < len(frames):
                        raise IndexError
                    path = frames[index]
                except (ValueError, IndexError):
                    self.send_error(404); return
                body = path.read_bytes() if path else controller.voicevox_portrait(key)
                if not body:
                    self.send_error(404); return
                self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
            if self.path == '/':
                body = PAGE.encode('utf-8')
                self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
            self.send_error(404)

        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
                data = json.loads(self.rfile.read(length) or b'{}')
                if self.path == '/api/start':
                    controller.start(data.get('character', 'zundamon'), float(data.get('interval', 10)))
                elif self.path == '/api/stop':
                    controller.stop()
                else:
                    self.send_error(404); return
                self._json(200, controller.status())
            except (ValueError, json.JSONDecodeError) as exc:
                self._json(400, {'error': str(exc)})

        def log_message(self, format, *args):
            return
    return ThreadingHTTPServer((host, port), Handler)
