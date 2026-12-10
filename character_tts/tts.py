import os
from urllib.parse import urlencode
from .api import request, get_json


def synthesize(text, character):
    engine = character['engine']
    style_id = character['style_id']
    speed = character.get('speed', 1.0)
    if engine == 'voicevox':
        url = os.getenv('VOICEVOX_URL', 'http://127.0.0.1:50021').rstrip('/')
        query = get_json(f'{url}/audio_query?' + urlencode({'text':text,'speaker':style_id}), {})
        query['speedScale'] = speed
        audio = request(f'{url}/synthesis?' + urlencode({'speaker':style_id}), query, timeout=120)
    elif engine == 'coeiroink':
        url = os.getenv('COEIROINK_URL', 'http://127.0.0.1:50032').rstrip('/')
        audio = request(f'{url}/v1/synthesis', {
            'speakerUuid':character['speaker_uuid'], 'styleId':style_id, 'text':text,
            'speedScale':speed, 'volumeScale':1.0, 'pitchScale':0.0, 'intonationScale':1.0,
            'prePhonemeLength':0.1, 'postPhonemeLength':0.1, 'outputSamplingRate':44100,
            'sampledIntervalValue':0, 'adjustedF0':[], 'processingAlgorithm':'coeiroink',
            'prosodyDetail':[]
        }, timeout=120)
    else:
        raise ValueError(f'未対応のTTSエンジン: {engine}')
    if audio[:4] != b'RIFF' or audio[8:12] != b'WAVE':
        raise RuntimeError('TTSから有効なWAVデータが返りませんでした')
    return audio
