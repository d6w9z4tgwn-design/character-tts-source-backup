import json
import os
import unittest
import wave
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from character_tts.config import describe_characters, load_characters
from character_tts.rewrite import adjust_text, build_prompt
from character_tts.generate import generate_trivia, generate_trivia_segments, build_trivia_prompt
from character_tts.script import load_script
from character_tts.tts import synthesize
from character_tts.remote import RemoteController

CHARACTERS = json.loads((Path(__file__).resolve().parents[1]/'config/characters.json').read_text())
WAV = b'RIFF\x00\x00\x00\x00WAVE'


class PipelineTest(unittest.TestCase):
    def test_prompt(self):
        self.assertIn('なのだ', build_prompt(CHARACTERS['zundamon'], 50))
        self.assertIn('0/100', build_prompt(CHARACTERS['zundamon'], 0))
        with self.assertRaises(ValueError):
            build_prompt(CHARACTERS['zundamon'], 101)

    @patch.dict(os.environ, {'GROQ_API_KEY':'test-key','GROQ_MODEL':'openai/gpt-oss-20b'})
    @patch('character_tts.rewrite.get_json')
    def test_groq(self, api):
        api.return_value = {'choices':[{'finish_reason':'stop','message':{'content':'できたのだ。'}}]}
        self.assertEqual(adjust_text('できた', CHARACTERS['zundamon']), 'できたのだ。')
        self.assertEqual(api.call_args.args[1]['reasoning_effort'], 'low')
        self.assertEqual(api.call_args.args[1]['messages'][1]['content'], 'できた')

    @patch.dict(os.environ, {'GROQ_API_KEY':'test-key','GROQ_MODEL':'openai/gpt-oss-20b'})
    @patch('character_tts.generate.get_json')
    def test_generate_trivia(self, api):
        api.return_value = {'choices':[{'finish_reason':'stop','message':{'content':'タコには心臓が3つあります。'}}]}
        self.assertEqual(generate_trivia(CHARACTERS['zundamon'], ['以前の話']), 'タコには心臓が3つあります。')
        self.assertIn('なのだ', build_trivia_prompt(CHARACTERS['zundamon']))
        self.assertIn('以前の話', api.call_args.args[1]['messages'][1]['content'])

    @patch('character_tts.generate.generate_trivia')
    def test_trivia_expression_tags(self, generate):
        generate.return_value = '[smile]最初。\n[surprised]次。\n説明。'
        self.assertEqual(generate_trivia_segments(CHARACTERS['zundamon']), [
            ('smile', '最初。'), ('surprised', '次。'), ('normal', '説明。'),
        ])

    @patch('character_tts.remote.synthesize')
    @patch('character_tts.remote.generate_trivia_segments')
    def test_remote_expression_timestamps_match_wav(self, generate, synthesize):
        generate.return_value = [('smile', '最初。'), ('surprised', '次。')]
        chunks = []
        for count in (800, 1600):
            buffer = BytesIO()
            with wave.open(buffer, 'wb') as audio:
                audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
                audio.writeframes(bytes(2 * count))
            chunks.append(buffer.getvalue())
        synthesize.side_effect = chunks
        with TemporaryDirectory() as directory:
            controller = RemoteController(CHARACTERS, directory)
            with patch.object(controller.stop_event, 'wait', return_value=True):
                controller._run('zundamon', 2, controller.stop_event)
            state = controller.status()
            self.assertEqual(state['cues'], [
                {'expression': 'smile', 'start': 0, 'end': 0.1, 'text': '最初。'},
                {'expression': 'surprised', 'start': 0.1, 'end': 0.3, 'text': '次。'},
            ])
            self.assertEqual(state['text'], '最初。\n次。')
            self.assertIsNone(controller.latest_audio('old'))
            with wave.open(str(controller.latest_audio(state['audio_id'])), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 2400)

    def test_remote_controller_initial_state(self):
        with TemporaryDirectory() as directory:
            controller = RemoteController(CHARACTERS, Path(directory))
            controller.asset_dir = Path(directory)
            status = controller.status()
            self.assertFalse(status['running'])
            self.assertEqual(status['state'], '停止中')
            self.assertIn(
                {'key': 'zundamon', 'name': 'ずんだもん',
                 'frames': ['/assets/character/zundamon?frame=0']},
                status['characters'],
            )
            with self.assertRaises(ValueError):
                controller.start('unknown')

    def test_remote_character_frames(self):
        with TemporaryDirectory() as directory:
            controller = RemoteController(CHARACTERS, directory)
            controller.asset_dir = Path(directory)
            custom = controller.asset_dir / 'characters' / 'metan'
            custom.mkdir(parents=True)
            for name in ('talk-02.png', 'idle.png', 'talk-01.png', 'extra.png'):
                (custom / name).touch()
            self.assertEqual(
                [path.name for path in controller.character_frames('metan')],
                ['idle.png', 'talk-01.png', 'talk-02.png'],
            )
            legacy = controller.asset_dir / 'third_party' / 'lilin'
            legacy.mkdir(parents=True)
            for name in ('lilin-mouth-open.png', 'lilin-mouth-closed.png'):
                (legacy / name).touch()
            self.assertEqual(
                [path.name for path in controller.character_frames('lilin')],
                ['lilin-mouth-closed.png', 'lilin-mouth-open.png'],
            )

    @patch('character_tts.tts.get_json', return_value={'speedScale':1})
    @patch('character_tts.tts.request', return_value=WAV)
    def test_voicevox(self, api, query):
        self.assertEqual(synthesize('テスト', CHARACTERS['zundamon']), WAV)
        self.assertIn('speaker=3', query.call_args.args[0])
        self.assertEqual(api.call_args.args[1]['speedScale'], 1.1)

    @patch('character_tts.tts.request', return_value=WAV)
    def test_coeiroink(self, api):
        self.assertEqual(synthesize('テスト', CHARACTERS['tsukuyomi']), WAV)
        self.assertIn('/v1/synthesis', api.call_args.args[0])
        self.assertEqual(api.call_args.args[1]['styleId'], 0)

    @patch('character_tts.tts.request', return_value=b'not a wav')
    def test_invalid_audio(self, api):
        with self.assertRaises(RuntimeError):
            synthesize('テスト', CHARACTERS['tsukuyomi'])

    def test_character_config(self):
        self.assertEqual(load_characters(Path(__file__).resolve().parents[1] / 'config/characters.json'), CHARACTERS)
        self.assertIn(('tsumugi', '春日部つむぎ', 'voicevox', 8), describe_characters(CHARACTERS))
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'characters.json'
            path.write_text('{"bad": {}}', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_characters(path)

    def test_script(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'dialogue.tsv'
            path.write_text('# comment\ntsumugi\tこんにちは\nlilin\tよろしくね\n', encoding='utf-8')
            lines = load_script(path, CHARACTERS)
            self.assertEqual([(line.character, line.text) for line in lines], [('tsumugi', 'こんにちは'), ('lilin', 'よろしくね')])
            path.write_text('unknown\tこんにちは\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_script(path, CHARACTERS)


if __name__ == '__main__':
    unittest.main()
