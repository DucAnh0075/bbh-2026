# ArbioOS

### The AI-first operating system for guest support. It knows every apartment and handles every case by itself.

From a Wi-Fi password to a broken boiler, ArbioOS helps the guest by phone or text. It calls the cleaner, the technician or the caretaker itself and keeps every responsible person updated until the problem is fixed. Nobody at Arbio has to step in between.

**Demo video:** `TBD` · **Prototype:** `TBD`

<!-- Screenshot: add docs/screenshot.png and uncomment
![ArbioOS dashboard](docs/screenshot.png)
-->

---

## The problem

When a guest has a problem today, it often lands on one person at Arbio. That person reads the whole conversation, writes tickets, sends them to cleaning, maintenance or the local team, and then chases all of them. It is slow, and the guest is still sitting in the apartment waiting.

Arbio's data is good. What is missing is the knowledge of **what to do next**: which steps, which person, when to escalate, what the guest is told. Today that lives in people's heads.

## Our principle: solved, not summarized

Every case ends with the problem fixed. A summary for the team is a by-product, not the result.

A case is only done when:

1. the fix is confirmed by the person who did it, and
2. the guest has been told and has confirmed.

A person at Arbio only steps in when the AI is not allowed to decide, for example above a compensation limit. The AI prepares everything and the person approves with one click. See [AI_POLICY.md](AI_POLICY.md).

## How a case gets solved

```mermaid
flowchart LR
    A[Guest calls<br/>or writes] --> B[Identify guest,<br/>booking, apartment]
    B --> C{Enough with<br/>Arbio's own data?}
    C -->|Yes| D[Answer and fix<br/>with the Lexikon]
    C -->|No| E[AI contacts the<br/>right person itself]
    E --> F[Technician, cleaner,<br/>caretaker, building<br/>management, owner]
    F --> G[AI confirms the fix<br/>and updates everyone]
    D --> H{Guest confirms?}
    G --> H
    H -->|Yes| I[Case closed,<br/>Lexikon updated]
    H -->|No| E
```

**Triage.** The AI first tries to solve the case with Arbio's own information: the Lexikon, the booking, the cleaning plan, the lock status. If something is missing, it gets it itself. It calls the technician for a time slot, asks the building management if the heating is down for the whole house, or checks the internet provider's outage page. Nobody at Arbio has to do the asking.

Then priority: safety first, then guests who cannot get in, families with small children, and how soon the next guest arrives.

## Features

### 1. Voice and text agent

The guest calls or writes, and the agent handles the whole case. It knows the apartment in detail: equipment and how it works, access, Wi-Fi, house rules, the history, the current booking and who is responsible for what. So it answers with the facts of exactly this flat, guides the guest through simple fixes and books whatever is needed. By phone or by text, in the guest's language.

How the agent talks to guests and which policies it follows (late check-out, extensions, deposit, pets and more) is in [GUEST_GUIDELINES.md](GUEST_GUIDELINES.md).

### 2. Apartment Lexikon

Every apartment has its own Lexikon. The agents read from it in every conversation.

- **Stay:** check-in, check-out, current and next guest
- **Access and Wi-Fi**
- **Responsible people:** cleaning, field ops, technicians, caretaker, building management, property manager, owner
- **Inventory and equipment,** with status
- **Technical details, house rules, internal notes**
- **Damage and repair history**
- **Tips nearby**

When something changes, the Lexikon changes too. If a router is replaced, the Wi-Fi entry is updated, so the next answer is right.

### 3. The right person, contacted directly

Solving the case for the guest is only half the job. The other half is everyone else who is responsible for the flat. The AI calls or emails each of them itself, tells them exactly what to do, and gets a confirmation back.

The cleaner knows the new cleaning time. The technician has the error code, the address and the access. The owner gets a short written update. Nobody at Arbio has to pass a message on.

| Who | From the Arbio data | How the AI reaches them |
|---|---|---|
| **Cleaning partners** | CleanCrew Berlin, Sauber & Co Wien | Phone call |
| **Field ops on site** | Sophie Wendt (Berlin), Stefan Huber (Vienna) | Phone call |
| **Technicians** | Haustechnik Kowalczyk (heating, Berlin), ElektroBlitz (electric, Berlin), Installateur Wagner (plumbing and heating, Vienna), Schädlingsfrei Wien (pest control), Malermeister Kunz (painter) | Phone call, email for quotes |
| **Caretaker** | Herr Novak, Hofgarten (weekday mornings) | Phone call |
| **Building management** | HV Brandl (Lindenhof), Kanalbogen Hausverwaltung (Kanalblick), Hausverwaltung Pichler & Söhne (Hofgarten) | Phone call or email |
| **Property managers** | Jonas Albrecht (Berlin), Katharina Gruber (Vienna) | Phone call, task in the dashboard |
| **Owners** | Lindenhof Grundbesitz (Frau Weiß), Mehmet Aksoy, Sabine Reiter, Herbert Lechner | In the name of property management, in each owner's preferred channel (email, phone or WhatsApp) |
| **Central Ops** | Felix Brandt (moves, calendar, extensions) | Task in the dashboard |
| **Guest Experience** | Priya Menon (compensation, reviews) | Approval request |
| **FinOps** | Nadia Rossi (deposits, claims, invoices) | Task in the dashboard |
| **Guest Communication** | Lena, Tomás, Aylin, Marek (night phone) | Live handover, if a human is needed |
| **Booking platforms** | Booking.com, Airbnb, Expedia, Vrbo | Message or damage claim |
| **Outside services** | Internet provider, emergency pharmacy, emergency services | Status check or a clear instruction to the guest |

The Lexikon also stores each person's rules. For example: Frau Weiß wants a call before any repair over 300 EUR. Herr Lechner wants to know before anyone enters his flat. Mr Aksoy prefers WhatsApp.

Every call and every message is logged on the case. The rules per case type are in [PLAYBOOKS.md](PLAYBOOKS.md).

### 4. Damage and 3D

Every apartment has a 3D model of how it should look. When a cleaner finds damage, they report it with a scan or photos. The AI then:

1. compares it with the reference and names the object, the damage and whether it is new,
2. places it as a point in the 3D model,
3. files the claim against the deposit before it is released,
4. informs the owner through property management,
5. books the repair or deep clean before the next guest.

### 5. The dashboard

One screen per story. Keys 1 to 5 switch between them.

| Tab | What you see |
|---|---|
| **Live** | The guest conversation (call or chat) on the left. On the right the case: urgency with reason, the chosen path with costs, and the ticket tree per team. New, changed and withdrawn tickets are animated. |
| **Departments** | The same cases from each team's view: Guest Communication, Property Management, Guest Experience, Central Ops, technician, cleaning, stock, FinOps, and the guest. Approvals above a limit are one click here. |
| **Books** | Every cost and every reversal next to its original. Stock levels. Nothing is deleted. |
| **Watchers** | Problems found before anyone reported them: double bookings, unanswered guests, low lock batteries, open payments, outdated knowledge, forgotten promises, unread mails. |
| **Apartments** | The Lexikon of every apartment: guest now and booking chain, latest messages, knowledge (unit, building, property, city), FAQs and team notes, check-in steps and locks with battery, equipment with status, cleaning and repair plan, related mails, open cases. Plus all 14 Arbio situations, the team and the ops mailbox. |

Access codes and Wi-Fi passwords are never shown. They are masked as •••• everywhere, also inside free text.

## Coverage of the Arbio data pack

We built against the full data pack, not a subset. Every file is used by the pipeline and can be found in the dashboard. Every situation can be replayed event by event.

### Every file

| File | Used for | Where in the dashboard |
|---|---|---|
| `units.json`, `properties.json` | Apartments with inherited data (city → property → building → unit), equipment status, heating and hot water type, check-in steps | Apartments → card and Lexikon |
| `reservations.json` | Who is in which flat when, booking chain, next arrival, payment state, channel | Apartments → Overview; Live → guest |
| `conversations.json` | Guest history, earlier reports, promises in old chats | Apartments → latest messages; Watchers |
| `knowledge.json` | Answers and rules, with author and date; conflicts between sources | Apartments → Knowledge |
| `people.json` | Who is responsible and available right now (shifts, on-call, weekend) | Apartments → Team; Departments |
| `cleaning_and_repairs.json` | Cleaning times for late check-out and early check-in, repair history | Apartments → Cleaning & repairs |
| `smart_locks.json` | Lock status and battery, codes per booking (masked) | Apartments → Access; Watchers |
| `emails.json` | Unread mails that change a case (building maintenance, new door code, noise complaint, quote) | Apartments → Mailbox; Watchers |
| `situations.json` | Replayable events after 10:00 | Apartments → Situations → Play scenario |

### Every situation

Each row is a playable scenario (`paket/s01` to `paket/s14`). **One Saturday** (`paket/tag`) plays all 14 on one day, 292 steps, about 70 cases. The checkpoints come from [backend/docs/ABDECKUNG.md](backend/docs/ABDECKUNG.md) and run as tests on the real data pack.

| | Situation | What ArbioOS does | Checkpoints passing |
|---|---|---|---|
| S01 | The heating stops on a cold Saturday | Safety-relevant defect with a small child: a guest reset does not count as fixed. Checks every free apartment for a move, with a reason per flat. Knows shops are closed on Sunday. Switches to a cancellation offer when the part only comes on Monday, and flags the next arrival on 1 December. | 4 / 14 |
| S02 | A late arrival at the studio | Arrival watch for 23:30 on a weekend night. Finds yesterday's "yes" in the chat. A delayed flight moves the deadlines. When the code fails at 23:46, a replacement access goes out at once, the code only by message. The night call goes to the night service. | 11 / 16 |
| S03 | Mould, and a child with asthma | New mould in the kids room goes to the same case and is chased. When the family leaves, the cancellation chain starts. The flat is blocked until repair and the next arrival is flagged. | 3 / 11 |
| S04 | Cold shower in flat 21 | One building case instead of a repair job per flat. Automatic replies about hot water are paused during the outage. The guest knows the status and how long it takes. No plan after 60 minutes: escalation to the lead. The guest arriving at 23:40 in the same building becomes part of the case. | 5 / 9 |
| S05 | Five friends arrive by car | Garage access as its own object; the remote control in the kitchen is part of the access chain. Checks the cleaning plan against reality and flags a cleaning marked done after 50 minutes. A promise in an old chat creates follow-up tickets. The new door code from an unread mail reaches every stay. Compensation from the booking amount. | 17 / 22 |
| S06 | Stay longer, come earlier | Sees the smoke detectors as a series in the building. Open pet fee before access. Baby cot and dog bowl only when the booking needs them. Luggage tip from city knowledge. Follow-ups when nothing was done. | 6 / 15 |
| S07 | Can I stay one more week? | Checks availability and moves the next guest before arrival, with consent. Extends the access codes, moves the departure cleaning, checks open payments before confirming, keeps the nightly price. | 9 / 11 |
| S08 | A new booking for Kanalblick 1.2 | Detects the double booking as it comes in. Moves the later booking before the 48-hour platform penalty, pauses and resends the automatic check-in guide, moves the cleaning. | 9 / 11 |
| S09 | Internet down before an important call | Finds the fibre outage of the area and informs only the guests affected. Flags the knowledge entry that is older than the router swap. Closes when the provider fixes it. The refund question goes to the lead. | 6 / 10 |
| S10 | The neighbours called the police | House rule case with the statement deadline. Owner only through property management. Damage case after cleaning, claim through the platform because the deposit is 0. Names our own auto-reply mistake. Conflicting numbers are kept with their source. | 10 / 12 |
| S11 | Bites in the bed | Photos as evidence. Owner first, his conditions stored as facts. The pest control dates set the block and flag every arrival until release. The cleaner's next flat gets a hygiene note. | 6 / 12 |
| S12 | An old promise | Finds the forgotten promise on the last review day. A threat does not change the amount. The lead is reachable on the weekend. | 4 / 8 |
| S13 | Can I bring my dog? | House rule answer: only the listing is wrong, FAQ and notes say no pets. Free cancellation, or goodwill with approval. The payment is not charged instead of refunded. | 8 / 8 |
| S14 | Questions in Italian | Answers in Italian: travel cot from the neighbouring flat, no parking, high chair bought under the limit. Finds the gap in the night phone on a Wednesday and answers what the auto-reply skipped. | 6 / 7 |

Every open checkpoint carries its reason next to it in the scenario files ([backend/szenarien/paket/](backend/szenarien/paket/)). The bigger ones are discussed in [backend/docs/OFFEN.md](backend/docs/OFFEN.md). About ten of them need the AI layer (Gemini) and cannot run in the offline tests. Some are deliberate: for S06 we compute cleaning time from the real cleaning history instead of a fixed 3 hours.

### Every process in HOW_WE_WORK.md

| # | Process | Where it lives |
|---|---|---|
| 1 | Late check-out | `workflows/checkzeiten`: offer from the cleaning plan, cleaning moves with it |
| 2 | Early check-in | `workflows/checkzeiten`, `workflows/wunsch`: time from the end of cleaning, luggage tip |
| 3 | Stay longer | `workflows/verlaengerung`, `workflows/vorab_umzug`: old departure cleaning removed |
| 4 | Parking | `workflows/wunsch`, `workflows/zahlung`: garage access as its own object |
| 5 | Baby cot or item | `workflows/wunsch`, `workflows/sonderweg`, `lager` |
| 6 | Cannot get in | `workflows/zugang`, watchers `akku` and `nachtankunft`: stays open until the guest is inside |
| 7 | Something is broken | `workflows/defekt`, `runde`, `ursache`, `kostentraeger`: owner consent over budget |
| 8 | Wi-Fi | `workflows/defekt` with `dringlichkeit` for business stays, `workflows/wissenskonflikt` |
| 9 | Flat not clean | `workflows/nicht_sauber`, watcher `reinigung` |
| 10 | Move or double booking | `workflows/doppelbuchung`, `wegwahl`, `workflows/vorab_umzug`, `workflows/storno` |
| 11 | Building emergency | `workflows/gebaeude`, watcher `postfach`: one case for the whole building |
| | Not covered in HOW_WE_WORK: pests, noise, pets | `workflows/befall`, `workflows/hausregel` |

## Partner tech

Google Gemini powers the agent's reasoning and Gradium provides the voice (STT and TTS). Tavily crawls current market prices for replacement parts and hotel nights (`backend/werkzeug/preise_tavily.py`, used with `PREISE_LIVE=an`), and Aikido scans the repository and protects the voice server at runtime with its Zen firewall (active with `AIKIDO_TOKEN`).

## Run it

```
cd voice-agent
python -m venv .venv && .venv/bin/pip install -r requirements.txt -e ../backend
cp .env.example .env          # GEMINI_API_KEY and ELEVENLABS_API_KEY for voice and chat
PIPELINE=an .venv/bin/python -m app.server
```

Open `http://localhost:7860/dashboard`. Press **D** for the demo panel and pick a scenario. Call the agent from a phone through `/phone` (QR code on `/`). Without keys the pipeline, all scenarios and the dashboard still work. Only the live voice and chat need them.

The demo script is in [backend/docs/DEMO.md](backend/docs/DEMO.md).

## Tests

| Part | Command | Result |
|---|---|---|
| Ticket pipeline | `cd backend && ARBIO_PACK_DIR=../voice-agent/data/arbio python -m pytest` | 927 passed, 121 open checkpoints marked |
| Voice agent and API | `cd voice-agent && python -m pytest` | 209 passed |
| Dashboard | `cd dashboard && npm test` | 24 passed |

## Demo scenarios

Planned, not final yet. Both are real situations from the Arbio data pack.

**S06 · Smoke detector, Vienna.** The family calls: the smoke detector beeps and they want to stay until 13:00. The agent knows from the Lexikon that this detector cannot be repaired and may be twisted off. The beeping stops during the call. The agent offers a free late check-out until 12:00 because of the bad night. Then it calls the cleaning partner and moves the cleaning to 12:00. It also books the new detector with the property manager and tells the next guests when the flat is ready.

**S10 · Penthouse after a party, Vienna.** After check-out the cleaner finds two broken glasses, cigarette ends on the closed terrace and a red wine stain on the sofa. The AI places all three in the 3D model, files the claim against the deposit, emails the owner in the name of property management and books the deep clean before the next guests arrive the same day.

## Data

All apartments, guests, people and cases come from the Arbio data pack for this hackathon: [github.com/Namainchick/arbio-bbh-2026](https://github.com/Namainchick/arbio-bbh-2026). All data is invented.

## Tech stack

- **Ticket pipeline:** Python 3.12, no framework. Deterministic core with workflows, watchers, cost and stock books. Gemini only where language is needed.
- **Voice and chat:** Pipecat 1.17, ElevenLabs (Eleven v4 Turbo speech, Scribe v3 live transcription), Gemini, Twilio for real phone numbers, WebRTC web phone.
- **API:** FastAPI, server-sent events for live updates.
- **Dashboard:** React 18 and Vite, built into one HTML file.

## What's next

- Own 3D scan tool for cleaners
- Playbooks that learn: when a person overrides the AI, it suggests a new rule
- Proactive calls before problems happen, for example when a lock battery runs low before a late arrival
- Extras during calls: late check-out, towel change, express cleaning

## Team

`TBD`

Built at BIG BERLIN HACK, 28 and 29 November 2026, for the Arbio track.
