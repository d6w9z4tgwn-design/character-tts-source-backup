"""Character configuration loading and validation."""

import json
from pathlib import Path


REQUIRED_FIELDS = {
    'name', 'personality', 'first_person', 'style', 'ending', 'engine', 'style_id', 'speed'
}


def load_characters(path):
    """Load character presets and reject incomplete or unsupported entries early."""
    try:
        characters = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'キャラクター設定を読み込めません: {exc}') from exc
    if not isinstance(characters, dict) or not characters:
        raise ValueError('キャラクター設定は空でないJSONオブジェクトにしてください')
    for key, character in characters.items():
        missing = REQUIRED_FIELDS - character.keys()
        if missing:
            raise ValueError(f'キャラクター {key} に必須項目がありません: {", ".join(sorted(missing))}')
        if character['engine'] not in {'voicevox', 'coeiroink'}:
            raise ValueError(f'キャラクター {key} のengineが未対応です: {character["engine"]}')
        if character['engine'] == 'coeiroink' and not character.get('speaker_uuid'):
            raise ValueError(f'キャラクター {key} にはspeaker_uuidが必要です')
        if not isinstance(character['style_id'], int):
            raise ValueError(f'キャラクター {key} のstyle_idは整数にしてください')
        if not isinstance(character['speed'], (int, float)) or character['speed'] <= 0:
            raise ValueError(f'キャラクター {key} のspeedは正の数にしてください')
    return characters


def describe_characters(characters):
    """Return concise rows for CLI display."""
    return [
        (key, item['name'], item['engine'], item['style_id'])
        for key, item in characters.items()
    ]
