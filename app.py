from flask import Flask, request, Response
import urllib.request
import urllib.parse
import re
import base64
import json
import ssl
import time

ctx = ssl._create_unverified_context()
app = Flask(__name__)
channel_cache = {}

def decode_econfig(d):
    s31 = [2, 0, 3, 1]
    n = 4
    d += '=' * (-len(d) % 4)
    d_str = base64.b64decode(d).decode('utf-8', errors='ignore')
    part_len = len(d_str) // n
    parts = [d_str[i*part_len:(i+1)*part_len] for i in range(n)]
    a44 = [''] * 4
    for i in range(len(s31)):
        p = str(parts[i])
        p2 = p[:3] + p[4:]
        p2 += '=' * (-len(p2) % 4)
        a44[s31[i]] = base64.b64decode(p2).decode('utf-8', errors='ignore')
    return json.loads(base64.b64decode(''.join(a44)).decode('utf-8', errors='ignore'))

def get_stream_info(page_url):
    now = time.time()
    if page_url in channel_cache and (now - channel_cache[page_url]['time']) < 180:
        return channel_cache[page_url]

    urls = [page_url]
    if not page_url.startswith('http'):
        ch = re.search(r'([a-z0-9_]+)\.m3u8$', page_url, re.IGNORECASE)
        if ch:
            c = ch.group(1)
            urls = [
                f"https://sportsoonline.click/channels/hd/{c}.php",
                f"https://sportsoonline.click/channels/bra/{c}.php",
                f"https://sportsoonline.click/channels/pt/{c}.php",
                f"https://sportsonliinne.click/channels/hd/{c}.php"
            ]

    for u in urls:
        try:
            req1 = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
            html1 = urllib.request.urlopen(req1, context=ctx, timeout=6).read().decode('utf-8', errors='ignore')
            iframe = re.search(r'iframe\s+src="([^"]+)"', html1).group(1)

            req2 = urllib.request.Request(iframe, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://sportsoonline.click/'})
            html2 = urllib.request.urlopen(req2, context=ctx, timeout=6).read().decode('utf-8', errors='ignore')
            m = re.search(r"window\._econfig\s*=\s*'([^']+)'", html2).group(1)

            config = decode_econfig(m.replace('\n', '').strip())
            stream_url = config.get('stream_url_nop2p') or config.get('stream_url')
            parsed = urllib.parse.urlparse(stream_url)
            base_ts = parsed.scheme + "://" + parsed.netloc + parsed.path[:parsed.path.rfind('/')] + "/"

            info = {'stream_url': stream_url, 'referer': iframe, 'base_ts': base_ts, 'query': parsed.query, 'time': now}
            channel_cache[page_url] = info
            return info
        except:
            continue
    raise Exception("Channel offline")

@app.route('/ts')
def proxy_ts():
    ts_url = request.args.get('url')
    ref = request.args.get('ref')
    req = urllib.request.Request(ts_url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': ref})
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
            return Response(resp.read(), status=200, content_type=resp.headers.get('Content-Type', 'video/mp2t'))
    except Exception as e:
        return str(e), 500

@app.route('/playlist.m3u')
def playlist():
    host = request.headers.get('X-Forwarded-Host', request.host)
    try:
        req = urllib.request.Request('https://sportsoonline.click/247.txt', headers={'User-Agent': 'Mozilla/5.0'})
        text = urllib.request.urlopen(req, context=ctx, timeout=8).read().decode('utf-8', errors='ignore')
        m3u_lines = ["#EXTM3U"]
        for line in text.splitlines():
            if 'http' in line:
                parts = line.split(' - ') if ' - ' in line else line.split(' | ')
                if len(parts) >= 2:
                    title, link = parts[0].strip(), parts[1].strip()
                    m = re.search(r'/channels/([a-z0-9_]+)/([a-z0-9_]+)\.php', link)
                    if m:
                        m3u_lines.append(f'#EXTINF:-1,{title}')
                        m3u_lines.append(f'https://{host}/{m.group(1)}/{m.group(2)}.m3u8')
        return Response('\n'.join(m3u_lines), status=200, content_type='application/vnd.apple.mpegurl')
    except Exception as e:
        return f"#EXTM3U\n# Error: {e}", 500

@app.route('/')
@app.route('/<path:path>')
def proxy(path=''):
    if path == 'test':
        return "OK", 200
    try:
        page_url = request.args.get('url') or (path if path else "https://sportsoonline.click/channels/hd/hd1.php")
        info = get_stream_info(page_url)
        
        req = urllib.request.Request(info['stream_url'], headers={'User-Agent': 'Mozilla/5.0', 'Referer': info['referer']})
        with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
            content = resp.read().decode('utf-8', errors='ignore')
            host = request.headers.get('X-Forwarded-Host', request.host)
            new_lines = []
            for line in content.splitlines():
                if line.strip().endswith('.ts') or '.ts?' in line:
                    ts = urllib.parse.urljoin(info['base_ts'], line.strip())
                    if info['query']: ts += ('&' if '?' in ts else '?') + info['query']
                    new_lines.append(f"https://{host}/ts?url={urllib.parse.quote(ts)}&ref={urllib.parse.quote(info['referer'])}")
                elif '#EXT-X-KEY' in line:
                    def rep(m):
                        k = urllib.parse.urljoin(info['base_ts'], m.group(1))
                        if info['query']: k += ('&' if '?' in k else '?') + info['query']
                        return f'URI="https://{host}/ts?url={urllib.parse.quote(k)}&ref={urllib.parse.quote(info['referer'])}"'
                    new_lines.append(re.sub(r'URI="([^"]+)"', rep, line))
                else:
                    new_lines.append(line)
            return Response('\n'.join(new_lines), status=200, content_type='application/vnd.apple.mpegurl')
    except Exception as e:
        return f"Error: {e}", 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
