# Playbooks

What the AI does for each type of case. Every playbook has the same goal: **the problem is fixed and the guest has confirmed it.**

Status: `DRAFT`. Based on Arbio's HOW_WE_WORK and the example situations. To be checked with the mentors.

Each playbook answers six questions:
- **Signals:** how the AI recognises the case
- **AI solves:** what the AI does alone
- **Hands off to:** who fixes what the AI cannot
- **Escalate if:** when a person must decide
- **Tell the guest:** what the guest hears
- **Done when:** when the case closes

General rules for every case:
- Safety first. If anyone is in danger, the guest calls emergency services and the property management lead on duty is called at once.
- First check if it is the building or only this flat. Building problems go to building management.
- Urgent: at once. High: within 2 hours. Medium: same working day. Low: within 24 hours.
- Visits during a stay are announced. Nobody enters if the guest says no.
- Follow each person's rules from the Lexikon: owner thresholds (for example a call before repairs over 300 EUR), preferred channel, who must be told before anyone enters.
- The AI contacts the responsible people itself and gets a confirmation back. Nobody at Arbio passes messages on.
- Every call and every step is logged on the case.

---

## P01 · Guest cannot get in

- **Signals:** "door does not open", keypad blinks red, lock offline or battery low.
- **AI solves:** checks the lock status, unlocks the door remotely after checking who is calling, or sends the backup instructions by text. Never reads codes out over the phone.
- **Hands off to:** field ops to change batteries or bring a key. Locksmith if there is still no way in.
- **Escalate if:** no way in after 30 minutes. Then property management on call decides about a move.
- **Tell the guest:** what happens now and how long it takes. Stay in contact until they are inside.
- **Done when:** the guest confirms they are inside. If the backup key was used, a job stays open until the key is back.

## P02 · No heating or hot water

- **Signals:** cold flat, cold shower, boiler error code.
- **AI solves:** guides one reset from the Lexikon (for example Vaillant F.28: press the reset button for 3 seconds). Points to the electric heater if the flat has one.
- **Hands off to:** the flat's own boiler goes to the technician. Central heating of the building goes to building management or the caretaker.
- **Escalate if:** no fix today and children, elderly people or very low temperatures are involved. Then property management decides about a hotel or a move.
- **Tell the guest:** the technician's time, and an update at least every 2 hours.
- **Done when:** heating works and the guest confirms. Check the history for repeat failures.

## P03 · Something in the flat is broken

- **Signals:** a device or furniture does not work, the guest sends a photo.
- **AI solves:** tries a remote fix from the Lexikon. Checks the equipment status first, so it never promises something that is known to be broken.
- **Hands off to:** a repair job with photo, priority and due date. Urgent means next day, less urgent means after check-out.
- **Escalate if:** over budget or a change to the flat. Then property management asks the owner first.
- **Tell the guest:** a realistic time. Technicians do not promise dates or money.
- **Done when:** the repair is checked, the Lexikon is updated and the guest knows.

## P04 · Damage found after check-out

- **Signals:** the cleaner reports damage with a scan or photos.
- **AI solves:** compares with the reference model, names object, damage and if it is new. Places it in the 3D model.
- **Hands off to:** FinOps for the claim against the deposit. Cleaning partner or technician for the fix. Owner through property management.
- **Escalate if:** the guest disputes the claim, or the damage is above `TBD EUR`.
- **Tell the guest:** a short written note with photos and the amount.
- **Done when:** the claim is filed before the deposit is released (7 days after check-in), the fix is booked before the next arrival and the owner is informed.

## P05 · Wi-Fi does not work

- **Signals:** no internet, slow internet, unknown network name.
- **AI solves:** sends Wi-Fi name and password by text, guides a router restart, checks the provider's status page for outages.
- **Hands off to:** technician for a repair job.
- **Escalate if:** the guest works from the flat and stays 3 nights or more. Then offer compensation within limits.
- **Tell the guest:** the real cause and the expected fix time.
- **Done when:** internet works and the guest confirms. Update the Lexikon if the router changed.

## P06 · Smoke detector beeps

- **Signals:** regular beeping, often at night.
- **AI solves:** checks the detector type in the Lexikon. For 10 year detectors the guest may twist it off the ceiling mount, which stops the beep at once.
- **Hands off to:** property management or field ops to replace the detector the same day. It must go back on the ceiling by law.
- **Escalate if:** smoke, a smell of burning or a real alarm. Then emergency services.
- **Tell the guest:** that it is safe and when the new one comes.
- **Done when:** a new detector is mounted.

## P07 · Late check-out or early check-in

- **Signals:** "can we stay longer", "can we come earlier".
- **AI solves:** checks the cleaning plan and the next arrival. Offers what fits. Normally a paid extra (late check-out 30 EUR). Free as a goodwill gesture after a problem.
- **Hands off to:** calls the cleaning partner to move the cleaning time.
- **Escalate if:** it clashes with the next guest's arrival.
- **Tell the guest:** the exact time, the same day, also when the answer is no.
- **Done when:** guest and cleaning partner both confirmed the new time.

## P08 · Stay longer

- **Signals:** "can I extend", "one more week".
- **AI solves:** checks availability. Same flat first, then the same building, then nearby. Keeps invoice details for business guests.
- **Hands off to:** Central Ops to change the booking and remove the old departure cleaning.
- **Escalate if:** a price change or a new rate is needed.
- **Tell the guest:** options the same day.
- **Done when:** the new booking is confirmed and the cleaning plan is right.

## P09 · Item request (cot, high chair, extra towels)

- **Signals:** a guest asks for an item.
- **AI solves:** checks the inventory of the flat and of the building.
- **Hands off to:** cleaning partner with a job to bring or set up the item.
- **Escalate if:** an essential item should be there and is missing.
- **Tell the guest:** if and when it will be there.
- **Done when:** the cleaner confirms the item is in the flat.

## P10 · Flat not clean or items missing on arrival

- **Signals:** dirt, unmade beds, not enough towels.
- **AI solves:** asks for photos.
- **Hands off to:** cleaning partner, who chooses: quick clean, move, or neither.
- **Escalate if:** no quick clean and no move. Then a full refund and Guest Experience.
- **Tell the guest:** a time when it is ready. Never "please wait" without a time.
- **Done when:** the flat is clean and the guest confirms.

## P11 · Guest has to move

- **Signals:** a flat cannot be used (mould, pests, no heating with no fix), or a double booking.
- **AI solves:** checks that a move is really needed. Holds a replacement before telling the guest: same building first, same size and beds.
- **Hands off to:** Central Ops to move the booking. Cleaning partner for both flats.
- **Escalate if:** no flat is free. Then free cancellation of the unused nights.
- **Tell the guest:** one option, an honest apology, any downgrade said clearly.
- **Done when:** the guest confirms. No answer is not a yes.

## P12 · Noise complaint

- **Signals:** email from building management or neighbours, police visit.
- **AI solves:** calls the guest with a clear warning: quiet hours, maximum number of guests.
- **Hands off to:** property management, who informs the owner.
- **Escalate if:** it happens again the same night, or it is the third complaint in a year.
- **Tell the guest:** the house rules and what happens next time.
- **Done when:** building management confirms it is quiet. Check for damage at check-out.

## P13 · Pests (for example bed bugs)

- **Signals:** bites, small bugs, itchy sheets. Also look for earlier hints in past conversations.
- **AI solves:** asks for photos. Takes it seriously at once.
- **Hands off to:** Central Ops for a move. Pest control (often two visits 14 days apart). Owner through property management, as some owners want to choose the company.
- **Escalate if:** always. Block the flat for next arrivals.
- **Tell the guest:** a move or a refund, and that we pay what is reasonable.
- **Done when:** pest control confirms and the flat is unblocked.

## P14 · Pets

- **Signals:** "can I bring my dog".
- **AI solves:** checks the house rules and the flat's pet limit. Answers in the guest's language. Sends the pet fee payment link if allowed.
- **Hands off to:** nobody, unless the guest wants to cancel.
- **Escalate if:** the guest asks for a free cancellation.
- **Tell the guest:** a clear yes or no with the reason.
- **Done when:** the guest has the answer.

## P15 · Compensation request

- **Signals:** "I want money back", review threats.
- **AI solves:** reads the case history. Offers compensation within limits. A review threat does not change the amount.
- **Hands off to:** Guest Experience above the limit. FinOps to pay.
- **Escalate if:** above `TBD EUR` or `TBD %` of the stay.
- **Tell the guest:** a clear offer, the same day.
- **Done when:** the guest accepts and the payment is done.

---

`TBD`: parking, invoices, city tax, lost and found, airport transfers.
