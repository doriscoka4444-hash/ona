from flask import Flask, request, Response
import urllib.request
import ssl

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

app = Flask(__name__)

@app.route('/')
def proxy():
    target_url = request.args.get('url')
    ref = request.args.get('ref', 'https://sportsonliinne.click/')
    if not target_url:
        return "Missing url", 400

    req = urllib.request.Request(
        target_url,
        headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
            'Referer': ref
        }
    )
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
            data = resp.read()
            return Response(data, status=200, content_type=resp.headers.get('Content-Type', 'video/mp2t'))
    except Exception as e:
        return str(e), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
