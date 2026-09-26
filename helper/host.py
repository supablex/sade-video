#!/usr/bin/env python3
"""Sade Video: one-shot native messaging host and detached download worker."""
import fcntl
import errno
import shutil
import json
import os
from pathlib import Path
import re
import selectors
import signal
import struct
import subprocess
import sys
import time
import uuid
from urllib.parse import urlparse, parse_qs, urlencode, urljoin

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('SADE_VIDEO_DATA', str(Path.home() / 'Library/Application Support/Sade Video/Data')))
VERSION = '1.8.0'
ACTIVE = ('queued', 'starting', 'downloading', 'merging', 'paused', 'converting', 'verifying')
AUTO_FRAGMENTS = (8, 4, 1)
MAX_RUNNING = 3
# Browser cookies are only written to disk when a request without them fails.
COOKIE_RETRY = ('login', 'forbidden', 'verification', 'expired', 'extractor')
AUDIO_EXTS = ('m4a', 'mp3', 'aac', 'opus', 'ogg', 'oga', 'flac', 'wav', 'weba')

def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    with tmp.open('w') as f:
        os.chmod(tmp, 0o600)
        json.dump(value, f, ensure_ascii=False)
    tmp.replace(path)

def read(path):
    return json.loads(path.read_text())

def ident(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
        raise ValueError('Geçersiz işlem kimliği.')
    return value

def url(value):
    if not isinstance(value, str) or len(value) > 16384:
        raise ValueError('Geçersiz video adresi.')
    p = urlparse(value)
    if p.scheme not in ('https', 'http') or not p.hostname or p.username or p.password:
        raise ValueError('Yalnızca HTTP/HTTPS video adresleri desteklenir.')
    if any(ord(c) < 32 for c in value):
        raise ValueError('Geçersiz adres karakteri.')
    return value

def config():
    return read(ROOT / 'config.json')

def safe_headers(value):
    result = {}
    if not isinstance(value, dict):
        return result
    for k, v in value.items():
        if k.lower() in ('user-agent', 'referer', 'origin') and isinstance(v, str) and len(v) <= 16384 and not any(ord(c) < 32 for c in v):
            result[k.lower()] = v
    return result

def cookie_file(cookies, path):
    """Write browser cookies as a private Netscape cookie jar; invalid entries are skipped."""
    lines = ['# Netscape HTTP Cookie File']
    for c in (cookies if isinstance(cookies, list) else [])[:600]:
        if not isinstance(c, dict):
            continue
        fields = [c.get('name'), c.get('value'), c.get('domain'), c.get('path') or '/']
        if not all(isinstance(x, str) for x in fields) or not fields[0] or not fields[2] or len(fields[1]) > 8192:
            continue
        if any(ch in x for x in fields for ch in '\t\r\n'):
            continue
        name, value, domain, cpath = fields
        host_only = c.get('hostOnly') is True
        domain = domain.lstrip('.') if host_only else '.' + domain.lstrip('.')
        expiry = c.get('expirationDate')
        expiry = int(expiry) if isinstance(expiry, (int, float)) and expiry > 0 else 0
        lines.append('\t'.join([('#HttpOnly_' if c.get('httpOnly') is True else '') + domain,
                                'FALSE' if host_only else 'TRUE', cpath, 'TRUE' if c.get('secure') is True else 'FALSE',
                                str(expiry), name, value]))
    if len(lines) == 1:
        return None
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    return path

class ProbeError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

def failure(stderr):
    err = stderr.lower()
    if 'impersonat' in err or 'tls fingerprint' in err:
        return ProbeError('transport', 'Vimeo için tarayıcı bağlantı bileşeni eksik veya kullanılamıyor. Kur.command dosyasını yeniden çalıştır.')
    if 'oauth' in err and ('400' in err or 'token' in err):
        return ProbeError('vimeo_api', 'Vimeo API bağlantısı başarısız oldu. Video sayfasını yenile ve yeniden dene. Devam ederse hata kodu: vimeo_api.')
    if 'drm' in err:
        return ProbeError('drm', 'Bu video DRM korumalı; indirilemiyor.')
    if '429' in err or 'too many requests' in err:
        return ProbeError('rate_limit', 'Site çok fazla istek nedeniyle bekletiyor (429). Bir süre sonra yeniden dene.')
    if 'fragment' in err and ('not found' in err or 'unable to download' in err):
        return ProbeError('fragment', 'Bir video parçası indirilemedi; eksik video kaydedilmedi. Videoyu yeniden tara ve tekrar dene.')
    if '403' in err or 'forbidden' in err:
        return ProbeError('forbidden', 'Video sunucusu isteği reddetti (403). Bu, oturum açman gerektiği anlamına gelmez; bağlantı süresi veya istek bilgileri farklı olabilir. Sayfayı yenile, videoyu oynat ve tekrar dene.')
    if '404' in err or '410' in err:
        return ProbeError('expired', 'Video adresi bulunamadı veya süresi doldu. Sayfayı yenileyip videoyu yeniden oynat.')
    if 'not a bot' in err or 'cloudflare' in err:
        return ProbeError('verification', 'Site indirme aracına erişim doğrulaması uyguluyor. Tarayıcıda videonun açılması bu denetimin indirme aracına uygulanmayacağı anlamına gelmez.')
    if 'login required' in err or 'sign in' in err or 'authentication required' in err or 'only works when logged-in' in err or '401' in err:
        return ProbeError('login', 'Kaynak indirme aracı için oturum bilgisi istedi. Bu sürüm tarayıcı çerezlerini aktarmaz.')
    if 'requested format is not available' in err:
        return ProbeError('format_changed', 'Seçilen video veya ses seçeneği değişti. Videoyu yeniden tara ve kaliteni tekrar seç.')
    if 'unsupported url' in err:
        return ProbeError('unsupported', 'Sayfa doğrudan çözümlenemedi. Videoyu oynatıp yakalanan video kaynaklarını dene.')
    if 'timed out' in err or 'timeout' in err:
        return ProbeError('timeout', 'Video sunucusu zamanında yanıt vermedi. Yeniden dene.')
    return ProbeError('extractor', 'Video bilgisi çözümlenemedi. Guncelle.command ile indirme motorunu güncelle. Devam ederse video bağlantısını ve bu hata kodunu paylaş: extractor.')

def subtitles(info, tracks=None):
    result = []
    for group, automatic in (('subtitles', False), ('automatic_captions', True)):
        for lang, variants in (info.get(group) or {}).items():
            if lang == 'live_chat' or not variants or not isinstance(lang, str) or len(lang) > 80:
                continue
            # Exact language selection is later escaped as a regex, never as shell code.
            if not re.fullmatch(r'[a-zA-Z0-9_.-]+', lang):
                continue
            name = next((v.get('name') for v in variants if v.get('name')), lang)
            result.append({'lang': lang, 'label': str(name)[:100] + ' (' + lang + ')' + (' · Otomatik' if automatic or '-x-autogen' in lang else ''), 'automatic': automatic or '-x-autogen' in lang, 'source_automatic': automatic, 'kind': 'extractor'})
    for i, track in enumerate((tracks or [])[:40]):
        try:
            source = url(track.get('url'))
        except (ValueError, AttributeError):
            continue
        result.append({'lang': re.sub(r'[^a-zA-Z0-9_-]', '', str(track.get('lang') or 'und'))[:30] or 'und',
                       'label': str(track.get('label') or track.get('lang') or 'Oynatıcı altyazısı')[:100] + ' · Oynatıcı',
                       'automatic': False, 'kind': 'track', 'url': source})
    return result[:200]

def base(referrer='', headers=None, cookies=None):
    c = config()
    args = [c['yt_dlp'], '--ignore-config', '--no-playlist', '--no-color',
            '--socket-timeout', '25', '--retries', '3', '--fragment-retries', '3',
            '--ffmpeg-location', c['ffmpeg_dir'], '--js-runtimes', 'deno:' + c['deno']]
    if cookies:
        args += ['--cookies', str(cookies)]
    headers = safe_headers(headers)
    if c.get('impersonate') and urlparse(referrer).hostname in ('vimeo.com', 'www.vimeo.com', 'player.vimeo.com'):
        args += ['--impersonate', 'chrome']
        headers.pop('user-agent', None)
    if referrer and 'referer' not in headers:
        args += ['--referer', url(referrer)]
    for name, value in headers.items():
        args += ['--add-headers', name + ':' + value]
    return args

def audio_priority(f):
    """Prefer the source's original track before codec, bitrate or browser defaults."""
    note = str(f.get('format_note') or '').casefold()
    language = str(f.get('language') or '').casefold()
    preference = f.get('language_preference')
    if not isinstance(preference, (int, float)):
        preference = -1
    descriptive = language.endswith('-desc') or bool(re.search(r'\b(?:descriptive|audio description)\b', note))
    dubbed = bool(re.search(r'\b(?:dubbed|dubbing)\b', note))
    original = not dubbed and (bool(re.search(r'\boriginal\b', note)) or preference >= 10)
    return (not descriptive, original, not dubbed, preference, '(default)' in note)


def format_selector(f):
    fid = str(f.get('format_id', 'best'))
    if not re.fullmatch(r'[\w.-]+', fid):
        raise ValueError('Geçersiz biçim kimliği.')
    language = f.get('language')
    # YouTube's numeric suffixes may change between extraction and download.
    # A different-language track must fail selection instead of silently replacing the chosen voice.
    if f.get('acodec') != 'none' and isinstance(language, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,35}', language):
        fid += '[language=' + language + ']'
    return fid


def estimated_size(f, duration):
    size = f.get('filesize') or f.get('filesize_approx') or 0
    if not size and isinstance(duration, (int, float)) and duration > 0:
        rate = f.get('tbr') or f.get('abr') or 0
        size = int(rate * 125 * duration) if isinstance(rate, (int, float)) else 0
    return size


def audio_options(source, duration):
    try:
        selector = format_selector(source)
    except ValueError:
        return []
    # 192 kbps output estimate; an audio-only source converted to M4A usually keeps its own size.
    converted = int(duration * 24000) if isinstance(duration, (int, float)) and duration > 0 else 0
    m4a = estimated_size(source, duration) if source.get('vcodec') == 'none' else converted
    return [{'kind': 'audio', 'selector': selector, 'label': 'Yalnızca ses · M4A', 'ext': 'm4a', 'audio_format': 'm4a',
             'size': m4a or converted, 'expects_audio': True, 'silent': False},
            {'kind': 'audio', 'selector': selector, 'label': 'Yalnızca ses · MP3', 'ext': 'mp3', 'audio_format': 'mp3',
             'size': converted, 'expects_audio': True, 'silent': False}]


def formats(info):
    if info.get('is_live') or info.get('live_status') == 'is_live':
        raise ValueError('Canlı yayın kaydı bu sürümde desteklenmiyor.')
    fs = info.get('formats') or [info]
    duration = info.get('duration')
    audio = [f for f in fs if f.get('vcodec') == 'none' and f.get('acodec') != 'none' and not f.get('has_drm')
             and f.get('ext') not in ('mhtml', 'jpg', 'png')]
    best_audio = max(audio, key=lambda f: (audio_priority(f), 'drc' not in str(f.get('format_id', '')).lower(),
                                           f.get('ext') == 'm4a', f.get('abr') or f.get('tbr') or 0), default=None)
    best_muxed = None
    choices = {}
    for f in fs:
        if f.get('has_drm') or f.get('vcodec') == 'none' or f.get('resolution') == 'audio only' or f.get('video_ext') == 'none' or f.get('ext') in ('mhtml', 'jpg', 'png', 'm4a', 'mp3', 'aac', 'opus', 'flac', 'wav', 'weba'):
            continue
        try:
            selector = format_selector(f)
        except ValueError:
            continue
        has_audio = f.get('acodec') not in (None, 'none')
        replace_audio = bool(has_audio and best_audio and audio_priority(best_audio)[1] and audio_priority(best_audio) > audio_priority(f))
        selected_audio = f if has_audio else None
        if best_audio and (f.get('acodec') == 'none' or replace_audio):
            try:
                selector += '+' + format_selector(best_audio)
            except ValueError:
                continue
            selected_audio = best_audio
        elif f.get('acodec') == 'none':
            has_audio = False
        h = int(f.get('height') or 0)
        ext = str(f.get('ext') or 'video')
        sound = has_audio or '+' in selector
        if has_audio and (best_muxed is None or (f.get('tbr') or 0) > (best_muxed.get('tbr') or 0)):
            best_muxed = f
        # Progressive HTTP files report a size and resume reliably; prefer them over HLS copies of the same quality.
        direct = not str(f.get('protocol') or '').startswith(('m3u8', 'http_dash_segments'))
        score = (sound, audio_priority(selected_audio or {}), str(f.get('vcodec') or '').startswith(('avc', 'h264')), ext == 'mp4', not replace_audio, direct, f.get('fps') or 0, f.get('tbr') or 0)
        size = estimated_size(f, duration)
        if '+' in selector:
            audio_size = estimated_size(best_audio, duration)
            size = size + audio_size if size and audio_size else 0
        choice = {'kind': 'video', 'selector': selector, 'height': h, 'label': (str(h) + 'p' if h else 'Orijinal kalite'),
                  'ext': 'mp4', 'expects_audio': sound,
                  'size': size, 'silent': not sound and f.get('acodec') == 'none',
                  'replace_audio': replace_audio, 'audio_language': (selected_audio or {}).get('language'),
                  'original_audio': bool(selected_audio and audio_priority(selected_audio)[1])}
        if h not in choices or score > choices[h][0]:
            choices[h] = (score, choice)
    result = [v[1] for k, v in sorted(choices.items(), reverse=True)][:20]
    sound_source = best_audio or best_muxed
    result += audio_options(sound_source, duration) if sound_source else []
    if not result:
        raise ValueError('İndirilebilir video bulunamadı. Video DRM korumalı olabilir.')
    return result

def vimeo_sources(source):
    """Retain the caller's unlisted hash; never guess or strip access information."""
    p = urlparse(source)
    if p.hostname not in ('vimeo.com', 'www.vimeo.com', 'player.vimeo.com'):
        return [source]
    match = re.fullmatch(r'/(?:video/)?(\d+)(?:/([a-fA-F0-9]{10}))?/?', p.path)
    if not match:
        return [source]
    video_id, path_hash = match.groups()
    query_hash = parse_qs(p.query).get('h', [None])[0]
    secret = path_hash or query_hash
    if secret is not None and not re.fullmatch(r'[a-fA-F0-9]{10}', secret):
        return [source]
    player = 'https://player.vimeo.com/video/' + video_id
    if secret:
        player += '?' + urlencode({'h': secret})
    return list(dict.fromkeys([player, source]))

def clear_history(job_id=None):
    if job_id is not None:
        ident(job_id)
    DATA.mkdir(parents=True, exist_ok=True)
    removed = 0
    with (DATA / 'start.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for job in jobs():
            if job_id is not None and job.get('id') != job_id:
                continue
            if job.get('state') not in ('done', 'error', 'cancelled'):
                continue
            jid = ident(job['id'])
            # Only application records, never the file referenced by job['file'].
            (DATA / 'jobs' / (jid + '.json')).unlink(missing_ok=True)
            (DATA / 'jobs' / (jid + '.cancel')).unlink(missing_ok=True)
            (DATA / 'requests' / (jid + '.json')).unlink(missing_ok=True)
            (DATA / 'jobs' / (jid + '.pause')).unlink(missing_ok=True)
            shutil.rmtree(DATA / 'work' / jid, ignore_errors=True)
            removed += 1
    return {'ok': True, 'removed': removed}

def inspect_hls(message):
    from urllib.request import Request, urlopen
    source = url(message['url'])
    headers = safe_headers(message.get('headers'))
    if 'referer' not in headers and message.get('referrer'):
        headers['referer'] = url(message['referrer'])
    try:
        with urlopen(Request(source, headers=headers), timeout=12) as response:
            raw = response.read(524289)
            actual = response.url
    except Exception as exc:
        raise failure(str(exc))
    if len(raw) > 524288:
        raise ProbeError('manifest_size', 'Yayın listesi inceleme sınırını aşıyor.')
    text = raw.decode('utf-8-sig', 'replace')
    if not text.lstrip().startswith('#EXTM3U'):
        raise ProbeError('not_manifest', 'Video listesi yerine farklı bir sayfa döndü.')
    return {'ok': True, **parse_hls(text, actual)}


def parse_hls(text, source):
    video, audio, subs = [], [], []
    pending_video = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#EXT-X-STREAM-INF:'):
            pending_video = True
        elif line.startswith('#EXT-X-MEDIA:'):
            attrs = dict(re.findall(r'([A-Z0-9-]+)=("[^"\n]*"|[^,]*)', line.partition(':')[2]))
            target = attrs.get('URI', '').strip('"')
            kind = attrs.get('TYPE')
            if target and kind in ('AUDIO', 'SUBTITLES', 'VIDEO'):
                destination = audio if kind == 'AUDIO' else subs if kind == 'SUBTITLES' else video
                destination.append(url(urljoin(source, target)))
        elif line and not line.startswith('#') and pending_video:
            video.append(url(urljoin(source, line)))
            pending_video = False
    return {'master': bool(video), 'videos': list(dict.fromkeys(video)), 'audio': list(dict.fromkeys(audio)), 'subtitles': list(dict.fromkeys(subs))}


def cleanup_probes():
    # Expired probes may contain signed URLs or cookies: remove them promptly.
    for folder in ('probes', 'cookies'):
        for p in (DATA / folder).glob('*'):
            try:
                if time.time() - p.stat().st_mtime > 3600:
                    p.unlink(missing_ok=True)
            except OSError:
                pass


def extract(source, ref, headers, jar):
    last_error = None
    for candidate in vimeo_sources(source):
        try:
            r = subprocess.run(base(ref, headers, jar) + ['--skip-download', '--dump-single-json', '--', candidate],
                               capture_output=True, text=True, timeout=95)
        except subprocess.TimeoutExpired:
            last_error = ProbeError('timeout', 'Video bilgisi zamanında alınamadı. Videoyu oynatıp yeniden dene.')
            continue
        if not r.returncode:
            return candidate, json.loads(r.stdout)
        last_error = failure(r.stderr)
        if last_error.code in ('drm', 'rate_limit', 'login'):
            break
    raise last_error or ProbeError('extractor', 'Video bilgisi alınamadı.')


def complete_direct(f, source, ref, headers):
    """A bare media URL has no codec metadata: inspect it, or infer from the file type when the server refuses."""
    target = url(f.get('url') or source)
    headers = safe_headers(headers)
    headers.setdefault('referer', ref)
    ext = str(f.get('ext') or Path(urlparse(target).path).suffix.lstrip('.')).lower()
    try:
        streams = media_info(target, headers=headers)
    except ValueError:
        if ext in AUDIO_EXTS:
            f.update(vcodec='none', acodec='unknown')
        else:
            f.update(vcodec='unknown', acodec='unknown', height=0)
        return
    video = video_stream(streams)
    sound = next((x for x in streams if x.get('codec_type') == 'audio'), None)
    if not video and not sound:
        raise ProbeError('audio_only', 'Bu kaynakta görüntü veya ses akışı bulunamadı.')
    if not video:
        f.update(vcodec='none', acodec=sound.get('codec_name') or 'unknown')
        return
    f.update(vcodec=video.get('codec_name') or 'unknown', height=video['height'],
             acodec=sound.get('codec_name') or 'unknown' if sound else 'none')


def probe(message):
    source = url(message['url'])
    ref = url(message.get('referrer') or source)
    headers = message.get('headers')
    token = uuid.uuid4().hex
    jar = None
    try:
        source, info = extract(source, ref, headers, None)
    except ProbeError as first:
        if first.code not in COOKIE_RETRY:
            raise
        jar = cookie_file(message.get('cookies'), DATA / 'cookies' / (token + '.txt'))
        if not jar:
            raise
        try:
            source, info = extract(source, ref, headers, jar)
        except ProbeError:
            jar.unlink(missing_ok=True)
            raise first
    if info.get('_type') in ('playlist', 'multi_video'):
        entries = [e for e in info.get('entries') or [] if isinstance(e, dict)]
        if len(entries) != 1:
            raise ProbeError('playlist', 'Sayfada birden çok video var. Oynattığın videonun kaynağını aşağıdan seç veya videonun kendi sayfasını aç.')
        info = {**entries[0], 'title': entries[0].get('title') or info.get('title')}
    fs = info.get('formats') or [info]
    if len(fs) == 1 and fs[0].get('vcodec') in (None, 'unknown') and not fs[0].get('height'):
        complete_direct(fs[0], source, ref, headers)
    options = formats(info)
    title = str(info.get('title') or 'Video')[:220]
    hint = message.get('title')
    renamed = None
    # Raw stream URLs only yield their random file name as the title.
    if isinstance(hint, str) and hint.strip() and title in ('Video', Path(urlparse(source).path).stem, info.get('id')):
        title = renamed = re.sub(r'[\x00-\x1f]', ' ', hint).strip()[:220]
    subs = subtitles(info, message.get('tracks'))
    atomic(DATA / 'probes' / (token + '.json'), {'url': source, 'referrer': ref, 'title': title, 'options': options, 'subtitles': subs,
                                              'headers': safe_headers(headers), 'cookies': str(jar) if jar else None, 'renamed': renamed, 'created': time.time()})
    cleanup_probes()
    return {'ok': True, 'token': token, 'title': title, 'options': [{k:v for k,v in o.items() if k != 'selector'} for o in options], 'subtitles': [{k:v for k,v in o.items() if k != 'url'} for o in subs]}


def subtitle_file(message):
    """A subtitle file seen on the network is downloaded directly, without the video extractor."""
    tracks = subtitles({}, [{'url': message.get('url'), 'lang': message.get('lang') or 'und', 'label': message.get('label') or 'Altyazı'}])
    if not tracks:
        raise ValueError('Geçersiz altyazı adresi.')
    token = uuid.uuid4().hex
    title = str(message.get('title') or 'Altyazı')[:220]
    jar = cookie_file(message.get('cookies'), DATA / 'cookies' / (token + '.txt'))
    atomic(DATA / 'probes' / (token + '.json'), {'url': tracks[0]['url'], 'referrer': url(message.get('referrer') or tracks[0]['url']),
                                              'title': title, 'options': [], 'subtitles': tracks, 'headers': safe_headers(message.get('headers')),
                                              'cookies': str(jar) if jar else None, 'created': time.time()})
    cleanup_probes()
    return start({'action': 'subtitle', 'token': token, 'index': 0})

def jobs():
    result = []
    for p in (DATA / 'jobs').glob('*.json'):
        try:
            j = read(p)
            if j['state'] in ACTIVE and time.time() - j['updated'] > 20:
                try:
                    pid = j.get('pid')
                    if not isinstance(pid, int) or pid <= 0:
                        raise ProcessLookupError()
                    os.kill(pid, 0)
                except (ProcessLookupError, PermissionError):
                    j.update(state='error', error='İşlem kesildi. Videoyu yeniden seçerek indirebilirsin.')
            result.append(j)
        except (ValueError, OSError):
            pass
    return sorted(result, key=lambda j: j['created'], reverse=True)

def start(message):
    token = ident(message['token'])
    spec = read(DATA / 'probes' / (token + '.json'))
    if time.time() - spec['created'] > 3600:
        raise ValueError('Video bilgisi eskidi; kalite listesini yeniden aç.')
    index = message['index']
    kind = 'subtitles' if message.get('action') == 'subtitle' else 'options'
    choices = spec.get(kind, [])
    if type(index) != int or not 0 <= index < len(choices):
        raise ValueError('Geçersiz kalite seçimi.')
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / 'start.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        active = [j for j in jobs() if j['state'] in ACTIVE]
        if len(active) >= 30:
            raise ValueError('İndirme kuyruğu dolu (30). Birkaçının bitmesini bekle.')
        queued = sum(j['state'] != 'queued' for j in active) >= MAX_RUNNING or any(j['state'] == 'queued' for j in active)
        job_id = uuid.uuid4().hex
        choice = choices[index]
        job = {'id': job_id, 'title': spec['title'], 'quality': ('Altyazı · ' if kind == 'subtitles' else '') + choice['label'],
               'state': 'queued' if queued else 'starting', 'progress': 0, 'supports_pause': True,
               'detail': 'Sırada; önceki indirmeler bitince otomatik başlayacak.' if queued else 'Başlıyor…',
               'created': time.time(), 'updated': time.time()}
        cookies = None
        if spec.get('cookies') and Path(spec['cookies']).is_file():
            # yt-dlp rewrites its cookie jar, so every job gets a private copy inside its work folder.
            work = DATA / 'work' / job_id
            work.mkdir(parents=True, exist_ok=True, mode=0o700)
            cookies = str(work / 'cookies.txt')
            shutil.copyfile(spec['cookies'], cookies)
            os.chmod(cookies, 0o600)
        atomic(DATA / 'jobs' / (job_id + '.json'), job)
        atomic(DATA / 'requests' / (job_id + '.json'), {**spec, 'cookies': cookies, 'choice': choice, 'kind': kind})
        try:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--download', job_id],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, close_fds=True)
        except Exception:
            job.update(state='error', error='İndirme işlemi başlatılamadı.')
            atomic(DATA / 'jobs' / (job_id + '.json'), job)
            shutil.rmtree(DATA / 'work' / job_id, ignore_errors=True)
            raise
    return {'ok': True, 'id': job_id}

class Cancelled(Exception):
    pass

class Control:
    """Only the owning worker signals its own child process group."""
    def __init__(self, job_id, job, update):
        self.job, self.update = job, update
        self.cancel = DATA / 'jobs' / (job_id + '.cancel')
        self.pause = DATA / 'jobs' / (job_id + '.pause')
        self.proc = None
        self.stopped = False

    def stop_child(self):
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGCONT)
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait()
            except ProcessLookupError:
                pass
        self.stopped = False

    def checkpoint(self):
        if self.cancel.exists():
            self.stop_child()
            raise Cancelled()
        if not self.pause.exists():
            return
        phase, detail = self.job['state'], self.job.get('detail', '')
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGSTOP)
                self.stopped = True
            except ProcessLookupError:
                pass
        self.update(state='paused', detail='Duraklatıldı. Devam et ile sürdürebilirsin.')
        heartbeat = time.monotonic()
        while self.pause.exists():
            if self.cancel.exists():
                self.stop_child()
                raise Cancelled()
            time.sleep(.15)
            if time.monotonic() - heartbeat > 3:
                self.update()
                heartbeat = time.monotonic()
        if self.stopped and self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGCONT)
            except ProcessLookupError:
                pass
        self.stopped = False
        self.update(state=phase, detail=detail)
        if self.cancel.exists():
            self.stop_child()
            raise Cancelled()

    def run(self, args, line_handler=None, timeout=None):
        self.checkpoint()
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     start_new_session=True, env=dict(os.environ, PYTHONUNBUFFERED='1'))
        watch = selectors.DefaultSelector()
        watch.register(self.proc.stdout, selectors.EVENT_READ)
        buf, lines = b'', []
        heartbeat, elapsed = time.monotonic(), 0
        try:
            while watch.get_map():
                self.checkpoint()
                begin = time.monotonic()
                for key, _ in watch.select(timeout=.2):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        watch.unregister(key.fileobj)
                        continue
                    buf += chunk
                    while b'\n' in buf:
                        raw, buf = buf.split(b'\n', 1)
                        line = raw.decode('utf-8', 'replace').strip()
                        lines = (lines + [line])[-300:]
                        if line_handler:
                            line_handler(line)
                elapsed += time.monotonic() - begin
                if timeout and elapsed > timeout:
                    self.stop_child()
                    raise ValueError('Dosya kontrolü zaman aşımına uğradı.')
                if time.monotonic() - heartbeat > 3:
                    self.update()
                    heartbeat = time.monotonic()
            if buf:
                line = buf.decode('utf-8', 'replace').strip()
                lines.append(line)
                if line_handler:
                    line_handler(line)
            result = self.proc.wait()
            self.checkpoint()
            return result, '\n'.join(lines)
        finally:
            self.stop_child()
            watch.close()
            self.proc.stdout.close()
            self.proc = None

    def wait(self, seconds):
        remaining = seconds
        heartbeat = time.monotonic()
        while remaining > 0:
            self.checkpoint()
            begin = time.monotonic()
            time.sleep(min(.15, remaining))
            remaining -= time.monotonic() - begin
            if time.monotonic() - heartbeat > 3:
                self.update()
                heartbeat = time.monotonic()


def media_info(path, control=None, headers=None, full=False):
    args = [str(Path(config()['ffmpeg_dir']) / 'ffprobe'), '-v', 'error']
    remote = isinstance(path, str) and path.startswith(('http://', 'https://'))
    if remote:
        args += ['-rw_timeout', '15000000']
        safe = safe_headers(headers)
        if safe:
            args += ['-headers', ''.join(k + ': ' + v + '\r\n' for k, v in safe.items())]
    args += ['-show_entries', 'stream=index,codec_type,codec_name,width,height,pix_fmt:stream_disposition=attached_pic:format=format_name,duration',
             '-of', 'json', str(path)]
    if control:
        code, output = control.run(args, timeout=35)
    else:
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=35)
            code, output = p.returncode, p.stdout
        except subprocess.TimeoutExpired:
            raise ValueError('Kaynağın görüntü bilgisi zamanında doğrulanamadı.')
    if code:
        raise ValueError('Dosyanın görüntü bilgisi okunamadı. Kaynak eksik veya bozuk olabilir.')
    try:
        data = json.loads(output)
        return data if full else data.get('streams', [])
    except ValueError:
        raise ValueError('Görüntü kontrolü geçerli sonuç vermedi.')


def video_stream(streams):
    return next((s for s in streams if s.get('codec_type') == 'video' and s.get('width', 0) > 0
                 and s.get('height', 0) > 0 and not s.get('disposition', {}).get('attached_pic')), None)


def compatible_video(source, work, spec, control, update):
    update(state='verifying', detail='Dosyanın görüntü ve ses akışları kontrol ediliyor…')
    info = media_info(source, control, full=True)
    streams = info.get('streams', [])
    video = video_stream(streams)
    if not video:
        raise ValueError('İndirilen kaynakta görüntü akışı yok; yalnızca ses bulundu. Dosya video olarak kaydedilmedi. Videonun gönderi bağlantısından yeniden dene.')
    audio_streams = [s for s in streams if s.get('codec_type') == 'audio']
    if spec['choice'].get('replace_audio') and len(audio_streams) != 2:
        raise ValueError('Özgün ses birleştirmesi doğrulanamadı. Videoyu yeniden tara; farklı sesle kaydedilmedi.')
    audio = (audio_streams[-1] if spec['choice'].get('replace_audio') else audio_streams[0]) if audio_streams else None
    if spec['choice'].get('expects_audio') or '+' in spec['choice'].get('selector', ''):
        if not audio:
            raise ValueError('Ses ve video birleştirmesi eksik: ses akışı bulunamadı.')
    copy_video = video.get('codec_name') == 'h264' and video.get('pix_fmt') == 'yuv420p'
    is_mp4 = source.suffix.lower() == '.mp4' and 'mp4' in info.get('format', {}).get('format_name', '').split(',')
    # Complete local MP4s do not need another full-file remux just for faststart.
    if is_mp4 and copy_video and (not audio or audio.get('codec_name') == 'aac') and len(streams) == 1 + bool(audio):
        verify_frame(source, control)
        return source
    folder = work / 'ready'
    folder.mkdir(exist_ok=True)
    target = folder / (source.stem + '.mp4')
    args = [str(Path(config()['ffmpeg_dir']) / 'ffmpeg'), '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-i', str(source), '-map', '0:' + str(video['index'])]
    if audio:
        args += ['-map', '0:' + str(audio['index'])]
    tail = []
    if audio:
        tail += ['-c:a', 'copy'] if audio.get('codec_name') == 'aac' else ['-c:a', 'aac', '-b:a', '192k']
    tail += ['-movflags', '+faststart', '-y', str(target)]
    encoders = [['-c:v', 'copy']] if copy_video else [
        # Apple hardware encoder first: 4K VP9/AV1 sources convert in minutes instead of hours.
        ['-c:v', 'h264_videotoolbox', '-q:v', '62', '-profile:v', 'high', '-pix_fmt', 'yuv420p', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-tag:v', 'avc1'],
        ['-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-pix_fmt', 'yuv420p', '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2']]
    update(state='converting', detail='Mac uyumlu MP4 hazırlanıyor…' if not copy_video else 'MP4 dosyası tamamlanıyor…')
    progress = conversion_progress(info, update)
    for encoder in encoders:
        code, _ = control.run(args + encoder + ['-progress', 'pipe:1', '-nostats'] + tail, progress)
        if not code:
            break
    if code:
        raise ValueError('Mac uyumlu MP4 hazırlanamadı. Eksik dosya masaüstüne taşınmadı.')
    update(state='verifying', detail='Tamamlanan video doğrulanıyor…')
    final = media_info(target, control)
    v = video_stream(final)
    if not v or v.get('codec_name') != 'h264' or (audio and not any(s.get('codec_type') == 'audio' for s in final)):
        raise ValueError('Son dosyanın görüntü/ses doğrulaması başarısız oldu.')
    verify_frame(target, control)
    return target


def conversion_progress(info, update):
    try:
        total = float(info.get('format', {}).get('duration') or 0)
    except (TypeError, ValueError):
        total = 0
    def handler(line):
        match = re.fullmatch(r'out_time_us=(\d+)', line)
        if total > 0 and match:
            update(progress=min(99.0, round(int(match.group(1)) / 1e6 / total * 100, 1)))
    return handler


def verify_audio(source, control, update):
    update(state='verifying', detail='Ses dosyası doğrulanıyor…')
    if not any(s.get('codec_type') == 'audio' for s in media_info(source, control)):
        raise ValueError('İndirilen dosyada ses akışı bulunamadı.')
    return source


def verify_frame(source, control):
    decode = [str(Path(config()['ffmpeg_dir']) / 'ffmpeg'), '-nostdin', '-v', 'error', '-i', str(source),
              '-map', '0:v:0', '-frames:v', '1', '-progress', 'pipe:1', '-f', 'null', '-']
    code, report = control.run(decode, timeout=35)
    if code or not any(int(n) > 0 for n in re.findall(r'^frame=(\d+)$', report, re.M)):
        raise ValueError('Son dosyada oynatılabilir bir görüntü karesi doğrulanamadı.')


def publish(source, desktop):
    # No changing, visible .part / audio / video files on Desktop.
    target = desktop / source.name
    if target.exists():
        raise ValueError('Aynı adlı bir dosya masaüstünde var; üzerine yazılmadı.')
    try:
        os.rename(source, target)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        # iCloud/external Desktop may be on another filesystem. Copy invisibly, then publish once.
        hidden = desktop / ('.SadeVideo-' + uuid.uuid4().hex + '.tmp')
        try:
            shutil.copyfile(source, hidden)
            os.rename(hidden, target)
            source.unlink()
        finally:
            hidden.unlink(missing_ok=True)
    return target


def download_track(spec, job_id, work, control, update):
    from http.cookiejar import MozillaCookieJar
    from urllib.request import HTTPCookieProcessor, Request, build_opener
    track = spec['choice']
    source = url(track['url'])
    headers = safe_headers(spec.get('headers'))
    headers.setdefault('referer', spec['referrer'])
    suffix = Path(urlparse(source).path).suffix.lower()
    if suffix not in ('.vtt', '.srt', '.ass', '.ttml'):
        suffix = '.vtt'
    if suffix == '.webvtt':
        suffix = '.vtt'
    if suffix not in ('.vtt', '.srt', '.ass', '.ssa', '.ttml', '.dfxp', '.sbv'):
        suffix = '.vtt'
    title = re.sub(r'[^\w .-]', '_', spec['title'])[:80] or 'Video'
    target = work / (title + ' [' + track['lang'] + '] [' + job_id[:8] + ']' + suffix)
    partial = target.with_suffix(suffix + '.part')
    update(state='downloading', detail='Altyazı indiriliyor…')
    control.checkpoint()
    opener = build_opener()
    if spec.get('cookies'):
        jar = MozillaCookieJar(spec['cookies'])
        jar.load(ignore_discard=True, ignore_expires=True)
        opener = build_opener(HTTPCookieProcessor(jar))
    with opener.open(Request(source, headers=headers), timeout=25) as response, partial.open('wb') as out:
        total = 0
        while True:
            control.checkpoint()
            chunk = response.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > 20 * 1024 * 1024:
                raise ValueError('Altyazı dosyası 20 MB sınırını aşıyor.')
            out.write(chunk)
            update()
    if total == 0:
        raise ValueError('Altyazı dosyası boş.')
    with partial.open('rb') as f:
        beginning = f.read(200).lstrip().lower()
    if beginning.startswith(b'<!doctype html') or beginning.startswith(b'<html'):
        raise ValueError('Altyazı yerine bir web sayfası döndü. Video sayfasını yenileyip tekrar dene.')
    partial.rename(target)
    return target


def retry_with_less_parallelism(output):
    err = output.casefold()
    # Fewer connections can help temporary congestion, not unavailable/protected media.
    if any(x in err for x in ('403', '401', '404', '410', 'drm', 'requested format is not available')):
        return False
    return any(x in err for x in ('429', '502', '503', '504', 'too many requests', 'timed out', 'timeout',
                                  'connection reset', 'connection aborted', 'remote end closed', 'temporary failure'))


def wait_for_slot(job_id, job, control, update):
    while True:
        control.checkpoint()
        with (DATA / 'start.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            others = [j for j in jobs() if j['state'] in ACTIVE and j['id'] != job_id]
            running = sum(j['state'] != 'queued' for j in others)
            earlier = any(j['state'] == 'queued' and j['created'] < job['created'] for j in others)
            if running < MAX_RUNNING and not earlier:
                update(state='starting', detail='Başlıyor…')
                return
        update(state='queued', detail='Sırada; önceki indirmeler bitince otomatik başlayacak.')
        control.wait(1)


def worker(job_id):
    path = DATA / 'jobs' / (job_id + '.json')
    req = DATA / 'requests' / (job_id + '.json')
    work = DATA / 'work' / job_id
    job = read(path)
    def update(**kwargs):
        job.update(**kwargs, updated=time.time(), pid=os.getpid())
        atomic(path, job)
    control = Control(job_id, job, update)
    try:
        spec = read(req)
        work.mkdir(parents=True, exist_ok=True, mode=0o700)
        wait_for_slot(job_id, job, control, update)
        desktop = Path.home() / 'Desktop'
        desktop.mkdir(exist_ok=True)
        subtitle = spec.get('kind') == 'subtitles'
        audio_only = not subtitle and spec['choice'].get('kind') == 'audio'
        quality = 'Altyazi' if subtitle else 'Ses' if audio_only else spec['choice']['label']
        name = '%(title).140B'
        if spec.get('renamed'):
            name = re.sub(r'[\\/:*?"<>|]', '_', spec['renamed'])[:120].replace('%', '%%')
        output = str(work / (name + ' [' + quality + '] [' + job_id[:8] + '].%(ext)s'))
        source = None
        if subtitle and spec['choice']['kind'] == 'track':
            source = download_track(spec, job_id, work, control, update)
        else:
            args = base(spec['referrer'], spec.get('headers'), spec.get('cookies')) + ['--newline', '--progress', '--progress-delta', '0.5',
                '--no-overwrites', '--no-mtime', '--continue', '--windows-filenames',
                '--concurrent-fragments', str(AUTO_FRAGMENTS[0]), '--abort-on-unavailable-fragments',
                '--merge-output-format', 'mp4/mkv', '-f', spec['choice'].get('selector', 'best'), '-o', output,
                '--progress-template', 'download:SV_PROGRESS:%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s',
                '--print', 'after_move:SV_FILE:%(filepath)j', '--', spec['url']]
            if spec['choice'].get('replace_audio'):
                args[1:1] = ['--audio-multistreams']
            if audio_only:
                fmt = 'mp3' if spec['choice'].get('audio_format') == 'mp3' else 'm4a'
                args[1:1] = ['-x', '--audio-format', fmt, '--audio-quality', '192K']
            if subtitle:
                auto = spec['choice'].get('source_automatic', spec['choice']['automatic'])
                args = base(spec['referrer'], spec.get('headers'), spec.get('cookies')) + ['--skip-download', '--no-simulate', '--windows-filenames',
                    '--write-auto-subs' if auto else '--write-subs', '--no-write-subs' if auto else '--no-write-auto-subs',
                    '--sub-langs', '^' + re.escape(spec['choice']['lang']) + '$', '--sub-format', 'srt/vtt/best',
                    '--convert-subs', 'srt', '-o', output, '--', spec['url']]
            update(state='downloading', detail='Altyazı indiriliyor…' if subtitle else 'Bağlanıyor…')
            def line_handler(line):
                nonlocal source
                if line.startswith('SV_PROGRESS:'):
                    parts = line[12:].split('|')
                    match = re.search(r'([\d.]+)%', parts[0])
                    update(progress=min(100, float(match.group(1))) if match else 0,
                           detail=' · '.join(p.strip() for p in parts), state='downloading')
                elif line.startswith(('[Merger]', '[VideoRemuxer]')):
                    update(state='merging', detail='Ses ve video birleştiriliyor…')
                elif line.startswith('[ExtractAudio]'):
                    update(state='converting', detail='Ses dosyası hazırlanıyor…')
                elif line.startswith('SV_FILE:'):
                    source = Path(json.loads(line[8:]))
            levels = (1,) if subtitle else AUTO_FRAGMENTS
            for attempt, fragments in enumerate(levels):
                source = None
                if not subtitle:
                    args[args.index('--concurrent-fragments') + 1] = str(fragments)
                code, output_log = control.run(args, line_handler)
                if code == 0 or attempt == len(levels) - 1 or not retry_with_less_parallelism(output_log):
                    break
                update(state='downloading', detail='Bağlantı ayarlanıyor; indirme otomatik sürdürülecek…')
                control.wait(2 ** (attempt + 1))
            if code:
                raise failure(output_log)
            if subtitle:
                candidates = sorted([p for p in work.iterdir() if p.suffix in ('.srt', '.vtt', '.ass', '.ttml', '.srv3') and p.is_file()], key=lambda p: p.suffix != '.srt')
                source = candidates[0] if candidates else None
        if source is None or not source.is_file() or not source.resolve().is_relative_to(work.resolve()):
            raise ValueError('İndirme tamamlanmış bir dosya üretmedi.')
        if audio_only:
            source = verify_audio(source, control, update)
        elif not subtitle:
            source = compatible_video(source, work, spec, control, update)
        control.checkpoint()
        final = publish(source, desktop)
        update(state='done', file=str(final), progress=100,
               detail='Altyazı masaüstüne indirildi.' if subtitle else 'Ses dosyası masaüstüne indirildi.' if audio_only else 'Görüntüsü doğrulanmış MP4 masaüstüne indirildi.')
    except Cancelled:
        update(state='cancelled', detail='İptal edildi. Geçici dosyalar temizlendi.')
    except Exception as exc:
        update(state='error', error=str(exc) if isinstance(exc, ValueError) else 'İndirme tamamlanamadı (' + type(exc).__name__ + '). Masaüstü erişimini ve kurulumu kontrol et.')
    finally:
        control.stop_child()
        shutil.rmtree(work, ignore_errors=True)
        req.unlink(missing_ok=True)
        control.cancel.unlink(missing_ok=True)
        control.pause.unlink(missing_ok=True)

def handle(m):
    if not isinstance(m, dict):
        raise ValueError('Geçersiz mesaj.')
    action = m.get('action')
    if action == 'ping':
        c = config()
        missing = [k for k in ('yt_dlp', 'deno') if not os.access(c[k], os.X_OK)]
        for tool in ('ffmpeg', 'ffprobe'):
            if not os.access(str(Path(c['ffmpeg_dir']) / tool), os.X_OK):
                missing.append(tool)
        return {'ok': not missing, 'version': VERSION, 'error': 'Eksik bileşen: ' + ', '.join(missing) if missing else None}
    if action == 'inspect_hls':
        return inspect_hls(m)
    if action == 'probe':
        return probe(m)
    if action == 'subtitle_file':
        return subtitle_file(m)
    if action in ('download', 'subtitle'):
        return start(m)
    if action == 'clear_history':
        return clear_history(m.get('id'))
    if action == 'jobs':
        return {'ok': True, 'jobs': jobs()[:30]}
    if action in ('pause', 'resume'):
        job_id = ident(m['id'])
        j = read(DATA / 'jobs' / (job_id + '.json'))
        if j['state'] not in ACTIVE:
            return {'ok': True}
        if not j.get('supports_pause'):
            raise ValueError('Bu iş önceki sürümde başladı. Yeni indirmelerde duraklatma kullanılabilir.')
        marker = DATA / 'jobs' / (job_id + '.pause')
        if action == 'pause':
            marker.touch(mode=0o600)
        else:
            marker.unlink(missing_ok=True)
        return {'ok': True}
    if action in ('cancel', 'reveal'):
        job_id = ident(m['id'])
        j = read(DATA / 'jobs' / (job_id + '.json'))
        if action == 'cancel' and j['state'] in ACTIVE:
            (DATA / 'jobs' / (job_id + '.cancel')).touch(mode=0o600)
        elif action == 'reveal' and j.get('file'):
            target = Path(j['file']).resolve()
            if target.parent != (Path.home() / 'Desktop').resolve() or not target.is_file():
                raise ValueError('Dosya masaüstünde bulunamadı.')
            subprocess.Popen(['/usr/bin/open', '-R', str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {'ok': True}
    raise ValueError('Bilinmeyen işlem.')

def read_exact(stream, n):
    chunks = bytearray()
    while len(chunks) < n:
        chunk = stream.read(n-len(chunks))
        if not chunk:
            raise EOFError()
        chunks.extend(chunk)
    return bytes(chunks)

def native():
    try:
        size = struct.unpack('=I', read_exact(sys.stdin.buffer, 4))[0]
        if size > 4 * 1024 * 1024:
            raise ValueError('Mesaj çok büyük.')
        message = json.loads(read_exact(sys.stdin.buffer, size))
        result = handle(message)
    except EOFError:
        return
    except Exception as exc:
        result = {'ok': False, 'code': getattr(exc, 'code', 'error'), 'error': str(exc) if isinstance(exc, ValueError) else 'İşlem tamamlanamadı. Kurulumu yeniden çalıştırıp tekrar dene.'}
    data = json.dumps(result, ensure_ascii=False).encode('utf-8')
    sys.stdout.buffer.write(struct.pack('=I', len(data)) + data)
    sys.stdout.buffer.flush()

if __name__ == '__main__':
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == '--download':
        worker(ident(sys.argv[2]))
    else:
        native()
