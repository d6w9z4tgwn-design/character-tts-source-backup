import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from character_tts.config import describe_characters, load_characters
from character_tts.rewrite import adjust_text
from character_tts.generate import generate_trivia
from character_tts.script import load_script
from character_tts.tts import synthesize
from character_tts.playback import play
from character_tts.remote import RemoteController, create_server

ROOT = Path(__file__).resolve().parent


def load_env():
    path = ROOT / '.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main():
    load_env()
    characters = load_characters(ROOT / 'config/characters.json')
    parser = argparse.ArgumentParser(description='Groqでキャラクター口調に変換・生成し、TTSで読み上げる')
    parser.add_argument('--character', choices=characters, default='zundamon')
    parser.add_argument('--strength', type=int, choices=range(101), metavar='0-100', default=50)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--text')
    group.add_argument('--file', type=Path, help='UTF-8の文字起こしテキスト')
    group.add_argument('--script', type=Path, help='複数キャラクター用TSV台本')
    group.add_argument('--generate-trivia', action='store_true', help='Groqで雑学原稿を生成する')
    parser.add_argument('--repeat', type=int, default=1, help='雑学生成回数（0で停止するまで繰り返す）')
    parser.add_argument('--interval', type=float, default=10, help='繰り返し生成の間隔（秒）')
    parser.add_argument('--skip-ai', action='store_true', help='Groqを使わずTTSだけテスト')
    parser.add_argument('--text-only', action='store_true', help='文章整形のみ')
    parser.add_argument('--no-play', action='store_true', help='WAV保存のみ')
    parser.add_argument('--output', type=Path, default=ROOT / 'output/voice.wav')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'output/script', help='台本モードの出力先')
    parser.add_argument('--list-characters', action='store_true', help='利用可能なキャラクターを表示')
    parser.add_argument('--dry-run', action='store_true', help='外部APIを呼ばず、実行内容だけを表示')
    parser.add_argument('--remote-control', action='store_true', help='スマホ操作用のローカルWeb画面を起動する')
    parser.add_argument('--remote-port', type=int, default=8765, help='スマホ操作画面のローカルポート')
    args = parser.parse_args()
    try:
        if args.list_characters:
            for key, name, engine, style_id in describe_characters(characters):
                print(f'{key:12} {name:12} {engine:10} style_id={style_id}')
            return
        if args.remote_control:
            run_remote_control(args, characters)
            return
        if args.script:
            run_script(args, characters)
            return
        if args.generate_trivia:
            run_trivia(args, characters)
            return
        text = args.text if args.text is not None else (args.file.read_text(encoding='utf-8') if args.file else input('文字起こし結果: '))
        if not text.strip():
            parser.error('テキストが空です')
        character = characters[args.character]
        if args.dry_run:
            print(f'dry-run: character={args.character}, engine={character["engine"]}, skip_ai={args.skip_ai}')
            print('入力:', text)
            return
        result = text if args.skip_ai else adjust_text(text, character, args.strength)
        print('整形結果:', result)
        if args.text_only:
            return
        audio = synthesize(result, character)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(audio)
        print('WAV:', args.output)
        if not args.no_play:
            play(args.output.resolve())
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        parser.exit(1, f'エラー: {exc}\n')


def run_trivia(args, characters):
    if args.repeat < 0:
        raise ValueError('--repeat は0以上です')
    if args.interval < 0:
        raise ValueError('--interval は0以上です')
    character = characters[args.character]
    if args.dry_run:
        print(f'dry-run: {args.character} で雑学を生成します（外部APIは呼びません）')
        return
    history = []
    count = 0
    while args.repeat == 0 or count < args.repeat:
        result = generate_trivia(character, history)
        count += 1
        print(f'\n--- 雑学 #{count} ---')
        print(result, flush=True)
        history.append(result[:150])
        if not args.text_only:
            output = args.output if args.repeat == 1 else args.output.with_name(f'{args.output.stem}_{count:03d}{args.output.suffix}')
            audio = synthesize(result, character)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(audio)
            print('WAV:', output)
            if not args.no_play:
                play(output.resolve())
        if args.repeat == 0 or count < args.repeat:
            time.sleep(args.interval)


def run_remote_control(args, characters):
    if not 1 <= args.remote_port <= 65535:
        raise ValueError('--remote-port は1〜65535です')
    controller = RemoteController(characters, ROOT / 'output' / 'remote')
    server = create_server(controller, port=args.remote_port)
    print(f'操作画面: http://127.0.0.1:{args.remote_port}/')
    print(f'Tailscale公開: tailscale serve --bg {args.remote_port}')
    print('Ctrl+Cで終了します。')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n終了します。')
    finally:
        controller.stop()
        server.server_close()


def run_script(args, characters):
    lines = load_script(args.script, characters)
    if args.dry_run:
        print(f'dry-run: {len(lines)} 行の台本を処理します（外部APIは呼びません）')
        for line in lines:
            print(f'{line.line_number}: {line.character}: {line.text}')
        return
    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        'source': str(args.script),
        'created_at': datetime.now(timezone.utc).isoformat(),
        'skip_ai': args.skip_ai,
        'strength': args.strength,
        'items': [],
    }
    for index, line in enumerate(lines, start=1):
        character = characters[line.character]
        result = line.text if args.skip_ai else adjust_text(line.text, character, args.strength)
        print(f'[{index}/{len(lines)}] {character["name"]}: {result}')
        item = {'line': line.line_number, 'character': line.character, 'source_text': line.text, 'text': result}
        if not args.text_only:
            path = args.output_dir / f'{index:03d}_{line.character}.wav'
            path.write_bytes(synthesize(result, character))
            item['audio'] = str(path)
            if not args.no_play:
                play(path.resolve())
        manifest['items'].append(item)
    manifest_path = args.output_dir / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('manifest:', manifest_path)


if __name__ == '__main__':
    main()
