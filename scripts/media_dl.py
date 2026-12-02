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
    raise last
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
