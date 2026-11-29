# Demo Case: One Building, Three Apartments

Arbio Hackathon · Scenario for implementation · As of 29 Nov 2026

## Overview

- **Building X** with three Arbio apartments: **A, B, C**.
- **Apartment A:** The TV is broken and a window will not open. One guest reports both, first by text, then by phone call.
- **Apartments B and C:** The heating fails. These reports come in first.
- **Apartment A** is listed in the building ticket from the start as **"affected, no report yet"**. Once the TV and the window are handled, the system **proactively** asks the guest about the heating. The guest confirms, and the agent moves them using the city's occupancy.
- The move of B and C happens in the background and is not shown in the demo. This way occupancy only appears once.

## Timeline for the scenario JSON

| Time | Event | Source | Expected reaction | Visible in the dashboard |
|---|---|---|---|---|
| 08:10 | "Heating is cold" | Guest B, text | Case for B, heating defect | Apartment B red |
| 08:40 | "Ours is cold too" | Guest C, text | Second report in the same building detected | **Building X orange:** "Possible cluster problem, 2 reports" |
| 08:45 | (automatic) | Pipeline | **Building ticket**, B and C as children. **A as "affected, no report yet"**. **One** job for the building instead of two. B and C are moved in the background (not in the demo) | Building ticket in the tree, apartment A with a note |
| 10:00 | "The TV doesn't work" | Guest A, **text** | Stock search in the region, hit in the city warehouse. Ticket "bring replacement" to property care, stock -1, withdrawal booked. **No purchase** | Warehouse hit, ticket |
| 10:05 | "The window won't open" | Guest A, **call** | Tradesperson is booked, **appointment in the calendar**, **fee reserved in Finance** | Job, appointment, open amount |
| 10:40 | "The window works again" | Guest A, text or call | Status "guest reports resolved". **Rollback:** tradesperson cancelled, appointment removed, fee reversed with a counter-entry | Job, appointment and amount shown as withdrawn, with reason |
| 10:45 | (view) | | Books balance | Warehouse withdrawal TV, counter-entry window = 0 € |
| 11:00 | (automatic) | Pipeline | **Proactive message to guest A**, because the building ticket is still open: "Is your heating working?" | Outgoing message on A's case |
| 11:04 | "Now that you ask, it's getting cold." | Guest A, text | Heating in A confirmed, case becomes a child of the building ticket | Apartment A red |
| 11:06 | (automatic) | Pipeline | Move check using the **city's occupancy**: free apartments with reasons, hold, offer to guest A | Occupancy view, chosen apartment highlighted |
| 11:10 | "Yes, we'll move." | Guest A, text | Rebooking, cleaning and move-in check, codes for the new apartment | Hold becomes a booking, building X turns green |

## What each strand must do

### 1. TV

- The stock search works by city or region, not only by the apartment itself.
- A hit means: withdrawal instead of purchase, delivery ticket with `vor_ort`.
- The books show the withdrawal, no purchase amount.

### 2. Window

- The job creates two things: a calendar appointment and a reserved fee.
- On "guest reports resolved", **both** are rolled back:
  - tradesperson cancelled (call or message)
  - appointment removed from the calendar
  - fee reversed with a counter-entry next to the original, total 0 €
- Nothing is deleted. Everything stays visible with its reason.

### 3. Heating

- After the **second** report in the same building, the orange cluster warning appears. This happens **before** the building ticket exists. This early flag is the key moment for the video.
- The building ticket bundles all apartments in the building. There is no tradesperson job per apartment.
- Apartments in the building without their own report are listed as "affected, no report yet" in the ticket.
- While the building ticket is open, the system follows up with these guests **proactively** (guest A at 11:00 in this case).
- If the guest confirms, the agent checks the occupancy per city. It only suggests free apartments and gives a reason for every one it rules out.

## Tasks by area

### Backend pipeline

- New scenario JSON with the events from the timeline
- Check or add stock search by region
- Rollback for **appointment + fee** (so far there is rollback of a purchase from the shower scenario)
- Emit the cluster signal after the second report as its own event so the dashboard can show it
- Building ticket marks apartments without a report as "affected, no report yet"
- Proactive message to these guests while the building ticket is open
- Move check for guest A reads the city's occupancy

### Voice agent

- Guest A calls about the window, the agent already knows the TV text
- Cancelling the tradesperson: by call if the bridge supports it, otherwise as a ticket

### Dashboard

- Orange marker for building X with the note "Possible cluster problem"
- Note "affected, no report yet" on apartment A, later the proactive message on the case
- Building ticket with the apartments as children in the tree
- Occupancy view with the chosen alternative apartment highlighted
- Rolled-back entries (appointment, fee) clearly marked as withdrawn
- Books view with warehouse withdrawal and counter-entry

## Recording setup

We record two screens at the same time and cut them together in editing:

- **Recording 1: Call.** The guest's phone call with the voice agent (`/phone`), including the live transcript. Good audio matters most here.
- **Recording 2: Dashboard.** The full dashboard, recorded clean. In editing we zoom in on exactly the part that the call or message is about: what was triggered, where the problem was solved, who was contacted.

Rules for a clean dashboard recording:

- Record at the highest resolution you can (ideally 1440p or 4K), browser zoom 100 %. Zooms stay sharp that way.
- Start both recordings at the same time and show the case clock on screen at the start. That makes syncing easy.
- Move the scenario forward one step per beat (→ key) and then **hold still for 3 seconds**. Every zoom needs a calm frame.
- Move the mouse slowly or hide it. No hover pop-ups during a zoom.
- Never show codes in clear text. The dashboard masks them as ••••, keep it that way.

## Recording script

Guest lines are **exact**: read them word for word. Agent lines are the **target**: the agent speaks freely, so in the test run we only check that it hits the points in the line. If it misses a point, we fix the prompt or the scenario data before the final take.

The guest name "Daniel Brooks" is a placeholder for a fictional guest.

### Beat 1 · 08:10 · Guest B · Text

> **Guest B:** "Hi, the heating in our apartment isn't working. The radiators are cold and it's getting really chilly in here."

**Dashboard zoom:**
1. Apartment B tile turns red.
2. New case card: category heating defect, priority, assigned team.

### Beat 2 · 08:40 · Guest C · Text

> **Guest C:** "Hello, our heating stopped working this morning. Is there a problem in the building?"

**Dashboard zoom:**
1. Building X turns **orange**.
2. Badge: "Possible cluster problem · 2 reports".

### Beat 3 · 08:45 · Automatic

No message. The pipeline acts on its own.

**Dashboard zoom:**
1. Ticket tree: the **building ticket** with B and C as children.
2. Apartment A in the same tree, greyed out: "affected, no report yet".
3. **One** job for the whole building: who was contacted (heating contractor or building management) and when.

### Beat 4 · 10:00 · Guest A · Text

> **Guest A:** "Hi, the TV in our apartment doesn't turn on. We tried unplugging it, but still nothing."

**Dashboard zoom:**
1. New case on apartment A: TV defect.
2. Stock search: hit in the city warehouse, stock goes from 2 to 1.
3. Ticket "Bring replacement TV" to property care, on site, with the person it is assigned to.
4. Books: warehouse withdrawal, **no purchase**.

### Beat 5 · 10:05 · Guest A · Call (Recording 1)

> **Guest A:** "Hi, this is Daniel Brooks. I'm staying in apartment A in Building X. I have some issues."
>
> **Agent (target):** "Hi Daniel. I saw your message about the TV. A replacement is already on its way from our warehouse. What else can I help you with?"
>
> **Guest A:** "Great, thanks. The other thing is the window in the bedroom. It won't open at all, it's completely stuck."
>
> **Agent (target):** "Sorry about that. I've booked a technician for you. They can come today at 2 pm. Does that work for you?"
>
> **Guest A:** "Yes, that works."
>
> **Agent (target):** "Perfect. You'll get a confirmation by message."

**Dashboard zoom, in sync with the call:**

| When in the call | Zoom on |
|---|---|
| "I saw your message about the TV" | TV case from beat 4: replacement on its way (shows that both channels are one case history) |
| "The window in the bedroom ... stuck" | New case on apartment A: window stuck |
| "I've booked a technician" | Job to the tradesperson: who was contacted and when |
| "today at 2 pm" | Calendar: appointment at 14:00 |
| (end of call) | Finance: call-out fee reserved |

### Beat 6 · 10:40 · Guest A · Call (Recording 1)

> **Guest A:** "Hi, it's Daniel again. Good news, the window opens now. I pulled the handle a bit harder and it worked. So we don't need the technician anymore."
>
> **Agent (target):** "Great to hear. I've cancelled the technician and removed the appointment. There are no costs for you."
>
> **Guest A:** "Perfect, thanks."

**Dashboard zoom, in sync with the call:**

| When in the call | Zoom on |
|---|---|
| "the window opens now" | Window case: status "guest reports resolved" |
| "I've cancelled the technician" | Job shown as withdrawn, with reason. Cancellation sent to the tradesperson |
| "removed the appointment" | Calendar: the 14:00 slot disappears |
| "no costs" | Finance: counter-entry next to the original fee |

### Beat 7 · 10:45 · Books

No message.

**Dashboard zoom:**
1. Books view: warehouse withdrawal TV.
2. Window fee and its counter-entry side by side, **total 0 €**.
3. Nothing deleted, everything visible with its reason.

### Beat 8 · 11:00 · System to guest A · Text (proactive)

> **System (target):** "Hi Daniel, there is a heating issue in your building that we're already working on. Is the heating in your apartment working?"

**Dashboard zoom:**
1. Outgoing message on A's case, labelled "proactive · triggered by building ticket".
2. The building ticket it came from.

### Beat 9 · 11:04 · Guest A · Text

> **Guest A:** "Now that you ask, it is getting cold in here. The radiators are barely warm."

**Dashboard zoom:**
1. Apartment A turns red.
2. A's case moves under the building ticket. "affected, no report yet" becomes a confirmed report.

### Beat 10 · 11:06 · System to guest A · Text

> **System (target):** "Sorry about that. We have a free apartment nearby, available for your whole stay at no extra cost. Would you like to move?"

**Dashboard zoom:**
1. Occupancy view of the city.
2. Ruled-out apartments, each with its reason.
3. The chosen free apartment highlighted, hold placed.

### Beat 11 · 11:10 · Guest A · Text

> **Guest A:** "Yes, please. We'd like to move."

**Dashboard zoom:**
1. Hold becomes a booking.
2. Cleaning and move-in check tickets for the new apartment, with who they are assigned to.
3. New access codes (masked as ••••).
4. Building X turns green.

## Notes for the video

| Moment | What to show |
|---|---|
| Cluster | The building turns orange before anyone notices |
| Stock, not purchase | The TV comes from the regional warehouse |
| Two channels | Text and call from the same guest in apartment A |
| Rollback | Window: appointment and fee reversed, books at 0 € |
| Proactive | The system asks guest A about the heating before they report it |
| Occupancy | One short line: "The agent sees the city's occupancy and only picks what is really free." |
