# SetuHaul dock scheduling: client readout

**What it does.** A driver who will be late tells a WhatsApp assistant in English, Hindi or Telugu. The assistant works out which shipment, how late and why, records the new arrival time, and lists dock slots that really fit. If the driver picks one, the system holds it for 15 minutes and asks a coordinator to approve. Coordinators, warehouse planners, carriers and head office each work in their own web portal, and every change shows up for the others live.

## Policy (what the system will and will not do)

- **AI explains and classifies; it never decides capacity.** Only the booking service creates, changes or releases a slot, and the database refuses a second booking of the same slot.
- **Three states are never confused.** A slot shown is not reserved. A hold lasts 15 minutes and promises nothing. Only a coordinator's approval makes a booking, and the driver is told so in those words.
- **A person decides** every booking, every override of the priority ranking (with a written reason), and every case involving safety, a dispute or a penalty. The assistant answers safety words with 112 and escalates, without asking any model.
- **When no safe slot exists it escalates** with a full hand-off instead of inventing one or relaxing a rule (for example a chilled load and no refrigerated dock).
- **Every action is audited**, and each portal shows a user only their own facility or carrier.

## Limits (what it cannot know or do yet)

- **No live GPS.** Arrival times are what drivers declare; vague answers are marked low confidence and flagged for review.
- **Tested on a small sample:** two facilities, nine docks, 21 shipments, plus generated history. The integrity proof (84 competing requests, zero double bookings) shows the rules hold; it is not a volume or load test, and none has been run.
- **No real WhatsApp number or AI provider has been connected.** Everything ran on a built-in simulator and an offline model that classifies by keywords. Real-model accuracy on Indian-language messages is unmeasured.
- **Hindi and Telugu wording is draft** and needs review by native speakers before drivers see it.
- **Not built yet:** two-factor sign-in, password-reset email, outbound email, a security review and browser-driven end-to-end tests.

## Risks

1. **Coordinator queue in a delay surge.** Escalations and approvals are human steps; staffing, response targets and queue limits have not been measured. *Mitigation:* the live inbox ranks by urgency, soft locks prevent double work, and hold times can be tuned.
2. **Wrong declared ETAs** lead to wrong options. *Mitigation:* source and confidence are stored; stale ETAs are flagged; a trusted tracking feed can replace declarations.
3. **Model errors** misread a message. *Mitigation:* the model only classifies, deterministic parsers re-check every figure, replies come from reviewed text, and two failed attempts hand over to a person.
4. **Provider outage or cost spike.** *Mitigation:* fallback chains, circuit breakers, budgets with alerts, a kill switch, and a full fall-back to fixed menus. Monitoring shows cost, latency and every call.

## Before production

Connect the WhatsApp Business webhook and approve the message templates; review Hindi and Telugu text; run load and failure tests at real volume; define coordinator staffing and service levels; add a trusted location feed; complete the security review, backups and monitoring; then pilot at one facility.
