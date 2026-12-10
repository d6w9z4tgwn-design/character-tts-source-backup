# Character TTS

文字起こし済みのテキストを、キャラクターの口調に整え、VOICEVOX / COEIROINK v2でWAVにします。

- 単文、テキストファイル、複数キャラクターの台本に対応
- Groqによる文章整形を任意で利用（`--skip-ai`なら使わない）
- Groqによる雑学原稿の生成とキャラクター音声化
- WAVの保存・ローカル再生、台本処理のmanifest出力
- キャラクター設定の起動時検証と、外部APIを使わない`--dry-run`

音声認識そのものやリアルタイム処理は対象外です。

## 準備

- Python 3.10以上（追加パッケージ不要）
- [Groq APIキー](https://console.groq.com/keys)（無料枠の制限あり）
- [VOICEVOX](https://voicevox.hiroshiba.jp/) または [COEIROINK](https://coeiroink.com/) を起動

macOS/Linux:

```bash
cp .env.example .env
```

Windows PowerShell: `Copy-Item .env.example .env`

`.env` の `GROQ_API_KEY=` にキーを設定。キーはGit等に公開しない。

## 実行

```bash
python3 main.py --text "えっと今日はPythonで画像処理をしました"
python3 main.py --character metan --file examples/transcript.txt
python3 main.py --character tsukuyomi --strength 80 --file examples/transcript.txt
```

Windowsでは `python3` の代わりに `py` または `python` を利用可能。

- `--strength 0` は原文重視、100は口調強め。意味保持を優先する。
- `--text-only` で文章整形のみ、`--skip-ai` でGroqを使わずTTSだけ試せる。
- `--no-play` で保存のみ。出力先は `--output path.wav` で指定。
- `--list-characters` で登録済みキャラクターを表示できる。
- `--dry-run` は外部APIを呼ばず、処理対象だけを確認する。
- `config/characters.json` で性格、語尾、TTSスタイル、速度等を編集できる。初期設定の口調は独自の例で、公式設定の完全再現ではない。
- VOICEVOXの話者IDは `http://127.0.0.1:50021/speakers`、COEIROINKのUUID・スタイルIDは `http://127.0.0.1:50032/v1/speakers` で確認。
- 再生はmacOS afplay、Windows winsound、Linux paplay/aplay/ffplay を使用。Linuxでは別途再生コマンドが必要な場合がある。

## 雑学原稿を生成して読み上げる

Groqに雑学原稿を生成させ、指定キャラクターの声で読み上げます。生成済みの本文だけを確認したい場合は`--text-only`を付けます。

```bash
# ずんだもんで雑学を1本生成し、音声化する
python3 main.py --generate-trivia

# 四国めたんで3本生成。重複を避けるため直近30件を会話内で参照する
python3 main.py --generate-trivia --character metan --repeat 3 --no-play

# 停止するまで10秒間隔で生成する（Ctrl+Cで終了）
python3 main.py --generate-trivia --repeat 0 --interval 10 --no-play
```

複数本を音声化する場合は、`output/voice_001.wav`のように連番で保存します。生成内容は事実確認が必要な場合があります。

## スマホから開始・停止する（Tailscale）

PC上で操作画面を起動します。Web画面は初期状態ではPC自身からしか接続できません。

```bash
python3 main.py --remote-control
```

別のターミナルで、同じtailnet内の端末だけに公開します。

```bash
tailscale serve --bg 8765
```

表示された`https://<PC名>.<tailnet名>.ts.net/`をスマホで開くと、キャラクター選択、連続再生の開始、停止、生成内容と状態の確認ができます。WAVはPCではなくスマホのブラウザで再生されます。停止は生成ループとスマホ上の再生を止めます。外部公開用の`tailscale funnel`は使わないでください。

### スマホ画面にキャラクターの絵を追加する

連続再生では、セリフの内容に合わせて通常・笑顔・驚きの表情を自動で切り替えます。笑顔は `expressions/smile-closed.png` と `expressions/smile-open.png`、驚きは `expressions/surprised-closed.png` と `expressions/surprised-open.png` をキャラクターの画像フォルダに置きます。差分がない表情では通常顔を使います。

`assets/remote/characters/<キャラクターID>/` にPNGを置きます。リリンちゃんの場合は次の構成です。

```text
assets/remote/characters/lilin/
├── idle.png
├── talk-01.png
├── talk-02.png
└── talk-03.png
```

`idle.png` は口を閉じた待機絵です。読み上げ中は `talk-*.png` をファイル名順に約160ミリ秒ごとに切り替えます。読み上げ用が1枚なら待機絵と交互に表示し、待機絵だけなら静止画になります。すべて同じキャンバスサイズで、顔の位置を揃えた透過PNGにすると、切り替え時のズレを抑えられます。画像を置いたらスマホのページを再読み込みしてください。

## キャラクター一覧

```bash
python3 main.py --list-characters
```

現在のプリセットは、ずんだもん、四国めたん、つくよみちゃん、春日部つむぎ、リリンちゃんです。新しい話者を追加する場合は、`config/characters.json`へエンジン・スタイルID（COEIROINKはUUIDも）を設定してください。

## 複数キャラクターの台本

`character<TAB>本文`形式のUTF-8 TSVを使うと、行ごとに別のキャラクターでWAVを作れます。コメント行は`#`で始めます。サンプルは`examples/dialogue.tsv`です。

```text
# character<TAB>text
tsumugi	ねえ、今日の夕飯どうしようか。
lilin	20分くらいで作れて、洗い物も少ないものがいいんじゃない？
```

実行例:

```bash
# APIを使わず、台本だけ確認
python3 main.py --script examples/dialogue.tsv --dry-run

# 原文をそのまま音声化して、output/script/へ保存
python3 main.py --script examples/dialogue.tsv --skip-ai --no-play

# Groqで台詞を整形して音声化
python3 main.py --script examples/dialogue.tsv --strength 50 --no-play
```

台本モードは`output/script/`に連番WAVと`manifest.json`を作ります。manifestには元の台詞、整形後の台詞、出力先を記録します。

## 他の文字起こしコードから使う

```python
import json
from pathlib import Path
from character_tts.rewrite import adjust_text
from character_tts.tts import synthesize
from character_tts.playback import play
from main import load_env

load_env()
characters = json.loads(Path('config/characters.json').read_text(encoding='utf-8'))
character = characters['zundamon']
transcript = '文字起こし済みの文章'
result = adjust_text(transcript, character, strength=50)
path = Path('output/voice.wav')
path.parent.mkdir(exist_ok=True)
path.write_bytes(synthesize(result, character))
play(path.resolve())
```

## テスト

```bash
python3 -m unittest discover -s tests -v
```

モックによるAPI呼び出し・設定・エラー処理のテスト。実際のGroq通信や音声合成・再生は別途環境で確認する。

## 注意点

通常実行時、文字起こしはGroqに送信される。機密情報を送信しないこと。`--skip-ai`または`--dry-run`はGroqを使わない。生成AIによる誤修正・情報変化の可能性があるため、重要な原稿は確認する。キャラクター・音声の利用規約とクレジット表記を確認する。

API資料: [Groq](https://console.groq.com/docs/api-reference) / [VOICEVOX](https://github.com/VOICEVOX/voicevox_engine) / [COEIROINK v2](https://coeiroink.com/help/031)

