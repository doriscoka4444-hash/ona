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
    <title>OnaTV - Full HD Live Sports</title>
    <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { background: #0a0c10; color: #fff; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; min-height: 100vh; }
        
        body.direct-match-mode { height: 100vh; overflow: hidden; display: flex; }
        body.direct-match-mode #dashboard-view { display: none !important; }
        body.direct-match-mode #fullscreen-player-view { display: flex !important; width: 100vw; height: 100vh; background: #000; }
        
        #fullscreen-player-view { display: none; width: 100vw; height: 100vh; background: #000; justify-content: center; align-items: center; position: relative; }
        video, iframe { width: 100%; height: 100%; border: none; outline: none; background: #000; }

        .back-btn { position: absolute; top: 15px; left: 15px; z-index: 100; background: rgba(0, 0, 0, 0.7); border: 1px solid rgba(255, 255, 255, 0.2); color: #fff; padding: 8px 14px; border-radius: 6px; text-decoration: none; font-size: 13px; backdrop-filter: blur(8px); transition: background 0.2s; }
        .back-btn:hover { background: #007bff; border-color: #007bff; }

        #dashboard-view { max-width: 900px; margin: 0 auto; padding: 25px 15px; }
        header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 20px; border-bottom: 1px solid #1e2638; padding-bottom: 15px; }
        .logo { font-size: 22px; font-weight: bold; color: #00e5ff; display: flex; align-items: center; gap: 10px; }
        .live-tag { background: #ff0055; color: #fff; font-size: 11px; font-weight: bold; padding: 3px 8px; border-radius: 4px; text-transform: uppercase; animation: pulse 1.5s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }

        /* SirTV Full HD Launcher Box */
        .sirtv-box { background: linear-gradient(135deg, #121620, #1a202c); border: 1px solid #00e5ff; padding: 18px; border-radius: 12px; margin-bottom: 25px; box-shadow: 0 4px 20px rgba(0,229,255,0.15); }
        .sirtv-header { font-size: 15px; font-weight: bold; color: #00e5ff; margin-bottom: 12px; display: flex; align-items: center; gap: 8px; }
        .sirtv-input-group { display: flex; gap: 10px; }
        .sirtv-input { flex: 1; background: #0f1219; border: 1px solid #2d3748; padding: 12px 16px; border-radius: 8px; color: #fff; font-size: 14px; outline: none; }
        .sirtv-input:focus { border-color: #00e5ff; }
        .sirtv-btn { background: linear-gradient(135deg, #0072ff, #00c6ff); color: #fff; font-weight: bold; border: none; padding: 12px 22px; border-radius: 8px; cursor: pointer; font-size: 14px; transition: transform 0.2s; }
        .sirtv-btn:hover { transform: translateY(-1px); }

        .section-title { font-size: 16px; font-weight: 700; color: #94a3b8; margin: 20px 0 12px 0; text-transform: uppercase; letter-spacing: 0.5px; }

        .matches-grid { display: flex; flex-direction: column; gap: 12px; }
        .match-card { background: #121620; border: 1px solid #1e2638; padding: 16px 20px; border-radius: 10px; display: flex; align-items: center; justify-content: space-between; transition: all 0.2s ease; }
        .match-card:hover { border-color: #00e5ff; background: #171d2b; }
        .match-info { display: flex; flex-direction: column; gap: 6px; }
        .match-title { font-size: 15px; font-weight: 600; color: #f1f5f9; }
        .match-badge { font-size: 11px; background: rgba(0, 229, 255, 0.12); color: #00e5ff; padding: 3px 8px; border-radius: 4px; width: max-content; font-weight: 600; }
        
        .actions { display: flex; align-items: center; gap: 10px; }
        .action-btn { padding: 9px 16px; border-radius: 6px; font-size: 13px; font-weight: 600; cursor: pointer; border: none; transition: all 0.2s; display: inline-flex; align-items: center; gap: 6px; text-decoration: none; }
        .btn-play { background: #007bff; color: #fff; }
        .btn-play:hover { background: #0056b3; }
        .btn-copy { background: #28a745; color: #fff; }
        .btn-copy:hover { background: #1e7e34; }
    </style>
</head>
<body>

    <div id="fullscreen-player-view">
        <a href="/" class="back-btn">← All Matches</a>
        <div id="player-target" style="width:100%;height:100%;"></div>
    </div>

    <div id="dashboard-view">
        <header>
            <div class="logo">⚽ OnaTV Live Sports <span class="live-tag">LIVE</span></div>
            <a href="/playlist.m3u" target="_blank" style="color:#00e5ff; font-size:13px; text-decoration:none;">📋 Download .M3U Playlist</a>
        </header>

        <!-- SirTV Full HD Match Launcher -->
        <div class="sirtv-box">
            <div class="sirtv-header">🔥 SirTV / USirTV Match Launcher</div>
            <div class="sirtv-input-group">
                <input type="text" id="sirtvIdInput" class="sirtv-input" placeholder="Enter Match ID (e.g. 4741928, 4741926, 4741922)">
                <button class="sirtv-btn" onclick="launchSirTV()">▶ Play Match</button>
            </div>
        </div>

        <div class="section-title">📺 24/7 Live Channels & All Today/Tomorrow Matches</div>
        <div class="matches-grid" id="matchesList">Loading live schedule...</div>
    </div>

    <script>
        const urlParams = new URLSearchParams(window.location.search);
        const matchParam = urlParams.get('match') || urlParams.get('ch') || urlParams.get('id');

        if (matchParam) {
            document.body.classList.add('direct-match-mode');
            if (matchParam.startsWith('sirtv_') || !isNaN(matchParam)) {
                const sirtvId = matchParam.replace('sirtv_', '');
                playSirTVFullscreen(`/sirtv?match=${sirtvId}`);
            } else {
                playFullscreenStream(`/${matchParam}.m3u8`);
            }
        } else {
            loadMatchesDashboard();
        }

        function launchSirTV() {
            const val = document.getElementById('sirtvIdInput').value.trim();
            if (!val) return alert('Please enter a valid Match ID!');
            const matchId = val.replace('sirtv_', '');
            window.location.href = `/?match=sirtv_${matchId}`;
        }

        function loadMatchesDashboard() {
            fetch('/playlist.m3u')
                .then(r => r.text())
                .then(data => {
                    const list = document.getElementById('matchesList');
                    list.innerHTML = '';
                    const lines = data.split('\\n');
                    
                    for (let i = 0; i < lines.length; i++) {
                        if (lines[i].startsWith('#EXTINF:')) {
                            const title = lines[i].split(',')[1] || 'Live Match';
                            const url = lines[i+1] ? lines[i+1].trim() : '';
                            if (url && url.startsWith('http')) {
                                let matchKey = '';
                                if (url.includes('/sirtv?match=')) {
                                    const mId = url.split('match=').pop();
                                    matchKey = `sirtv_${mId}`;
                                } else {
                                    matchKey = url.split('/').pop().replace('.m3u8', '').toLowerCase();
                                }

                                const directLink = `${window.location.origin}/?match=${matchKey}`;
                                
                                const card = document.createElement('div');
                                card.className = 'match-card';
                                card.innerHTML = `
                                    <div class="match-info">
                                        <div class="match-title">${title}</div>
                                        <div class="match-badge">STREAM ID: ${matchKey.toUpperCase()}</div>
                                    </div>
                                    <div class="actions">
                                        <a href="${directLink}" class="action-btn btn-play">▶ Play Fullscreen</a>
                                        <button class="action-btn btn-copy" onclick="copyLink('${directLink}', this)">🔗 Copy Match Link</button>
                                    </div>
                                `;
                                list.appendChild(card);
                            }
                        }
                    }
                });
        }

        function copyLink(link, btn) {
            navigator.clipboard.writeText(link);
            const orig = btn.innerHTML;
            btn.innerHTML = '✅ Copied!';
            setTimeout(() => btn.innerHTML = orig, 1500);
        }

        function playFullscreenStream(url) {
            const target = document.getElementById('player-target');
            target.innerHTML = '<video id="video" controls autoplay playsinline style="width:100%;height:100%;"></video>';
            const video = document.getElementById('video');
            if (Hls.isSupported()) {
                const hls = new Hls({ enableWorker: true, lowLatencyMode: true });
                hls.loadSource(url);
                hls.attachMedia(video);
                hls.on(Hls.Events.MANIFEST_PARSED, () => video.play());
            } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
                video.src = url;
                video.play();
            }
        }

        function playSirTVFullscreen(iframeUrl) {
            const target = document.getElementById('player-target');
            target.innerHTML = `<iframe src="${iframeUrl}" allowfullscreen style="width:100%;height:100%;border:none;"></iframe>`;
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
    match_id = request.args.get('match', '4741928')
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

    # Parse primary sources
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

    # Parse USirTV matches automatically
    usirtv_urls = ['https://usirtv.com/', 'https://usirtv.com/tomorrow']
    for u in usirtv_urls:
        try:
            r = session.get(u, headers={'User-Agent': IPHONE_UA}, timeout=3, verify=False)
            m_links = re.findall(r'href=["\'](?:https://siretv\.kora-live\.app/\?m=|/matches/[^"\']*-)(\d+)["\']', r.text)
            for m_id in m_links:
                key = f'sirtv_{m_id}'
                if key not in seen_channels:
                    seen_channels.add(key)
                    title = f"USirTV Live Match {m_id}"
                    proxy_url = f"{scheme}://{forward_host}/sirtv?match={m_id}"
                    m3u_lines.append(f'#EXTINF:-1 tvg-id="{title}" tvg-name="{title}",{title}')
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
