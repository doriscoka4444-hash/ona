from flask import Flask, request, Response
import urllib.request
import urllib.parse
import re
import base64
import json
import time
import ssl
import threading

ctx = ssl._create_unverified_context()
app = Flask(__name__)

channel_cache = {}
cache_lock = threading.Lock()

IPHONE_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2_1 like Mac OS X) AppleWebKit/605.1.55 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1'

HTML_PLAYER = """<!DOCTYPE html>
<html>
<head>
    <title>Live Sports Web Player</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
    <style>
        * { box-sizing: border-box; }
        body { margin:0; background:#0f0f0f; color:#fff; font-family: sans-serif; display:flex; flex-direction: row; height:100vh; overflow:hidden; }
        #sidebar { width:320px; background:#181818; overflow-y:auto; padding:15px; border-right: 1px solid #333; }
        #player-container { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; background:#000; padding:10px; }
        video { width:100%; max-height:85vh; border-radius: 8px; outline: none; }
        .channel-btn { display:block; width:100%; padding:12px; margin:6px 0; background:#282828; color:#fff; border:1px solid #3d3d3d; text-align:left; cursor:pointer; border-radius:6px; font-size:14px; transition: background 0.2s; }
        .channel-btn:hover { background:#007bff; border-color: #007bff; }
        .channel-btn.active { background:#28a745; border-color:#28a745; font-weight:bold; }
        h2 { margin-top:0; font-size:18px; border-bottom:1px solid #333; padding-bottom:10px; color:#007bff; }
        @media (max-width: 768px) {
            body { flex-direction: column-reverse; }
            #sidebar { width:100%; height:40vh; }
            #player-container { height:60vh; }
        }
    </style>
</head>
<body>
    <div id="sidebar">
        <h2>⚽ Live Matches & Channels</h2>
        <div id="channel-list">Loading live schedule...</div>
    </div>
    <div id="player-container">
        <video id="video" controls autoplay playsinline></video>
    </div>
    <script>
        const video = document.getElementById('video');
        let hls;

        fetch('/playlist.m3u')
            .then(r => r.text())
            .then(data => {
                const list = document.getElementById('channel-list');
                list.innerHTML = '';
                const lines = data.split('\\n');
                let firstUrl = '';
                for (let i = 0; i < lines.length; i++) {
                    if (lines[i].startsWith('#EXTINF:')) {
                        const title = lines[i].split(',')[1] || 'Live Channel';
                        const url = lines[i+1] ? lines[i+1].trim() : '';
                        if (url && url.startsWith('http')) {
                            if (!firstUrl) firstUrl = url;
                            const btn = document.createElement('button');
                            btn.className = 'channel-btn';
                            btn.innerText = title;
                            btn.onclick = () => {
                                document.querySelectorAll('.channel-btn').forEach(b => b.classList.remove('active'));
                                btn.classList.add('active');
                                playStream(url);
                            };
                            list.appendChild(btn);
                        }
                    }
                }
                if (firstUrl) {
                    const firstBtn = list.querySelector('.channel-btn');
                    if (firstBtn) firstBtn.click();
                }
            })
            .catch(e => {
                document.getElementById('channel-list').innerText = 'Error loading playlist: ' + e;
            });

        function playStream(url) {
            if (Hls.isSupported()) {
                if (hls) hls.destroy();
                hls = new Hls({
                    enableWorker: true,
                    lowLatencyMode: true
                });
                hls.loadSource(url);
                hls.attachMedia(video);
                hls.on(Hls.Events.MANIFEST_PARSED, () => video.play());
            } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
                video.src = url;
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
    req1 = urllib.request.Request(target_url, headers={'User-Agent': IPHONE_UA})
    html1 = (
        urllib.request.urlopen(req1, context=ctx, timeout=3)
        .read()
        .decode('utf-8', errors='ignore')
    )
    iframe_m = re.search(r'iframe\s+src="([^"]+)"', html1)
    if not iframe_m:
        raise Exception('Iframe not found')
    iframe_url = iframe_m.group(1)

    req2 = urllib.request.Request(
        iframe_url, headers={'User-Agent': IPHONE_UA, 'Referer': target_url}
    )
    html2 = (
        urllib.request.urlopen(req2, context=ctx, timeout=3)
        .read()
        .decode('utf-8', errors='ignore')
    )
    m = re.search(r"window\._econfig\s*=\s*'([^']+)'", html2)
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

def get_fresh_stream_info(target_url):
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

    req = urllib.request.Request(
        ts_url, headers={'User-Agent': IPHONE_UA, 'Referer': ref_url}
    )
    try:
        resp = urllib.request.urlopen(req, context=ctx, timeout=6)
        data = resp.read()
        content_type = resp.headers.get('Content-Type', 'video/mp2t')
        return Response(
            data,
            status=200,
            content_type=content_type,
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
    sources = [
        'https://sportsonline.st/prog.txt',
        'https://sportsoonline.click/247.txt',
    ]

    m3u_lines = ['#EXTM3U']
    seen_channels = set()

    for src_url in sources:
        try:
            req = urllib.request.Request(
                src_url, headers={'User-Agent': IPHONE_UA}
            )
            text = (
                urllib.request.urlopen(req, context=ctx, timeout=5)
                .read()
                .decode('utf-8', errors='ignore')
            )
            for line in text.splitlines():
                if 'http' in line:
                    m = re.search(
                        r'/channels/([a-z0-9_]+)/([a-z0-9_]+)\.php', line
                    )
                    if m:
                        cat, ch = m.group(1), m.group(2)
                        key = f'{cat}/{ch}'
                        if key not in seen_channels:
                            seen_channels.add(key)
                            parts = re.split(r'\s*[\|-]\s*', line)
                            title = (
                                parts[0].strip('﻿\t ')
                                if len(parts) >= 2
                                else f'{cat.upper()} {ch.upper()}'
                            )
                            proxy_url = f'{scheme}://{forward_host}/{cat}/{ch}.m3u8'
                            m3u_lines.append(
                                f'#EXTINF:-1 tvg-id="{title}" tvg-name="{title}",{title}'
                            )
                            m3u_lines.append(proxy_url)
        except Exception:
            continue

    return Response(
        '\n'.join(m3u_lines),
        status=200,
        content_type='application/vnd.apple.mpegurl',
        headers={'Access-Control-Allow-Origin': '*'},
    )

@app.route('/')
def web_player():
    return HTML_PLAYER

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
        try:
            (
                stream_url,
                referer,
                base_ts_url,
                stream_query,
            ) = get_fresh_stream_info(target_page_url)
            req = urllib.request.Request(
                stream_url,
                headers={'User-Agent': IPHONE_UA, 'Referer': referer},
            )
            resp = urllib.request.urlopen(req, context=ctx, timeout=3)
            content = resp.read().decode('utf-8', errors='ignore')
        except Exception:
            with cache_lock:
                info = scrape_stream_info(target_page_url)
            (
                stream_url,
                referer,
                base_ts_url,
                stream_query,
            ) = (
                info['stream_url'],
                info['referer'],
                info['base_ts_url'],
                info['query'],
            )
            req = urllib.request.Request(
                stream_url,
                headers={'User-Agent': IPHONE_UA, 'Referer': referer},
            )
            resp = urllib.request.urlopen(req, context=ctx, timeout=3)
            content = resp.read().decode('utf-8', errors='ignore')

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

        ts_entries = ts_entries[-5:]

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
