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

## Demo scenarios

Planned, not final yet. Both are real situations from the Arbio data pack.

**S06 · Smoke detector, Vienna.** The family calls: the smoke detector beeps and they want to stay until 13:00. The agent knows from the Lexikon that this detector cannot be repaired and may be twisted off. The beeping stops during the call. The agent offers a free late check-out until 12:00 because of the bad night. Then it calls the cleaning partner and moves the cleaning to 12:00. It also books the new detector with the property manager and tells the next guests when the flat is ready.

**S10 · Penthouse after a party, Vienna.** After check-out the cleaner finds two broken glasses, cigarette ends on the closed terrace and a red wine stain on the sofa. The AI places all three in the 3D model, files the claim against the deposit, emails the owner in the name of property management and books the deep clean before the next guests arrive the same day.

## Data

All apartments, guests, people and cases come from the Arbio data pack for this hackathon: [github.com/Namainchick/arbio-bbh-2026](https://github.com/Namainchick/arbio-bbh-2026). All data is invented.

## Tech stack

`TBD`

## What's next

- Own 3D scan tool for cleaners
- Playbooks that learn: when a person overrides the AI, it suggests a new rule
- Proactive calls before problems happen, for example when a lock battery runs low before a late arrival
- Extras during calls: late check-out, towel change, express cleaning

## Team

`TBD`

Built at BIG BERLIN HACK, 28 and 29 November 2026, for the Arbio track.
