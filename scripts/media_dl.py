# Download + decrypt iLink image/video media. Returns (saved_path, [frame_paths]).
import base64, os, subprocess, urllib.request, urllib.parse
CDN="https://novac2c.cdn.weixin.qq.com/c2c/download"
def parse_key(media, aeskey_hex=None):
    raw=(media or {}).get("aes_key")
    if raw:
        b=base64.b64decode(raw)
        if len(b)==16: return b
        if len(b)==32: return bytes.fromhex(b.decode())
    if aeskey_hex:
        h=aeskey_hex.strip()
        if len(h)==32: return bytes.fromhex(h)
        b=base64.b64decode(h)
        if len(b)==16: return b
        if len(b)==32: return bytes.fromhex(b.decode())
    raise ValueError("no usable aes key")
def _fetch_curl(url):
    # curl fallback: urllib stalls mid-stream on this CDN (IncompleteRead at
    # ~60%, seen 2026-12-02 and twice on 2026-12-05 for a 105 KB image),
    # while curl with resume+retry finishes the same download first pass.
    import tempfile
    expected=None
    try:
        h=subprocess.run(["curl","-sS","-I","-L","--max-time","30",url],
                         capture_output=True, text=True, timeout=60)
        for line in h.stdout.splitlines():
            if line.lower().startswith("content-length:"):
                expected=int(line.split(":",1)[1].strip()); break
    except Exception:
        expected=None
    fd, tmp=tempfile.mkstemp(prefix="media_dl_")
    os.close(fd)
    try:
        r=subprocess.run(["curl","-sS","-L","-C","-","--retry","5","--retry-all-errors",
                          "--max-time","120",
                          "-A","Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                          "-o",tmp,url],
                         capture_output=True, text=True, timeout=180)
        if r.returncode!=0:
            raise IOError(f"curl exit {r.returncode}: {r.stderr.strip()[:200]}")
        data=open(tmp,"rb").read()
        if expected is not None and len(data)!=expected:
            raise IOError(f"short read {len(data)}/{expected} (curl)")
        return data
    finally:
        try: os.unlink(tmp)
        except OSError: pass
def fetch(media):
    url=(media or {}).get("full_url")
    if not url:
        eqp=(media or {}).get("encrypt_query_param")
        url=CDN+"?encrypted_query_param="+urllib.parse.quote(eqp, safe="")
    import time
    last=None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data=r.read()
                exp=r.headers.get("Content-Length")
                if exp is not None and len(data)!=int(exp):
                    raise IOError(f"short read {len(data)}/{exp}")
                return data
        except Exception as e:
            last=e; time.sleep(2*(attempt+1))
    try:
        return _fetch_curl(url)
    except Exception as e:
        raise last if last is not None else e
def decrypt(cipher, key):
    from Crypto.Cipher import AES
    plain=AES.new(key, AES.MODE_ECB).decrypt(cipher)
    pad=plain[-1]
    if 1<=pad<=16: plain=plain[:-pad]
    return plain
def ext_for(data):
    if data[:3]==b"\xff\xd8\xff": return ".jpg"
    if data[:8]==b"\x89PNG\r\n\x1a\n": return ".png"
    if data[4:8]==b"ftyp": return ".mp4"
    if data[:4]==b"GIF8": return ".gif"
    if data[:4]==b"RIFF": return ".webp"
    return ".bin"
def download_item_media(kind, item, outdir, mid):
    field="image_item" if kind=="image" else "video_item"
    it=item.get(field) or {}
    media=it.get("media") or {}
    key=parse_key(media, it.get("aeskey"))
    data=decrypt(fetch(media), key)
    ext=ext_for(data)
    if kind=="video" and ext==".bin": ext=".mp4"
    path=os.path.join(outdir, mid+ext)
    open(path,"wb").write(data)
    frames=[]
    if kind=="video":
        fdir=os.path.join(outdir, mid+"_frames"); os.makedirs(fdir, exist_ok=True)
        subprocess.run(["ffmpeg","-y","-v","error","-i",path,"-vf","fps=1,scale=480:-1","-frames:v","6",os.path.join(fdir,"f%02d.jpg")], timeout=60)
        frames=sorted(os.path.join(fdir,f) for f in os.listdir(fdir) if f.endswith(".jpg"))
    return path, frames
