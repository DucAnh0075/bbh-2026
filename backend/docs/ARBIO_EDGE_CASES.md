# Arbio's fine-grained edge cases

The hard problems behind "guest has a problem", collected from:
- **[Mentor]**: what Arbio's mentors told us on 28 Nov
- **[HWW]**: Arbio's process notes (`HOW_WE_WORK`)
- **[Data]**: cases visible in the data pack, referenced by situation number (S01–S14). No guest names or pack quotes, because this repo is public.

Arbio's main point: the value is not in creating tickets. It is in getting these fiddly details right.

---

## 1. Priority depends on the situation, not on the defect [Mentor]

- **Broken shower, equivalent flat free:** almost no priority. Move the guest, repair later.
- **Broken shower, building fully booked:** top priority, because the guest has nowhere to go.
- **Basic functions vs nice-to-haves:**
  - basic functions can be urgent: hot water, heating, toilet, power, access
  - a TV never is
  - Wi-Fi becomes basic for guests who work from the flat and stay three nights or more [HWW §8]
- **An alternative flat only counts if all of these hold:**
  - free for the guest's whole remaining stay
  - big enough (people, beds)
  - allows babies and pets if the booking has them
  - has no open problem of its own
- **The guest must agree to move.** Silence is not a yes [HWW §10.7]. While there is no answer, the guest's situation stays urgent even if the repair could wait.
- **Context changes the answer.** Moving a family with a baby at 23:00 is not acceptable, even if a flat is free.
- **Priority is not fixed.** It must be recalculated when anything changes: a new booking takes the alternative flat, a cleaner finds damage in the alternative flat, the guest says no.
- **Safety always wins:** gas, electricity, water from the ceiling, mould with health impact.

## 2. One case, many department tickets [Mentor]

- **Each department gets its own ticket.** Technician, finance, warehouse, cleaning, guest communication and central planning each work differently, with their own fields and statuses.
- **Sub-tickets exist.** Example: a part purchase hangs under the technician's job, and the finance booking hangs under the purchase.
- **Behind them is one central record of the problem.** A change by any department reaches all the others automatically. No copy may go stale.
- **Departments report up, the case derives down.** One department never edits another department's ticket directly.

## 3. Money and stock chains [Mentor]

- A repair job creates a cost commitment at finance.
- The technician buys a part, which creates a purchase and a finance booking.
- **Later it turns out the part was in stock all along.** Then:
  1. the bought part goes back to the supplier
  2. finance reverses the booking, and the credit note only counts once the return has happened
  3. the part is booked out of the warehouse to the technician
  4. an internal charge is booked
  5. the technician's job changes to "take the part from stock"
- **If the part is already installed,** nothing can be reversed. Only a note is kept.
- **Nothing is ever deleted.** Finance and stock only know bookings and counter-bookings. At the end every number must add up.
- **Expensive, irreversible actions** such as purchases should wait a few minutes, in case "it's in stock" arrives in time. In an emergency there is no waiting.
- **There is no reliable stock list today** [HWW §5]. Spare parts are scattered: a few smoke detectors in an office, a heater, spare keys with one person, a spare garage remote at the building management.

## 4. Choose the path first, tickets are the consequence

There are four possible paths for a problem:
- repair now
- repair later and give the guest a workaround
- move the guest
- compensate or cancel

Department tickets follow from the chosen path. **When the path changes, the old tickets must be withdrawn.** Today they are not, and that is where the costs come from.

Four questions before any ticket goes out:
1. **Is it our problem at all?** Or does it belong to the building management, the internet provider or the owner?
2. **Must it happen now?** Or is a workaround enough, with the repair placed in the next gap between two bookings?
3. **Who is the cheapest person who can fix it and is going there anyway?**
4. **What does each path cost, and who is allowed to decide?**

## 5. Things change midway: re-route and withdraw

- **The guest fixes it themselves** [Mentor]:
  - The technician, parts and the move are withdrawn.
  - Safety-relevant defects never close on the guest's word alone. A boiler reset after an error code is a typical example: the reset helped briefly, then the error came back (S01).
  - Cancelling a technician who is already on the way still costs the call-out.
  - After a self-fix there is a follow-up: a check-back question to the guest, and a note for the next cleaning. If the defect comes back, the case reopens.
- **The guest helps themselves another way** [Data S11]: they book a hotel themselves. The search for a replacement flat is void, and the move becomes a refund.
- **The cause is elsewhere** [Data]:
  - The provider's outage page explains the missing internet, so the repair job must go (S09).
  - An unread maintenance mail explains the cold shower. A technician sent anyway stands in front of a locked boiler room (S04).
- **The diagnosis changes the job** [Data S01]: the technician can come today with a surcharge, but the part only arrives Monday. The surcharge does not make the flat warm today. It mainly matters for the next guest arriving in that flat.
- **Late information:** "the part was in stock since yesterday" arrives hours later. It must be placed correctly in time, and everything that followed must be recalculated.
- **Contradictions:**
  - The guest says it works, the technician says it is broken. The technician wins on whether it is fixed; the guest gets a question.
  - Two warehouse staff say "in stock" and "not in stock". Ask, don't flip-flop.
- **Reopening:** "it's cold again" after the case was closed reopens the case with new tickets. It does not create a duplicate.

## 6. No alternative flat [Mentor]

- **Search order** [HWW §10.3]: same building, then the same complex (neighbouring building), then the same city.
- **Partially free:** a flat is free for two of three nights. Offer that, plus free cancellation of the rest.
- **Nothing free and no repair in time:** offer free cancellation of the remaining nights [HWW §10, §6.4]. Hotel or partial refund are options. If the guest accepts:
  - shorten the booking
  - move the departure cleaning earlier
  - refund the remaining nights
  - block the flat until it is repaired
  - the repair is now needed only before the next arrival
- **Check the next guest.** If the flat will not be ready for their arrival, they need their own case.
- **Platforms punish cancellations within 48 hours of arrival** [HWW §10]. The guest must accept the cancellation; Arbio should not cancel on its own.
- **A group is only split across two flats if the group agrees** [HWW §10].

## 7. Booking chain and gaps [Data]

- **Put the repair in the gap between two bookings.** After a router swap, one guest got a night refunded, and the repair happened after departure. But the follow-up task was forgotten: the knowledge entry still names the old router, so the automatic reply sent the next guest the wrong instructions (S09).
- **The same gap is needed twice.** One empty period is both the slot for a washing machine repair and the only alternative flat for a double booking (S08).
- **Move the guest who hasn't arrived yet** (S07 + S14):
  - Moving an arriving family to a free family flat lets the current guest extend without moving. It also solves a baby-cot request.
  - Conditions: the family agrees, the smoke detector in the new flat is replaced first, the check-in message goes out by hand, and someone decides by a deadline (the new flat is more expensive).
- **Who moves in a double booking** (S08): the later booking moves. Waiting makes it more expensive: the platform penalty, and an automatic check-in message for the wrong flat that goes out at a fixed time.
- **Rescue costs revenue elsewhere:** holding a big flat for one guest blocks a paid booking for several nights at a much higher nightly rate. Central Ops decides, and the numbers belong on the card.
- **Does a hold block the booking channels?** If not, the alternative flat can be booked from outside while the guest is still deciding. Open question for Arbio.

## 8. Cheapest resolver, right trade, right moment [Data]

- **Workaround instead of a rush repair:** a laundromat nearby, open until late, instead of rushing a washing-machine repair (S05). Opening hours on Sundays are unknown.
- **Wrong trade sent:** a plumber came for "hair in the drain". That belongs on the cleaning checklist, because cleaning visits after every departure anyway.
- **One trip instead of four tickets:** S01–S04 are at the same address. One on-call person with a car and spare keys could, in one round:
  - change the lock batteries
  - verify the key-box code
  - photograph the mould
  - read the notice in the stairwell
- **Buying has a time window:** shops are closed on Sunday, so the decision to buy extra heaters has to be made today. The owner rule is "small things: just do it and send the invoice".
- **The cheapest explanation can be the wrong diagnosis:** an earlier report of itchy bedding was answered with "different detergent", and no job was created. Nine days later it was bed bugs, with a hotel, refunds, two pest-control visits, a blocked flat and two incoming guests who needed alternatives (S11). Earlier similar reports in the same flat should raise suspicion.
- **A repeated symptom has a root cause:** mould was paid for three times as a symptom (cleaning plus refund, painter, dehumidifier) and came back after six weeks. The building note says ground-floor flats get damp in winter (S03). The cause needs its own ticket on the flat, separate from the guest's case.

## 9. Payments [Data]

- **Don't charge instead of refunding:** if a booking is still `awaiting_charge` with nothing paid, a free cancellation needs a charge stop, not a refund (S13).
- **Open amounts before a promise:** an extension request comes from a guest with a large amount still pending, and FinOps only works on weekdays (S07).
- **Who pays?**
  - The owner may refuse relocation costs on Monday. If a hotel was already paid on Saturday, that becomes a dispute between property management, the owner and FinOps (S03).
  - A deposit of 0 cannot be withheld for damage (S10).
- **A threat of a bad review does not change the compensation amount** [HWW].

## 10. Promises and follow-ups without an owner [Data]

- **A "yes" in chat must create follow-up tickets.** A colleague agreed to a later check-out. The cleaning stayed at the old time, and no extra fee was charged. The cleaner waited an hour and then had too little time for a flat for five, so the next group found it unready (S05).
- **Follow-up tasks nobody owns:**
  - a boiler replacement offer that was received and read, but not acted on, while the boiler fails a second time (S01)
  - a monthly door-code change where "somebody has to update the check-in guide" (S05)
  - a promised callback about compensation that never happened (S12)
- **Every follow-up needs an owner and a deadline.** "Somebody" is not an owner.

## 11. People, hours and approvals [HWW, Data]

- **Weekends and nights have few people:** one guest-communication person on the night phone, property management on call for emergencies, and most other work waits until Monday.
- **Approval depends on role and availability.** Finance works weekdays only, so weekend repair money needs the property-management lead or on-call [HWW §11.5].
- **Owners talk only to property management.** Repairs above the agreed budget need the owner's written consent. An out-of-office reply is silence, not consent. Urgent repairs need an emergency rule.
- **Visits during a stay** are announced. Nobody enters if the guest says no [HWW §7.4].
- **Technicians should not promise guests dates or money** [HWW §7].

## 12. Building vs flat [HWW §11, Data]

- **Several flats with the same symptom in one building** (no hot water, no heating) form one building case. Building management is responsible, and individual plumber jobs are withdrawn.
- **A flat with its own boiler is not part of a building outage,** even in the same complex (S01 vs S04).
- **One message about flats in two buildings** means two cases. Nothing gets pulled into the wrong one.
- **Guests in the building who haven't complained** are only told once the scope is confirmed.
- **Arbio never touches** heating, hot water, lifts or wiring of a building [HWW §11].

---

## Open questions for Arbio's mentors

1. ~~Does a hold on an alternative flat block it on Airbnb and Booking.com?~~ **Answered:** yes, a hold blocks all channels. So a hold costs real revenue and must be released as soon as the path changes.
2. ~~Who approves repair money at weekends?~~ **Answered:** the full-time leads approve budget and are always reachable (startup). At weekends an external phone service handles guest communication; it talks to guests but never approves money.
3. Is 30 minutes the right time to wait for a guest's answer before calling?
4. Is early check-in free or paid? Our process notes disagree [HWW §2].
5. May guest communication start a move before guest experience agrees, and how long does the empty flat stay blocked [HWW §10]?
