from flask import Flask, request, Response
import requests
import urllib.parse
import re
import base64
import json
import time
import threading

app = Flask(__name__)

# Ultra-fast HTTP session pool
session = requests.Session()
adapter = requests.adapters.HTTPAdapter(pool_connections=50, pool_maxsize=50)
session.mount('https://', adapter)
session.mount('http://', adapter)

channel_cache = {}
cache_lock = threading.Lock()

IPHONE_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_2_1 like Mac OS X) AppleWebKit/605.1.55 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1'

CUSTOM_WEB_PLAYER = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>OnaTV - Live Sports Player</title>
    <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { background: #000; color: #fff; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; height: 100vh; overflow: hidden; display: flex; flex-direction: column; }
        
        #player-container { flex: 1; width: 100%; height: 100%; position: relative; display: flex; justify-content: center; align-items: center; background: #000; }
        video { width: 100%; height: 100%; object-fit: contain; outline: none; }

        .top-bar { position: absolute; top: 15px; left: 15px; right: 15px; z-index: 100; display: flex; justify-content: space-between; align-items: center; pointer-events: none; }
        .menu-btn { background: rgba(0, 0, 0, 0.7); border: 1px solid rgba(255, 255, 255, 0.2); color: #fff; padding: 10px 16px; border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 600; backdrop-filter: blur(8px); pointer-events: auto; transition: background 0.2s; }
        .menu-btn:hover { background: rgba(0, 123, 255, 0.8); border-color: #007bff; }
        .now-playing { background: rgba(0, 0, 0, 0.7); backdrop-filter: blur(8px); padding: 8px 16px; border-radius: 8px; font-size: 13px; color: #00e5ff; border: 1px solid rgba(255,255,255,0.1); }

        .sidebar-overlay { position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.6); z-index: 1000; display: none; backdrop-filter: blur(4px); }
        .sidebar-overlay.show { display: block; }
        .sidebar { position: fixed; top: 0; left: -360px; width: 360px; height: 100%; background: #121620; border-right: 1px solid #1e2638; display: flex; flex-direction: column; z-index: 1001; transition: left 0.3s ease; box-shadow: 5px 0 25px rgba(0,0,0,0.8); }
        .sidebar.show { left: 0; }
        .sidebar-header { padding: 20px; border-bottom: 1px solid #1e2638; display: flex; justify-content: space-between; align-items: center; font-size: 15px; font-weight: 700; color: #fff; }
        .close-btn { background: none; border: none; color: #aaa; font-size: 22px; cursor: pointer; }
        .close-btn:hover { color: #fff; }
        .channel-list { flex: 1; overflow-y: auto; padding: 15px; }
        
        .channel-card { background: #1a202c; border: 1px solid #2d3748; padding: 12px 15px; border-radius: 8px; margin-bottom: 8px; cursor: pointer; transition: all 0.2s ease; display: flex; align-items: center; justify-content: space-between; }
        .channel-card:hover { background: #2b3649; border-color: #00e5ff; }
        .channel-card.active { background: linear-gradient(135deg, #0072ff, #00c6ff); border-color: #00c6ff; font-weight: bold; }
        .channel-title { font-size: 13px; color: #e2e8f0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 220px; }
        .channel-badge { font-size: 10px; background: rgba(0,229,255,0.15); color: #00e5ff; padding: 2px 6px; border-radius: 4px; }
        .channel-card.active .channel-badge { background: rgba(255,255,255,0.25); color: #fff; }
    </style>
</head>
<body>
    <div class="top-bar">
        <button class="menu-btn" onclick="toggleSidebar()">☰ Choose Match / Channel</button>
        <div class="now-playing" id="nowPlaying">Select a match</div>
    </div>

    <div id="player-container">
        <video id="video" controls autoplay playsinline></video>
    </div>

    <div class="sidebar-overlay" id="overlay" onclick="toggleSidebar()"></div>
    <div class="sidebar" id="sidebar">
        <div class="sidebar-header">
            <span>⚽ Live Matches & Channels</span>
            <button class="close-btn" onclick="toggleSidebar()">&times;</button>
        </div>
        <div class="channel-list" id="channelList">Loading live streams...</div>
    </div>

    <script>
        const video = document.getElementById('video');
        let hls;

        function toggleSidebar() {
            document.getElementById('sidebar').classList.toggle('show');
            document.getElementById('overlay').classList.toggle('show');
        }

        fetch('/playlist.m3u')
            .then(r => r.text())
            .then(data => {
                const list = document.getElementById('channelList');
                list.innerHTML = '';
                const lines = data.split('\\n');
                let firstUrl = '';
                let firstTitle = '';
                
                for (let i = 0; i < lines.length; i++) {
                    if (lines[i].startsWith('#EXTINF:')) {
                        const title = lines[i].split(',')[1] || 'Live Match';
                        const url = lines[i+1] ? lines[i+1].trim() : '';
                        if (url && url.startsWith('http')) {
                            if (!firstUrl) { firstUrl = url; firstTitle = title; }
                            const matchKey = url.split('/').pop().replace('.m3u8', '').toLowerCase();
                            const card = document.createElement('div');
                            card.className = 'channel-card';
                            card.innerHTML = `
                                <div>
                                    <div class="channel-title">${title}</div>
                                    <div class="channel-badge">${matchKey.toUpperCase()}</div>
                                </div>
                                <span style="color:#00e5ff;font-weight:bold">▶</span>
                            `;
                            card.onclick = () => {
                                document.querySelectorAll('.channel-card').forEach(c => c.classList.remove('active'));
                                card.classList.add('active');
                                document.getElementById('nowPlaying').innerText = title;
                                toggleSidebar();
                                playStream(url);
                            };
                            list.appendChild(card);
                        }
                    }
                }
                
                if (firstUrl) {
                    const firstCard = list.querySelector('.channel-card');
                    if (firstCard) {
                        firstCard.classList.add('active');
                        document.getElementById('nowPlaying').innerText = firstTitle;
                        playStream(firstUrl);
                    }
                }
            });

        function playStream(url) {
            if (Hls.isSupported()) {
                if (hls) hls.destroy();
                hls = new Hls({ enableWorker: true, lowLatencyMode: true });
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

@app.route('/sirtv')
def sirtv_proxy():
    match_id = request.args.get('match', '4741922')
    sirtv_url = f"https://n2.sirtv.info/hard/2908c7d4425d87350.html?match={match_id}"
    try:
        r = session.get(sirtv_url, headers={'User-Agent': IPHONE_UA}, timeout=5, verify=False)
        return Response(r.content, status=200, content_type='text/html')
    except Exception as e:
        return f"Error loading SirTV match: {str(e)}", 500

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
    sources = [
        'https://sportsonline.st/prog.txt',
        'https://sportsoonline.click/247.txt',
    ]

    m3u_lines = ['#EXTM3U']
    seen_channels = set()

    for src_url in sources:
        try:
            r = session.get(src_url, headers={'User-Agent': IPHONE_UA}, timeout=3, verify=False)
            for line in r.text.splitlines():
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
def custom_player_ui():
    return CUSTOM_WEB_PLAYER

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
