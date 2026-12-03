# personal-ai-lives-wechat

让你的个人 AI 像一个活人一样住进微信：扫一次码，它就出现在你的通讯录里 —— 会聊天、会主动关心你、记得你说过的话。文字、语音、图片、视频都行，还能同时接多个微信号、每个号严格隔离隐私。桥与 AI 本体解耦：任何个人 AI 都能入驻，不绑定任何一家模型或助手产品。

Let your personal AI live in WeChat like a real person: one QR scan and it appears in your contacts — chatting, checking in on you first, remembering what you said. Text, voice, image and video, for multiple accounts, each strictly isolated. The bridge is agent-agnostic: any personal AI can move in, no matter which model or assistant product powers it.

This repository is an agent **skill** (SKILL.md + working scripts + the operations playbook), distilled from a production deployment that ran four accounts for a family. It includes the parts that are usually learned the hard way:

- **Protocol reference** — endpoints, item types, media upload, the exact voice format (SILK, 16 kHz, `0x02` prefix) that actually renders on the phone.
- **Duplicate-proof reply pipeline** — atomic claim-before-send, ambiguous-failure discipline, ETA claim markers, wake suppression, a persisted dedup registry.
- **Latency design** — local fast path for simple questions, keyword templates with information checklists, one reply lane per account.
- **Self-healing** — a 15-minute health check that restores the service after VM replacements and only speaks up when a human must rescan a QR code.

## Layout

- `SKILL.md` — the skill itself: architecture, setup, non-negotiable rules.
- `scripts/` — bridge, login, senders (text/media/voice), fast path, watchdog, hook and systemd templates.
- `references/` — `protocol.md`, `operations.md`, `lane-prompt.md`, `healthcheck.md`.

📖 [完整功能介绍](功能介绍.md) — 全部九大类功能，适合转发给朋友看。

## 一句话接入（把这句话发给你的 AI 助手）

```text
请打开 GitHub 仓库 https://github.com/FarAwayAI-lab/personal-ai-lives-wechat ，完整读一遍里面的 SKILL.md、scripts/ 和 references/，然后严格按它的步骤和 operations.md 里的规矩，在我的机器上把微信 iLink 桥完整搭起来：装好依赖（pycryptodome、qrcode、pilk 和 ffmpeg，千万别装 pysilk），逐个账号生成登录二维码让我用微信扫码、凭证只存进权限 600 的 accounts 文件且绝不打印或外泄，把 bridge.py 配成开机自启的常驻服务、每个账号配一条互不阻塞的独立回复通道和工人提示词，再挂上每 15 分钟自愈一次的健康检查（只在登录过期时才找我）和每分钟巡检的队列看门狗，全部搭好后陪我逐个账号实测文字、长任务、图片和语音收发，其中语音发送以"语音小视频"为准（微信不开放机器人发原生语音条，接口收下也不投递），必须让我在手机上亲眼看到那个小视频、亲耳听到声音能播放才算通过。
```

## Quick start

```bash
pip install pycryptodome qrcode pilk   # plus ffmpeg for video frames
cp -r scripts/ /opt/weixin-ilink && cd /opt/weixin-ilink
python3 login.py main                  # scan the QR with WeChat
# install weixin-ilink-bridge.service, start it, wire a wake hook per account
```

Then read `references/operations.md` before going live — every rule in it corresponds to a real incident.

## Security

Bot tokens live only in `accounts/<label>.json` (mode 600). They are never logged, committed, or pasted into chats. The `.gitignore` here excludes all runtime state (credentials, queues, logs, media) — keep it that way.

## License

MIT
