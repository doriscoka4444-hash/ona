from flask import Flask, request, Response
import requests
import urllib.parse
import re
import base64
import json
import time
import threading

app = Flask(__name__)

# Ultra-fast HTTP session pool for sportsonline.st
session = requests.Session()
adapter = requests.adapters.HTTPAdapter(pool_connections=100, pool_maxsize=100)
session.mount('https://', adapter)
session.mount('http://', adapter)

channel_cache = {}
cache_lock = threading.Lock()

IPHONE_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2_1 like Mac OS X) AppleWebKit/605.1.55 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1'

# Clean M3U Text List View for Homepage
HTML_LIST = """<!DOCTYPE html>
<html>
<head>
    <title>IPTV Live Playlist</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { margin:0; background:#0f0f0f; color:#fff; font-family: sans-serif; padding:20px; }
        .header { margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #333; padding-bottom: 15px; }
        h2 { margin:0; color:#00e5ff; font-size: 20px; }
        .copy-btn { background:#007bff; color:#fff; border:none; padding:10px 18px; border-radius:6px; font-weight:bold; cursor:pointer; font-size:14px; transition: background 0.2s; }
        .copy-btn:hover { background:#0056b3; }
        pre { background:#181818; padding:20px; border-radius:8px; border:1px solid #333; overflow-x:auto; white-space:pre-wrap; word-break:break-all; color:#33ffff; font-family: monospace; font-size:14px; line-height:1.6; }
    </style>
</head>
<body>
    <div class="header">
        <h2>⚽ Live Sports M3U Playlist</h2>
        <button class="copy-btn" onclick="navigator.clipboard.writeText(window.location.origin + '/playlist.m3u'); alert('Playlist URL copied to clipboard!')">📋 Copy Playlist URL</button>
    </div>
    <pre id="content">Loading live playlist...</pre>
    <script>
        fetch('/playlist.m3u')
            .then(r => r.text())
            .then(data => {
                document.getElementById('content').textContent = data;
            })
            .catch(e => {
                document.getElementById('content').textContent = 'Error loading playlist: ' + e;
            });
    </script>
</body>
</html>
"""

FULLSCREEN_PLAYER = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>OnaTV - Fullscreen Player</title>
    <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { background: #000; color: #fff; font-family: sans-serif; height: 100vh; overflow: hidden; display: flex; }
        #fullscreen-player-view { width: 100vw; height: 100vh; background: #000; display: flex; justify-content: center; align-items: center; position: relative; }
        video { width: 100%; height: 100%; object-fit: contain; outline: none; background: #000; }
        .back-btn { position: absolute; top: 15px; left: 15px; z-index: 100; background: rgba(0, 0, 0, 0.7); border: 1px solid rgba(255, 255, 255, 0.2); color: #fff; padding: 8px 14px; border-radius: 6px; text-decoration: none; font-size: 13px; backdrop-filter: blur(8px); }
        .back-btn:hover { background: #007bff; }
    </style>
</head>
<body>
    <div id="fullscreen-player-view">
        <a href="/" class="back-btn">← M3U List</a>
        <video id="fs-video" controls autoplay playsinline></video>
    </div>
    <script>
        const urlParams = new URLSearchParams(window.location.search);
        const matchParam = urlParams.get('match') || urlParams.get('ch') || urlParams.get('id');
        const customUrl = urlParams.get('url');
        if (matchParam || customUrl) {
            let streamUrl = matchParam ? `/${matchParam}.m3u8` : `/stream.m3u8?url=${encodeURIComponent(customUrl)}`;
            const video = document.getElementById('fs-video');
            if (Hls.isSupported()) {
                const hls = new Hls({ enableWorker: true, lowLatencyMode: true });
                hls.loadSource(streamUrl);
                hls.attachMedia(video);
                hls.on(Hls.Events.MANIFEST_PARSED, () => video.play());
            } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
                video.src = streamUrl;
                video.play();
            }
        }
    </script>
</body>
</html>
"""

def decode_econfig(d):
    s31 = [2, 0, 3, 1]
    n = 4
    d += '=' * (-len(d) % 4)
    d_str = base64.b64decode(d).decode('utf-8', errors='ignore')
    part_len = len(d_str) // n
    parts = [d_str[i * part_len : (i + 1) * part_len] for i in range(n)]
    a44 = [''] * 4
    for i in range(len(s31)):
        p = str(parts[i])
        p2 = p[:3] + p[4:]
        p2 += '=' * (-len(p2) % 4)
        a44[s31[i]] = base64.b64decode(p2).decode('utf-8', errors='ignore')
    return json.loads(
        base64.b64decode(''.join(a44)).decode('utf-8', errors='ignore')
    )

def os_path_dirname(path):
    return path[: path.rfind('/')] if '/' in path else ''

def scrape_stream_info(target_url):
    try:
        r1 = session.get(target_url, headers={'User-Agent': IPHONE_UA}, timeout=2.5, verify=False)
        iframe_m = re.search(r'iframe\s+src="([^"]+)"', r1.text)
        if not iframe_m:
            raise Exception('Iframe not found')
        iframe_url = iframe_m.group(1)

        r2 = session.get(iframe_url, headers={'User-Agent': IPHONE_UA, 'Referer': target_url}, timeout=2.5, verify=False)
        m = re.search(r"window\._econfig\s*=\s*'([^']+)'", r2.text)
        if not m:
            raise Exception('econfig not found')

        config = decode_econfig(m.group(1).replace('\n', '').strip())
        stream_url = config.get('stream_url_nop2p') or config.get('stream_url')

        parsed_stream = urllib.parse.urlparse(stream_url)
        base_ts_url = (
            parsed_stream.scheme
            + '://'
            + parsed_stream.netloc
            + os_path_dirname(parsed_stream.path)
            + '/'
        )

        res_info = {
            'time': time.time(),
            'stream_url': stream_url,
            'referer': iframe_url,
            'base_ts_url': base_ts_url,
            'query': parsed_stream.query,
        }
        channel_cache[target_url] = res_info
        return res_info
    except Exception as e:
        if target_url in channel_cache:
            channel_cache[target_url]['time'] = 0
        raise e

def get_stream_fast(target_url):
    now = time.time()
    cached = channel_cache.get(target_url)

    if cached and (now - cached['time']) < 120:
        return (
            cached['stream_url'],
            cached['referer'],
            cached['base_ts_url'],
            cached['query'],
        )

    with cache_lock:
        cached = channel_cache.get(target_url)
        if cached and (time.time() - cached['time']) < 120:
            return (
                cached['stream_url'],
                cached['referer'],
                cached['base_ts_url'],
                cached['query'],
            )

        info = scrape_stream_info(target_url)
        return (
            info['stream_url'],
            info['referer'],
            info['base_ts_url'],
            info['query'],
        )

@app.route('/ts')
def proxy_ts():
    ts_url = request.args.get('url')
    ref_url = request.args.get('ref')
    if not ts_url:
        return 'Missing url parameter', 400

    try:
        resp = session.get(ts_url, headers={'User-Agent': IPHONE_UA, 'Referer': ref_url}, timeout=4, verify=False)
        return Response(
            resp.content,
            status=200,
            content_type=resp.headers.get('Content-Type', 'video/mp2t'),
            headers={'Access-Control-Allow-Origin': '*'},
        )
    except Exception as e:
        return f'TS Error: {str(e)}', 500

@app.route('/playlist.m3u')
@app.route('/playlist.txt')
def dynamic_playlist():
    forward_host = (
        request.headers.get('X-Forwarded-Host')
        or request.headers.get('Host')
        or 'ona-n4rz.onrender.com'
    )
    scheme = 'https'
    
    permanent_channels = [
        ("HD1 English", "hd", "hd1"),
        ("HD2 English", "hd", "hd2"),
        ("HD3 English", "hd", "hd3"),
        ("HD4 English", "hd", "hd4"),
        ("HD5 English", "hd", "hd5"),
        ("HD8 English", "hd", "hd8"),
        ("HD9 English", "hd", "hd9"),
        ("HD10 English", "hd", "hd10"),
        ("HD11 Arabic", "hd", "hd11"),
        ("Sport TV 1", "pt", "sporttv1"),
        ("Sport TV 2", "pt", "sporttv2"),
        ("Sport TV 3", "pt", "sporttv3"),
        ("Sport TV 4", "pt", "sporttv4"),
        ("Sport TV 5", "pt", "sporttv5"),
        ("Eleven Sports 1", "pt", "eleven1"),
        ("Eleven Sports 2", "pt", "eleven2"),
        ("Eleven Sports 3", "pt", "eleven3"),
        ("Benfica TV (BTV)", "pt", "btv"),
        ("Brazil TV 2", "bra", "br2"),
        ("Brazil TV 3", "bra", "br3"),
        ("Brazil TV 6", "bra", "br6"),
    ]

    m3u_lines = ['#EXTM3U']
    seen_channels = set()

    for title, cat, ch in permanent_channels:
        key = f'{cat}/{ch}'
        if key not in seen_channels:
            seen_channels.add(key)
            proxy_url = f'{scheme}://{forward_host}/{cat}/{ch}.m3u8'
            m3u_lines.append(f'#EXTINF:-1 tvg-id="{title}" tvg-name="{title}",{title}')
            m3u_lines.append(proxy_url)

    try:
        r = session.get('https://sportsonline.st/prog.txt', headers={'User-Agent': IPHONE_UA}, timeout=3, verify=False)
        for line in r.text.splitlines():
            if 'http' in line:
                m = re.search(r'(/channels/([a-z0-9_]+)/([a-z0-9_]+)\.php)', line, re.IGNORECASE)
                if m:
                    php_url = "https://sportsoonline.click" + m.group(1) if m.group(1).startswith('/') else m.group(1)
                    parts = re.split(r'\s*[\|-]\s*', line)
                    match_title = parts[0].strip('﻿\t ') if len(parts) >= 2 else f"Live Match"
                    proxy_url = f'{scheme}://{forward_host}/stream.m3u8?url={urllib.parse.quote(php_url)}'
                    m3u_lines.append(f'#EXTINF:-1 tvg-id="{match_title}" tvg-name="{match_title}",{match_title}')
                    m3u_lines.append(proxy_url)
    except Exception:
        pass

    return Response(
        '\n'.join(m3u_lines),
        status=200,
        content_type='application/vnd.apple.mpegurl',
        headers={'Access-Control-Allow-Origin': '*'},
    )

@app.route('/')
def home_page():
    match_param = request.args.get('match') or request.args.get('ch') or request.args.get('id')
    custom_url = request.args.get('url')
    if match_param or custom_url:
        return FULLSCREEN_PLAYER
    return HTML_LIST

@app.route('/<path:path>')
def proxy_m3u8(path=''):
    path_lower = path.lower()
    if path_lower == 'test':
        return 'OK', 200

    base_domain_url = 'https://ona-n4rz.onrender.com'
    target_page_url = request.args.get('url')

    if not target_page_url:
        clean_path = path_lower.split('?')[0].lstrip('/')
        clean_path = re.sub(r'\.m3u8$', '', clean_path, flags=re.IGNORECASE)
        parts = [p for p in clean_path.split('/') if p]
        if len(parts) >= 2:
            cat, ch = parts[-2], parts[-1]
            target_page_url = (
                f'https://sportsoonline.click/channels/{cat}/{ch}.php'
            )
        elif len(parts) == 1:
            ch = parts[0]
            target_page_url = (
                f'https://sportsoonline.click/channels/hd/{ch}.php'
            )
        else:
            target_page_url = (
                'https://sportsoonline.click/channels/hd/hd1.php'
            )

    try:
        (
            stream_url,
            referer,
            base_ts_url,
            stream_query,
        ) = get_stream_fast(target_page_url)
        resp = session.get(stream_url, headers={'User-Agent': IPHONE_UA, 'Referer': referer}, timeout=3, verify=False)
        content = resp.text

        lines = content.splitlines()
        ts_entries = []
        header_lines = []

        i = 0
        while i < len(lines):
            line = lines[i]
            if line.startswith('#EXTINF:'):
                extinf = line
                i += 1
                if i < len(lines):
                    ts_name = lines[i].strip()
                    ts_entries.append((extinf, ts_name))
            elif not line.strip().endswith('.ts') and '.ts?' not in line:
                header_lines.append(line)
            i += 1

        ts_entries = ts_entries[-3:]

        new_lines = list(header_lines)
        for extinf, ts_name in ts_entries:
            ts_target_url = urllib.parse.urljoin(base_ts_url, ts_name)
            if stream_query:
                ts_target_url += (
                    '&' if '?' in ts_target_url else '?'
                ) + stream_query
            proxy_ts_url = (
                f'{base_domain_url}/ts?url='
                + urllib.parse.quote(ts_target_url)
                + '&ref='
                + urllib.parse.quote(referer)
            )
            new_lines.append(extinf)
            new_lines.append(proxy_ts_url)

        return Response(
            '\n'.join(new_lines),
            status=200,
            content_type='application/vnd.apple.mpegurl',
            headers={'Access-Control-Allow-Origin': '*'},
        )
    except Exception as e:
        if target_page_url in channel_cache:
            channel_cache[target_page_url]['time'] = 0
        return f'Error: {str(e)}', 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
