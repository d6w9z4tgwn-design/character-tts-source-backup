"""Parser for simple multi-character TSV scripts."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ScriptLine:
    line_number: int
    character: str
    text: str


def load_script(path, characters):
    """Read UTF-8 TSV: ``character<TAB>text``; blank lines and # comments are ignored."""
    try:
        source = Path(path).read_text(encoding='utf-8')
    except OSError as exc:
        raise ValueError(f'台本を読み込めません: {exc}') from exc
    lines = []
    for number, raw in enumerate(source.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if '\t' not in raw:
            raise ValueError(f'台本 {number} 行目: キャラクター名と本文をタブで区切ってください')
        character, text = raw.split('\t', 1)
        character, text = character.strip(), text.strip()
        if character not in characters:
            raise ValueError(f'台本 {number} 行目: 未登録のキャラクターです: {character}')
        if not text:
            raise ValueError(f'台本 {number} 行目: 本文が空です')
        lines.append(ScriptLine(number, character, text))
    if not lines:
        raise ValueError('台本に読み上げ対象の行がありません')
    return lines
