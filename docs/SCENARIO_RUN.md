# Scenario run: three drivers, one competing slot, one escalation

Run `5815A` on 2026-11-28 18:20 UTC against `http://api:8000` (Python 3.12.16). Facility `FAC-SCN-5815A`: three standard docks, hourly slots on 29 Nov 2026 (IST), **no refrigerated dock**. Every driver message goes through the signed WhatsApp webhook pipeline and the LangGraph agent; every decision about capacity is made by the booking service and PostgreSQL, never by the model.

## Act 1. Anil has two loads and reports a breakdown: the bot must not guess

**Anil:** Truck breakdown, 2 hours late

> **Bot:** Which shipment is this about?
>   - row `ship:SCN5815A-A1`: SCN5815A-A1 (Scenario DC 5815A)
>   - row `ship:SCN5815A-A2`: SCN5815A-A2 (Scenario DC 5815A)

*The bot asked which load. Anil has SCN5815A-A1 and SCN5815A-A2 active.*
**Anil:** taps SCN5815A-A1

> **Bot:** You said 120 minutes. Is that the repair time, or the total delay in reaching Scenario DC 5815A?
>   - button `delay:repair`: Repair time
>   - button `delay:total`: Total delay

**Anil:** taps Total delay

> **Bot:** By what time must you finish unloading? Tap Any time if there is no limit.
>   - button `finish:any`: Any time

**Anil:** taps Any time

> **Bot:** Noted: you expect to reach Scenario DC 5815A at 29 Nov 09:00. This is an update, not a booking.
> **Bot:** These slots could work. Showing a slot does not reserve it. Pick one and I will ask a coordinator to approve it.
>   - row `opt:1`: 29 Nov 09:00-10:00 (Dock D1)
>   - row `opt:2`: 29 Nov 09:00-10:00 (Dock D2)
>   - row `opt:3`: 29 Nov 09:00-10:00 (Dock D3)
>   - row `opt:4`: 29 Nov 10:00-11:00 (Dock D1)
>   - row `opt:5`: 29 Nov 10:00-11:00 (Dock D2)
>   - row `opt:none`: None of these (A coordinator will help)

*The bot recorded the declared ETA (planned 07:00 + 2 h) and listed feasible slots. Nothing is reserved yet.*

## Act 2. Bhanu wants the same first slot: the option disappears

**Bhanu:** What slots are available after 9 am?

> **Bot:** These slots could work. Showing a slot does not reserve it. Pick one and I will ask a coordinator to approve it.
>   - row `opt:1`: 29 Nov 09:00-10:00 (Dock D1)
>   - row `opt:2`: 29 Nov 09:00-10:00 (Dock D2)
>   - row `opt:3`: 29 Nov 09:00-10:00 (Dock D3)
>   - row `opt:4`: 29 Nov 10:00-11:00 (Dock D1)
>   - row `opt:5`: 29 Nov 10:00-11:00 (Dock D2)
>   - row `opt:none`: None of these (A coordinator will help)

**Anil:** taps First option

> **Bot:** I'm holding FAC-SCN-5815A-D1-2611290900 on dock D1 (29 Nov 09:00-10:00) for 15 minutes. A coordinator must approve it. It is NOT confirmed yet. I will message you.

*Anil's choice became a 15 minute hold plus a request for the coordinator. It is explicitly not confirmed.*
**Bhanu:** taps First option

> **Bot:** Sorry, that slot is no longer available. Here are the current options.
> **Bot:** These slots could work. Showing a slot does not reserve it. Pick one and I will ask a coordinator to approve it.
>   - row `opt:1`: 29 Nov 09:00-10:00 (Dock D2)
>   - row `opt:2`: 29 Nov 09:00-10:00 (Dock D3)
>   - row `opt:3`: 29 Nov 10:00-11:00 (Dock D1)
>   - row `opt:4`: 29 Nov 10:00-11:00 (Dock D2)
>   - row `opt:5`: 29 Nov 10:00-11:00 (Dock D3)
>   - row `opt:none`: None of these (A coordinator will help)

*Bhanu picked the same slot a moment later. The database already has an active claim on it, so the bot reports it gone and refreshes the list.*
**Bhanu:** taps Refreshed first option

> **Bot:** I'm holding FAC-SCN-5815A-D2-2611290900 on dock D2 (29 Nov 09:00-10:00) for 15 minutes. A coordinator must approve it. It is NOT confirmed yet. I will message you.


## Act 3. The coordinator decides; only then is a slot confirmed

Coordinator approves Anil's request: HTTP 200.

> **Bot to Anil (after approval):** Your dock slot is confirmed: FAC-SCN-5815A-D1-2611290900 at Scenario DC 5815A, dock D1, 29 Nov 09:00 to 29 Nov 10:00. Please arrive on time.

*Bhanu's request stays open for the coordinator; his hold is still only a hold.*

## Act 4. A refrigerated load, no reefer dock: no safe answer, so escalate

**Chandra:** Truck breakdown, 3 hours late

> **Bot:** You said 180 minutes. Is that the repair time, or the total delay in reaching Scenario DC 5815A?
>   - button `delay:repair`: Repair time
>   - button `delay:total`: Total delay

**Chandra:** taps Total delay

> **Bot:** By what time must you finish unloading? Tap Any time if there is no limit.
>   - button `finish:any`: Any time

**Chandra:** taps Any time

> **Bot:** Noted: you expect to reach Scenario DC 5815A at 29 Nov 10:00. This is an update, not a booking.
> **Bot:** I couldn't find a free slot that fits. I've asked a coordinator to help. They will contact you.

*The bot did not invent a slot or relax the refrigeration rule. It told Chandra a person will call, and the coordinator desk now holds the case.*

## Evidence from PostgreSQL

| Check | Result |
|---|---|
| Active holds (Bhanu) | 1 |
| Confirmed appointments (Anil) | 1 |
| Slots with more than one active claim, whole database | 0 |
| Appointment created for the refrigerated load | 0 |
| **Escalations in this scenario** | **1** (reason `NO_FEASIBLE_SLOT`) |

**Outcome:** one booking confirmed by a coordinator, one hold waiting for a decision, no double booking, and exactly **one escalation**: the refrigerated load with no compatible dock. That is the case a person has to handle.
