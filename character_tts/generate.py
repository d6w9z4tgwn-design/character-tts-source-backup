"""Groq を使った読み上げ原稿の生成。"""
import os
import re

from .api import get_json


EXPRESSIONS = ('normal', 'smile', 'surprised')


def build_trivia_prompt(character, *, expressive=False):
    format_rule = (
        "原稿を3〜5行の短いセリフに分け、各行を「[normal]本文」「[smile]本文」「[surprised]本文」の"
        "いずれかの形式にしてください。落ち着いた説明はnormal、楽しげな台詞はsmile、"
        "意外な事実を強調する台詞はsurprisedです。内容に合うものだけを使い、本文は日本語にしてください。"
        if expressive else "出力は日本語本文だけにしてください。見出し、引用符、Markdown、前置きは不要です。"
    )
    speaking_rule = (
        "話者が友達に面白い発見を教える、一人語りのセリフです。"
        "最初の行は具体的な物や出来事から始め、意外な事実を1つだけ話してください。確かな理由があれば一言で伝えてください。"
        "各行は一息で話せる長さの短いセリフにし、全体は150字くらいまでにしてください。"
        "聞き手に向かって話す言葉を使い、説明書のような言い回し、堅い用語、気取ったたとえ、同じ結論の繰り返しは避けてください。"
        "自分の名前や「私は知っています」などの前置き、「今日は〜について話します」といった予告、結論の繰り返しは入れないでください。"
        "話し方の例（話題は流用しないでください）"
        "[normal] 雨が降り始めたとき、土のにおいがすることあるよね。\n"
        "[surprised] あれ、雨そのもののにおいじゃないんだ。\n"
        "[normal] 雨粒が地面ではじけると、土にあるにおいの成分が空気に広がるんだよ。"
        if expressive else ""
    )
    role = "キャラクター本人として、目の前の一人に雑学を話してください。" if expressive else "あなたは雑学を教える日本語の解説者です。"
    ending_rule = (
        "話し方の特徴は、自然に使える場所にだけ入れてください。普段の会話で言わない語尾や、語尾の重ね付けは禁止です。"
        if expressive else f"語尾: {character['ending']}\n語尾を不自然に連発しないでください。"
    )
    return f'''{role}
科学、数学、歴史、生物、宇宙、技術などから、面白く正確な雑学を1つ選び、
読み上げ用に分かりやすく説明してください。不確かな情報は断定しないでください。
{format_rule}
{speaking_rule}
話者として次のキャラクターの口調を自然に反映してください。
名前: {character['name']}
性格: {character['personality']}
一人称: {character['first_person']}
話し方: {character['style']}
{ending_rule}'''


def generate_trivia(character, history=(), *, expressive=False):
    key = os.getenv('GROQ_API_KEY')
    if not key:
        raise RuntimeError('GROQ_API_KEY を .env または環境変数に設定してください')
    model = os.getenv('GROQ_MODEL', 'openai/gpt-oss-20b')
    recent = '\n'.join(history[-30:]) or '（まだありません）'
    body = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': build_trivia_prompt(character, expressive=expressive)},
            {'role': 'user', 'content': f'過去の雑学:\n{recent}\nこれらと異なる話題を1つ選び、指定の形式で原稿を書いてください。'},
        ],
        'temperature': 0.7,
        'max_completion_tokens': 1200 if expressive else 400,
    }
    if model.startswith('openai/gpt-oss-'):
        body['reasoning_effort'] = 'low'
    response = get_json('https://api.groq.com/openai/v1/chat/completions', body,
                        headers={'Authorization': f'Bearer {key}'}, timeout=60)
    choice = response['choices'][0]
    if choice.get('finish_reason') != 'stop':
        raise RuntimeError('Groqの出力が正常に終了しませんでした')
    result = (choice['message'].get('content') or '').strip()
    if not result:
        raise RuntimeError('Groqの生成結果が空です')
    return result


def generate_trivia_segments(character, history=()):
    raw = generate_trivia(character, history, expressive=True)
    segments = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith('```'):
            continue
        match = re.fullmatch(r'\[([a-z]+)\]\s*(.*)', line)
        expression, text = match.groups() if match else ('normal', line)
        if text:
            segments.append((expression if expression in EXPRESSIONS else 'normal', text))
    if not segments:
        raise RuntimeError('Groqの読み上げ原稿が空です')
    return segments
