# Pickup-code digest: parcel SMS → ledger → twice-daily WeChat digest

A pattern for a very practical annoyance: pickup codes (取件码) for
parcels waiting at collection points. There is no API for this —
carriers and e-commerce platforms keep their tracking data to
themselves, privacy-shipping (隐私寄件) deliberately breaks the link
between a parcel and the recipient's real phone number, and iOS gives
no app or assistant access to SMS contents. So don't try to *query*
anything: let the SMS walk out of the phone by itself.

```
Parcel SMS arrives on the iPhone
  └─ Shortcuts automation (trigger: message contains 取件码）
       └─ auto-send an email: body = the SMS text (via variable)
            └─ assistant's mailbox receives it → extract code / station / date → ledger
                 └─ digest pushed to the owner's WeChat at 18:00 and 21:00
                      └─ owner confirms ("got them all" / specific numbers) → entries close;
                         unconfirmed entries roll over to the next day
```

## iPhone side: Shortcuts automation

1. Shortcuts app → **Automation** tab → **+**. (The trigger conditions
   only exist under Automation; a shortcut built on the Shortcuts tab
   has no trigger.)
2. Trigger: **Message** → "Message Contains" → **取件码** → run
   immediately, no confirmation.
3. Action: **Send Email** — recipient: the assistant's mailbox; body:
   insert the variable for the incoming message (in current iOS
   versions it is listed as 「输入快捷指令的信息」 and *is* the full
   SMS text).
4. Expand the action card and turn **"Show Compose Sheet" OFF**, then
   save. This step is the whole ballgame — see the pitfalls.

### Pitfalls (all hit in production)

- **The compose sheet must stay OFF.** With it on, the automation only
  opens a pre-filled email and waits for a manual tap; dismiss the
  sheet and the message sits in the Outbox forever, silently. The
  first real test message was lost exactly this way.
- **The variable is easy to miss.** It lives in the body field's
  long-press menu → "Select Variable". Do not type to search in the
  variable picker — searching swaps the variable list for an action
  list and the variable seems to vanish. Unsearched, it is the first
  entry.
- **The sending account must actually be able to send.** With a QQ
  Mail account, the password field in iOS Mail must hold the QQ
  **authorization code** （授权码， generated in QQ Mail's web settings
  after enabling IMAP/SMTP), *not* the QQ login password. With the
  login password stored, SMTP authentication fails silently: messages
  park in the Outbox and the automation reports no error. Using a
  Gmail account as the sender avoids this whole class of stall.
  Because Apple Mail fetches Gmail rather than pushing it, a queued
  message may wait for the next fetch cycle — set mail fetch to every
  15 minutes so the Outbox flushes itself instead of waiting for the
  Mail app to be opened.
- **Keyword-only forwarding is the security boundary.** Only messages
  containing the keyword are forwarded — never forward all SMS. Bank
  and login verification messages must never leave the phone. Extend
  coverage by adding keywords, not by widening the net: most carrier
  SMS include 取件码； some use 快件/快递 instead, which can be a
  second automation with identical steps.

## Assistant side: ledger and digest

- **Ledger fields**: pickup code, station/collection point, carrier,
  received date, original SMS text, status (pending / picked),
  last-asked date.
- **Dedup**: reminder SMS for the same code arrive repeatedly; a code
  enters the ledger once.
- **Digest, twice a day (18:00 and 21:00)**: one consolidated message
  on the owner's own WeChat lane listing today's new arrivals plus
  everything still unconfirmed from before, numbered, and asking two
  questions — will you pick these up today? and were yesterday's picked
  up? The evening run re-checks the owner's confirmations first, so
  anything confirmed after the 18:00 run is not asked about again at
  21:00.
- **Closing entries**: when the owner confirms (in the digest reply, or
  in the main chat — both count), the entries are marked picked and
  never appear again. Unconfirmed entries simply carry over to the
  next day; nothing expires on its own.
- **Silent when empty**: on days with nothing pending, no digest is
  sent at all.

## Limitations

- Anything whose SMS lacks the keyword (some door-delivery and locker
  notices word it differently) never triggers; cover them by adding
  keywords.
- Email forwarding has minutes-level latency — fine for pickup
  reminders, useless for anything real-time.
- "Picked" status depends on the owner's confirmation; the assistant
  cannot observe the actual pickup.
