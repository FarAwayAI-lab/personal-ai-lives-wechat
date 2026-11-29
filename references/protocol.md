# iLink protocol reference (as reverse-engineered in production, 2026-11)

The WeChat **ClawBot plugin** gateway ("iLink") is a pure HTTP/JSON API at
`https://ilinkai.weixin.qq.com`. It gives a bot identity inside WeChat 1-to-1
private chat. The bot cannot initiate a conversation: it can only reply,
using the `context_token` of a prior incoming message from that user.

## Auth

Every bot API call needs headers:

```
Content-Type: application/json
Authorization: Bearer <bot_token>
AuthorizationType: ilink_bot_token
X-WECHAT-UIN: <base64 of a random uint32, fresh per request>
```

`bot_token` comes from the QR login flow (see `scripts/login.py`). Store it
only in `accounts/<label>.json` with file mode 600. Never log it, never put
it in a repo, never paste it into a chat.

## Login

- `GET /ilink/bot/get_bot_qrcode?bot_type=3` → `{qrcode, qrcode_img_content}`
  (`qrcode_img_content` is the string to render as a QR image).
- `GET /ilink/bot/get_qrcode_status?qrcode=<id>` → poll; on
  `status == "confirmed"` the response carries `bot_token`, `ilink_bot_id`,
  `ilink_user_id`, `baseurl`.
- Token expiry shows up later as **errcode -14** on API calls. It cannot be
  refreshed; the user must scan a fresh QR code.

## Receiving: long poll

`POST /ilink/bot/getupdates` with body
`{"get_updates_buf": "<cursor>", "base_info": {"channel_version": "0.1.0"}}`.

- The response carries a new `get_updates_buf` and a `msgs` array.
- **Persist the new cursor to disk BEFORE handling the messages.** If the
  connection drops after the server advanced the cursor but before you saved
  it, the server redelivers the same messages on reconnect — the classic
  source of duplicate replies. (A persisted dedup registry is the second
  line of defence; see operations.md.)
- Each message has `from_user_id`, `context_token`, `message_id`,
  `create_time_ms`, `seq`, and an `item_list`.

## Item types

| type | meaning | payload key |
|-----:|---------|-------------|
| 1 | text | `text_item: {text}` |
| 2 | image | `image_item: {media, mid_size}` |
| 3 | voice | `voice_item: {media, encode_type, bits_per_sample, sample_rate, playtime, text}` |
| 5 | video | `video_item: {media, video_size}` |

Inbound notes:

- **Voice messages arrive with WeChat's own ASR transcript** in
  `voice_item.text` — use it directly; only fall back to downloading and
  transcribing when it is missing.
- Inbound `media` objects look like
  `{encrypt_query_param, aes_key, full_url}`. `aes_key` is base64 of the
  32-char hex form of a 16-byte AES key (sometimes raw 16 bytes — handle
  both). Media bytes on the CDN are AES-128-ECB encrypted with PKCS padding.
- Voice payloads are SILK_V3 with a leading `0x02` byte, typically
  16 kHz / 16-bit. `playtime` is in **milliseconds**.
- `encode_type` for voice is `4` (SILK).

## Sending

`POST /ilink/bot/sendmessage` with body:

```json
{"msg": {"to_user_id": "...", "client_id": "<uuid>", "message_type": 2,
         "message_state": 2, "context_token": "<from the incoming message>",
         "item_list": [ ... ]}}
```

Delivery semantics (learned the hard way):

- **`message_id` in the response is the only proof of delivery.**
- `{"ret": 0}` with **no** `message_id` is a *silent drop*: the gateway
  accepted the call and discarded the message. This happens with stale
  `context_token`s (e.g. after a bridge restart) and, for hours at a time,
  apparently at random per account. The practical fix is to always reply
  with the context from the **latest** incoming message, and to treat a
  fresh incoming message + a reply that returns a `message_id` as the
  recovery test.
- `ret: -2` ("prepare failed") also points at a stale/invalid context.
- A transport error ("Remote end closed connection without response") is
  **ambiguous**: the request may have arrived. See operations.md for the
  retry discipline this requires.

## Sending media (image / video / voice)

1. `POST /ilink/bot/getuploadurl` with
   `{filekey, media_type, to_user_id, rawsize, rawfilemd5, filesize,
   no_need_thumb: true, aeskey: <hex>, base_info}`.
   `media_type`: **1 = image, 2 = video, 3 = voice**. (4 hangs up the
   connection — don't use it.)
2. AES-128-ECB-encrypt the raw bytes with the random key you generated,
   POST them to the returned `upload_full_url` (or build
   `https://novac2c.cdn.weixin.qq.com/c2c/upload?encrypted_query_param=<upload_param>&filekey=<filekey>`).
   The response header `x-encrypted-param` is the media handle.
3. Send with `sendmessage`, item media object:
   `{"encrypt_query_param": <x-encrypted-param>,
     "aes_key": <base64 of the hex string of your key>, "encrypt_type": 1}`.
   - image: `{"type": 2, "image_item": {"media": ..., "mid_size": <encrypted size>}}`
   - video: `{"type": 5, "video_item": {"media": ..., "video_size": <encrypted size>}}`
   - voice: `{"type": 3, "voice_item": {"media": ..., "encode_type": 4,
     "bits_per_sample": 16, "sample_rate": 16000, "playtime": <ms>,
     "text": "<what the voice says>"}}`
     The audio must be SILK_V3 **with the 0x02 prefix**, encoded at
     **16 kHz** — a 24 kHz encode, or omitting `bits_per_sample` /
     `sample_rate`, gets accepted (a `message_id` is issued) but never
     renders on the phone. Encode PCM→SILK with the `pilk` pip package
     (`pilk.encode(pcm_path, silk_path, 16000, 24000)`), then prepend
     `b"\x02"`. **Do not** install the PyPI package named `pysilk`
     (0.0.1 is an empty placeholder); `pilk` is the working library.
     Always verify a new media type end-to-end with a human looking at
     the phone — a `message_id` alone proved nothing for voice.
   - **⚠️ Outbound voice does not actually work (verified 2026-11-30).**
     The gateway accepts voice sends and returns a `message_id`, but the
     message is never delivered to the phone. Proven by control tests:
     re-sending a genuine, client-produced voice file byte-for-byte
     through this path also never arrived, as did a 16 kHz encode and a
     variant mirroring the inbound media structure exactly (no
     `encrypt_type`, no `text`). Treat this as a platform restriction on
     bots sending voice. Fallback that does work: embed the audio in a
     short video (static cover image + AAC audio) and send it as video —
     the recipient taps play and hears the voice. Keep `send_voice.py`
     only as a record of the attempt.

## Typing indicator

- `POST /ilink/bot/getconfig` `{ilink_user_id, context_token}` →
  `typing_ticket` (cache it per user).
- `POST /ilink/bot/sendtyping` `{ilink_user_id, typing_ticket, status: 1}`
  shows "正在输入…" while the agent composes a slow reply.

## Limits

- 1-to-1 private chat only; no group chat, no proactive messages (a fresh
  `context_token` from an incoming message is required to send anything).
- The gateway connection is flaky: expect frequent
  `Remote end closed connection` errors on both polls and sends. Design
  for it (operations.md), don't be surprised by it.
