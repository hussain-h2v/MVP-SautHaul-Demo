# Decision register: the 13 decisions

Final answers for the production platform (PostgreSQL, FastAPI, LangGraph agent, four portals). Each has the answer, the reason, the trade-off and the evidence you can run or read. The earlier prototype-era draft is kept in [02_decision_register_prototype_draft.md](02_decision_register_prototype_draft.md); build decisions are numbered in [DECISIONS.md](DECISIONS.md) (cited as "D#" below).

Three states are never mixed up: **an option** (shown, reserves nothing), **a hold** (15 minutes, non-binding, one per shipment) and **a booking** (`CONFIRMED`, the only promise). The model only reads text; capacity is decided by code and PostgreSQL.

---

## 1. What must we collect before showing options?

**Answer.** Three things: which shipment, a usable new ETA, and any limit the driver states (the latest time unloading must finish). If the driver says "2 hours late" the bot asks whether that is repair time or total delay, because only the total changes the ETA. It never asks for anything the database already knows: dock type, weight, temperature need, priority, facility rules.

**Reason.** Asking a driver for stored facts adds friction and invites inconsistent answers; guessing the missing three produces a slot that is wrong.

**Trade-off.** Up to four short turns before options appear, and the system must trust its own master data.

**Evidence.** `docs/SCENARIO_RUN.md` (Act 1); `backend/tests/test_m8_agent.py::test_delay_conversation_english_end_to_end`, `::test_options_never_start_before_the_drivers_new_eta`; the same flow in Hindi and Telugu tests.

## 2. How does a conversation bind to the right driver, shipment and appointment?

**Answer.** The driver is the verified WhatsApp number, never anything typed. One active shipment binds automatically; two or more make the bot ask with a list and then resume the driver's original message. A cancelled or completed shipment is reported, never worked on. Conversation state is checkpointed per thread, so it survives restarts.

**Reason.** Audit issue D: `DRV003`, `DRV004`, `DRV006` and `DRV007` each have two active shipments; guessing would change the wrong load. Identity from message text is an attack surface.

**Trade-off.** One extra tap for drivers with two loads.

**Evidence.** `sql/audit/04_drivers_with_multiple_active_shipments.sql`; `test_two_active_shipments_ask_with_a_list_then_continue`, `test_message_cannot_make_the_bot_act_for_another_driver`, `test_cancelled_shipment_is_reported_not_worked_on`; D67, D71, D73.

## 3. How do we set the revised ETA, and how sure are we?

**Answer.** The declared ETA is planned ETA plus the delay, or the time the driver states, stored as a new `eta_updates` row (history is never overwritten) with source `DRIVER_DECLARED`. A clear figure is `MEDIUM` confidence; a vague or relative answer is `LOW` and flagged for human review. The effective ETA is the latest update; a range uses its upper bound. The sweeper flags ETAs that have gone stale.

**Reason.** There is no GPS. A system that treats a declaration as fact will over-promise; recording the source and confidence lets a coordinator judge it.

**Trade-off.** Declared ETAs can be wrong or optimistic; LOW-confidence cases create review work.

**Evidence.** `test_repair_time_is_vague_low_confidence_and_flagged_for_review`; `sql/audit/05_conflicting_eta_sources.sql`; D39, D42, D75.

## 4. What makes a slot feasible for a shipment?

**Answer.** All of these, checked in the scheduling service: dock type matches (reefer for temperature-controlled, heavy for heavy loads); vehicle weight within the dock limit; the facility is open; no live dock event (breakdown, maintenance, capacity cut) overlaps; effective-dated facility rules pass; the slot is open and not claimed; it starts no earlier than the driver's ETA; enough consecutive windows exist for the unload time. Starts after 21:00 are allowed only with planner confirmation.

**Reason.** Audit issues A and F: the data shows slots overlapping a dock breakdown (`SLOT-JAI-030`) and nothing in the schema stops a heavy or chilled load landing on the wrong dock.

**Trade-off.** More rejections than a lenient system, each with a stated reason.

**Evidence.** `sql/audit/01_*.sql`, `06_*.sql`; `backend/tests/test_m4_unit.py`, `test_m4_engine.py`; D5, D33, D37.

## 5. What does "available" mean while another driver is deciding?

**Answer.** Showing an option reserves nothing. When a driver picks one, the slot is claimed by a 15-minute hold (hard cap 60 minutes in total). While held, it is unavailable to everyone else; when the hold expires it is released by the sweeper, or inline by whoever wants it next.

**Reason.** Otherwise two drivers are promised the same dock, or a slot stays blocked by someone who has gone quiet.

**Trade-off.** A coordinator who is slow loses the slot for the driver; mitigated by hold extension (up to the cap).

**Evidence.** `docs/INTEGRITY_PROOF.md` (sweep-versus-approve rounds); D34, D35, D55.

## 6. When does an option become a hold, a request, a reservation or a confirmed booking?

**Answer.** Option: read-only list. Driver picks: a hold plus an approval request for the coordinator, with the message "NOT confirmed yet". Coordinator approves: the appointment becomes `CONFIRMED`, and only then is the driver promised the slot. For late-evening starts the appointment is `PENDING_CONFIRMATION` until a planner confirms, and the driver keeps the old slot meanwhile. The bot can never confirm; if a coordinator suggests another slot, the driver's "yes" is executed by the booking service.

**Reason.** Audit issue C: pending rows are holds, not promises. Separating the states removes the stale-promise failure.

**Trade-off.** One human step per change; that is the intended control point.

**Evidence.** `docs/SCENARIO_RUN.md` (Acts 2 and 3); `test_driver_accepts_a_suggested_slot_booking_service_confirms`; D34, D36, D37, D72.

## 7. How do we order simultaneous requests when capacity is short?

**Answer.** Two separate layers.
**(a) A race for one slot** is decided by the database, not by priority: the first valid transaction wins (slot rows locked `FOR UPDATE` in id order, then `UNIQUE(slot_id) WHERE active` on claims); every other caller gets a clean `SLOT_TAKEN` and fresh options.
**(b) Open requests competing for the same slot** are ranked by a pure function: a truck already unloading is fixed first; then a score of priority x1000, lost existing appointment x100, waiting hours x10, earlier start x1 (weights tunable in settings); an exact tie is flagged to a human. A coordinator may choose a different winner only with a written reason of at least 10 characters, stored on the request and in the audit log. Options shown to a driver are ordered approval-free first, earliest start, least spare time, then dock code.

**Reason.** A fair-sounding priority rule must not be able to create a double booking, so integrity (a) is enforced below the application and policy (b) sits above it.

**Trade-off.** In a true race a lower-priority driver can win the slot; the coordinator layer is where priority is applied before holds are approved.

**Evidence.** `docs/INTEGRITY_PROOF.md`; `backend/tests/test_m6_a.py` (competing ranking and override); D35, D38, D59.

## 8. What is the scheduling objective for a facility-level tool?

**Answer.** A proposal-only optimiser compares the current plan, first-come-first-served, and earliest feasible start (priority breaks ties). It reports waiting time, priority-weighted waiting and missed appointments separately, and never writes a booking; applying a move is a separate action through the booking service. Unloads in progress stay fixed.

**Reason.** Start with explainable rules; a heavier solver is justified only if it beats them. On the original four-shipment case the rule tied FCFS, so no solver was built.

**Trade-off.** Not globally optimal.

**Evidence.** `scenarios/phase8_scheduler_comparison.md`; `backend/tests/test_m9_analytics.py` (proposal leaves appointments, claims, holds and audit rows unchanged); `GET /api/v1/insights/optimiser/proposal`.

## 9. How do we handle stale options, cancellations, duplicate messages and retries?

**Answer.** Stale: every choice is re-validated at hold time; a taken slot returns `SLOT_TAKEN`, an infeasible one `SLOT_UNAVAILABLE`, and the bot says so and refreshes the list. Cancellations: a booked shipment cannot be cancelled until its slot is released through the booking service, and cancelling frees the claim. Duplicates: WhatsApp message ids are unique, so a redelivered webhook is ignored. Retries: a repeated `Idempotency-Key` replays the first response for 24 hours, and repeating the same hold is idempotent.

**Reason.** Audit issues G and I: duplicate and retried messages are real in the data, and uniqueness constraints do not cover ambiguous conversations.

**Trade-off.** Extra bookkeeping per request.

**Evidence.** `test_option_taken_by_someone_else_is_refreshed_not_promised`; `backend/tests/test_m8_whatsapp.py` (dedupe); `sql/audit/07_*.sql`; D21, D34, D35, D80.

## 10. What happens when no feasible slot exists?

**Answer.** The system does not invent a slot or relax a rule. It opens an escalation with a hand-off record (shipment facts, ETA, the transcript, a count of why each slot was rejected), tells the driver honestly that a coordinator will contact them, and marks the thread escalated. One open escalation per thread, never duplicates.

**Reason.** "Escalate rather than invent" is the safe failure; a wrong slot costs more than a phone call.

**Trade-off.** A delay surge makes a coordinator queue, which has not been load-tested.

**Evidence.** `docs/SCENARIO_RUN.md` (Act 4, reason `NO_FEASIBLE_SLOT`); `test_no_feasible_slot_escalates_with_full_handoff_and_never_invents`; D40, D76.

## 11. What do we say when the preferred slot is not granted?

**Answer.** Plainly and with a next step: "that slot is no longer available" with a refreshed list; or, if a coordinator rejects, a message that the slot is not possible and a person will follow up; or, if a coordinator proposes another slot, an accept or decline choice. Declining closes the hold and escalates. Reply text comes only from reviewed catalogue strings in English, Hindi and Telugu, with times and docks inserted by code.

**Reason.** A model-written apology can promise things the system cannot do.

**Trade-off.** Replies are less fluent; Hindi and Telugu drafts still need native review.

**Evidence.** `test_driver_declines_a_suggested_slot_escalates_and_frees_the_hold`, `test_accepting_an_expired_offer_refreshes_options`; D57, D70.

## 12. Which decisions require human approval or takeover?

**Answer.** Confirming any slot (coordinator); confirming a start after 21:00 (planner); choosing a competing-request winner other than the ranking's (coordinator, with a reason); any dispute or penalty question; any safety word (accident, fire, medical, robbery; the bot replies 112 and escalates with no model involved); prompt-injection attempts (flagged, never sent to a model); two failed understandings; and a coordinator can take over any conversation, which pauses the bot.

**Reason.** Capacity, money and safety are not for a model to decide.

**Trade-off.** Human load; see decision 10.

**Evidence.** `test_safety_words_escalate_immediately_in_every_language`, `test_disputes_and_penalties_are_out_of_scope_and_escalated`, `test_prompt_injection_is_treated_as_data`; `backend/tests/test_permission_matrix.py`; D52, D68, D77.

## 13. What is the proof that the engine is safe under concurrency and retried requests?

**Answer.** `docs/INTEGRITY_PROOF.md`, produced by `bash demo.sh proof`: separate HTTP clients with separate connections hit the running API, then SQL checks the invariants. Result on the current code: **84 competing requests across five race types, 7 granted, 77 cleanly refused, 5xx errors 0, double bookings 0** (14 of 14 checks). The headline races are 10 and 50 simultaneous holds on one slot (exactly 1 winner each, 9 and 49 `SLOT_TAKEN`), 10 simultaneous approvals of one request (1 appointment), overlapping multi-hour windows, and approval racing the expiry sweeper. The proof also checks that the five partial unique indexes and the `tstzrange EXCLUDE` constraint exist.

**Reason.** A prompt cannot prove integrity; constraints in PostgreSQL can.

**Trade-off.** Proof covers the booking paths on one PostgreSQL instance; it is not a multi-region test.

**Evidence.** `docs/INTEGRITY_PROOF.md`; `backend/tests/test_m4_integrity.py`; `backend/scripts/integrity_proof.py`; D33, D35.
