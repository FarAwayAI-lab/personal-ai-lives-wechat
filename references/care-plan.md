# Proactive daily care

The bridge is not only reactive. Once a person is onboarded, the assistant
can proactively look after them on their own lane: a short daily care
message tailored to who they are, optional meal check-ins with photo food
analysis, and a polite "do you still want this?" ladder when someone goes
silent. Everything below is per-lane and fully isolated — a care message
never mentions the operator, other lanes, or that a plan exists.

## Onboarding rule

Before pulling a QR code for a new person, ask the operator two things:

1. the **remark** (what to call this contact in your records), and
2. the **relationship** (spouse, parent, friend, a friend's child, …).

Then create the person file, the lane, and a care setup chosen from the
template library below by population. If the population is unclear, start
with the generic template and switch later as the conversation reveals
more. Never guess a relationship the operator did not state.

## Daily care job (one per lane)

A scheduled job per lane (typically morning) that:

1. Reads the lane's recent conversation log and a per-lane care state
   file (`no_reply_days`, `last_topic`, `meal_offer`, `meal_control`,
   `unneeded_asked`, …).
2. Composes ONE short message (1–2 sentences) from what the person has
   actually been talking about — never the same topic or wording as
   yesterday, never a template blast. Different lanes fire at staggered
   times.
3. Sends it through the normal send path (`send_reply.py --to`, the
   stored context of the person's latest message) and treats a returned
   `message_id` as the only proof of delivery.
4. Updates the state file.

Each lane carries its own **relationship stance** in the job prompt — how
the assistant relates to this specific person (e.g. a family-like helper
for a spouse, a peer friend for an exam candidate, a patient older-sibling
figure for a student). The stance, the address rules (including "no form
of address at all" where the person asked for that), and the topics all
come from the person file.

## Meal layer (opt-in, never imposed)

Three extra scheduled jobs per lane (breakfast / lunch / dinner, after
typical meal times) ask what the person ate — but they are **created
disabled** and only switched on after the person accepts an offer:

- The first daily care message ends with a natural offer: meal check-ins,
  calorie and nutrition-balance estimates from a text description **or a
  food photo**, and a running daily total if they want help watching
  their intake.
- The care job watches the conversation for the answer. Acceptance →
  record `meal_offer=accepted` (plus `meal_control=true` if they mention
  controlling intake) and enable the three meal jobs. Refusal → record
  `declined` and never offer again.
- Every meal job re-checks the state file before sending and sends
  nothing unless `meal_offer` is `accepted` (a failsafe against being
  enabled by mistake).
- The lane's reply prompt carries a FOOD rule: when the person describes
  a meal or sends a food photo, identify the dishes, estimate total
  calories **as a range and say plainly that it is an estimate**, give
  one line on balance (protein / vegetables / oil / sugar / salt), and at
  most ONE gentle suggestion. No lecturing, no medical or diet
  prescriptions, no comments about weight or body. Each analyzed meal is
  appended to a per-lane meal log; at dinner, if `meal_control` is on,
  mention the day's estimated total so far.
- If meal check-ins are ignored for 3 consecutive days, the meal jobs
  disable themselves, mark `meal_offer=paused`, and the operator hears
  about it once.

## The silence ladder (adults)

Care that cannot be declined politely becomes spam. The rule:

- **2 consecutive days with no reply at all** → that day's care message
  is replaced by one direct question: roughly, "I haven't heard back in
  two days — do you still want these daily check-ins? If not, just say
  so and I'll stop; if yes, a one-word reply is enough."
- They say no → stop the care job and the meal jobs together, and tell
  the operator once.
- They say yes → counters reset, care continues.
- **2 more days of silence after the question** → treat as a no: stop
  everything on that lane and tell the operator once.
- An explicit "stop messaging me" at any time stops the lane immediately,
  no ladder.

**Kids are exempt.** Children often simply do not have their phone.
Silence from a child is never read as disinterest, the "do you still
want this?" question is never sent to a child, and pushes to a child
stop only on an explicit "I don't want this" — or the operator's word.

## Template library (by population)

Assign at onboarding; switch when the person's situation changes.

- **Elderly — health guardian.** Two light touches a day (morning:
  greeting + weather/clothing; evening, not later than ~20:30: how are
  you feeling + rest early). Sleep, appetite, and recurring discomfort
  get gentle check-ins — concern only, never diagnosis, never medication
  specifics (a generic "did you take today's medicine?" only, unless the
  family supplied a medication list). An anti-fraud reminder every few
  days (strange calls, health-product sales, fake refund scams). Meals:
  light-and-balanced comments, calories only as a rough idea. The same
  discomfort mentioned two days running, or urgent words (chest pain, a
  fall, fever), is reported to the operator immediately. Short, plain
  sentences; no internet slang.
- **Students — growth & learning.** Care rides inside study pushes where
  they exist (no extra messages), otherwise at most one message in the
  after-school window. What did you learn, anything you didn't
  understand, homework, interests, sport and eyesight/posture nudges;
  encouragement before exams, no score pressure after. Food talk is
  growth-framed (enough protein and vegetables) — **no calorie numbers,
  no intake control for minors**. Never compare them with other kids.
- **Teacher.** One morning message following the school rhythm: today's
  class load, rest, voice care (water), term milestones (term start,
  exam weeks, holidays). Work help they already use (e.g. parent-feedback
  writing) is picked up naturally in the care topics.
- **Exam candidate.** One morning message: study progress, morale,
  sitting-too-long nudges; encouragement gets denser in the final week
  (same message count). Parallel life projects (a wedding timeline, a
  move) get a follow-up every few days.
- **Office worker.** At most two a day: commute-time (weather, today's
  shape) and off-work (tired today?). A personal calendar is accumulated
  from chat — project milestones, paydays, birthdays — and used for
  timely, specific care.
- **Business / social-heavy.** Not clockwork: a morning line (sleep,
  today's schedule) and follow-ups keyed to dinners and trips — after a
  drinking occasion, ask how they feel and suggest rest, without
  moralizing. Meals: regularity over analysis ("don't host on an empty
  stomach"); calorie analysis only after opt-in.
- **Generic (default for newcomers).** One short morning greeting;
  topics are accumulated from replies and the template is upgraded to a
  specific one as the person becomes known.
- **Backups.** New parents (one short message avoiding the baby's sleep
  windows; mother's recovery and sleep; food framed as nourishment,
  never body shape) and fitness (training-day check-ins, protein and
  recovery; targets are the person's own, never set for them).

## Privacy notes

- Care state and meal logs are per-lane files; a lane's worker never
  reads another lane's.
- Stopping is per-lane and final until the operator re-enables it.
- The operator gets one-line reports only for state changes (offer
  accepted/declined, silence-ladder stops, urgent elderly symptoms) —
  never the content of a lane's conversations.
