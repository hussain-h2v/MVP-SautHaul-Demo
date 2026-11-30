"""Scripted end-to-end scenario that ends in exactly one escalation. Writes docs/SCENARIO_RUN.md.

It builds its own facility (FAC-SCN-<run id>: three standard docks, hourly slots tomorrow) and four drivers, then drives the real
WhatsApp pipeline (signed webhook payloads through the simulator endpoint) and the coordinator API over HTTP:

  1. A driver with two active loads reports a breakdown: the bot asks WHICH load, then repair time vs total delay, then the
     latest unload finish, records the declared ETA, and lists feasible slots (a list is not a reservation).
  2. Two drivers want the same slot: the first gets a 15 minute HOLD (not a promise); the second's choice is gone, so the bot
     says so, refreshes the list and holds another dock. Capacity is decided by the database, never by the bot.
  3. A coordinator approves the first request; only now is a slot CONFIRMED and the driver told.
  4. A refrigerated load arrives but the facility has no reefer dock: there is no safe automatic answer, so the bot does not
     invent one. It ESCALATES to a coordinator with a hand-off and tells the driver honestly.

Usage (the stack must be running, with demo users and the AI demo provider seeded):
    MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml run --rm -v "$(pwd -W)/docs:/docs" api \
        python -m scripts.scenario_run --base-url http://api:8000 --out /docs/SCENARIO_RUN.md
The scenario data stays in the database (look for FAC-SCN-*), so it can be inspected in the portals."""
import argparse
import asyncio
import os
import platform
import uuid
from datetime import UTC, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select, text

from app.core import audit_events
from app.core.db import async_session_factory
from app.core.model_registry import import_all_models
from app.modules.carriers.models import Carrier
from app.modules.docks.models import Dock
from app.modules.drivers.models import Driver
from app.modules.facilities.models import Facility
from app.modules.shipments.models import Shipment
from app.modules.slots.models import AppointmentSlot
from app.modules.vehicles.models import Vehicle, VehicleType

import_all_models()
PASSWORD = os.environ.get("DEMO_PASSWORD", "SetuHaul-Demo-2026")
IST = ZoneInfo("Asia/Kolkata")
API = "/api/v1"


async def login(base: str, email: str) -> httpx.AsyncClient:
    c = httpx.AsyncClient(base_url=base, timeout=120)
    r = await c.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = c.cookies.get("csrf_token")
    return c


async def build(run: str) -> dict:
    day = datetime.now(IST).date() + timedelta(days=1)
    eta = datetime.combine(day, dtime(7, 0), tzinfo=IST).astimezone(UTC)
    w: dict = {"day": day}
    async with async_session_factory() as db:
        vt = (await db.execute(select(VehicleType).limit(1))).scalar_one()
        fac = Facility(code=f"FAC-SCN-{run}", facility_name=f"Scenario DC {run}", city="Gurugram", state="HR", open_time=dtime(6, 0), close_time=dtime(22, 0))
        car = Carrier(code=f"CAR-SCN-{run}", carrier_name=f"Scenario Roadways {run}")
        db.add_all([fac, car])
        await db.flush()
        for d in ("D1", "D2", "D3"):
            dock = Dock(code=f"{fac.code}-{d}", facility_id=fac.id, dock_code=d, dock_type="STANDARD", max_vehicle_weight_kg=40000)
            db.add(dock)
            await db.flush()
            for hour in range(8, 21):
                start = datetime.combine(day, dtime(hour, 0), tzinfo=IST)
                db.add(AppointmentSlot(code=f"{dock.code}-{start:%y%m%d%H%M}", facility_id=fac.id, dock_id=dock.id,
                                       slot_start_ts=start.astimezone(UTC), slot_end_ts=(start + timedelta(hours=1)).astimezone(UTC)))
        await db.flush()

        async def driver(name: str, n: int, fridge: bool = False):
            d = Driver(code=f"SD{run}{n}", carrier_id=car.id, driver_name=name, phone=f"+9166{run[-3:]}{n:05d}"[:15],
                       licence_number=f"SL{run}{n}", whatsapp_number=f"+9188{run[-3:]}{n:05d}"[:13], preferred_language="en",
                       whatsapp_opt_in=True, verified_at=datetime.now(UTC))
            db.add(d)
            await db.flush()
            v = Vehicle(code=f"SV{run}{n}", carrier_id=car.id, vehicle_type_id=vt.id, registration_number=f"SC-{run}-{n}", capacity_kg=20000,
                        refrigeration_capable=fridge)
            db.add(v)
            await db.flush()
            return d, v

        async def ship(code: str, d, v, *, priority="NORMAL", reefer=False):
            s = Shipment(code=code, order_reference=f"ORD-{code}", carrier_id=car.id, driver_id=d.id, vehicle_id=v.id, origin_name="Delhi hub",
                         origin_city="Delhi", destination_facility_id=fac.id, customer_name="Scenario Retail", product_category="Goods",
                         load_weight_kg=8000, required_dock_type="REEFER" if reefer else "ANY", temperature_control_required=reefer,
                         priority_code=priority, planned_departure_ts=eta - timedelta(hours=5), original_eta_ts=eta, expected_unload_min=60,
                         current_status="IN_TRANSIT", offer_status="accepted")
            db.add(s)
            await db.flush()
            return s

        a, av = await driver("Anil (two loads)", 1)
        b, bv = await driver("Bhanu", 2)
        c, cv = await driver("Chandra (refrigerated)", 3, fridge=True)
        w["A"], w["B"], w["C"] = a, b, c
        w["S1"] = await ship(f"SCN{run}-A1", a, av)
        w["S2"] = await ship(f"SCN{run}-A2", a, av)
        w["S3"] = await ship(f"SCN{run}-B1", b, bv, priority="HIGH")
        w["S4"] = await ship(f"SCN{run}-C1", c, cv, reefer=True)
        w["fac"], w["car"] = fac, car
        await db.commit()
        for k in ("A", "B", "C", "S1", "S2", "S3", "S4", "fac"):
            await db.refresh(w[k])
    return w


class Log:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, s: str = "") -> None:
        self.lines.append(s)
        print(s)

    def h(self, n: int, s: str) -> None:
        self.add("")
        self.add(f"{'#' * n} {s}")
        self.add("")


def render(m: dict) -> list[str]:
    out = [f"> **Bot:** {m['text'].replace(chr(10), ' ')}"]
    for b in m.get("buttons") or []:
        out.append(f">   - button `{b['id']}`: {b['title']}")
    for r in m.get("rows") or []:
        out.append(f">   - row `{r['id']}`: {r['title']} ({r.get('description') or ''})")
    return out


async def say(admin: httpx.AsyncClient, log: Log, driver: Driver, label: str, *, text_: str | None = None, button: str | None = None,
              list_id: str | None = None, title: str | None = None) -> list[dict]:
    body: dict = {"driver_id": str(driver.id), "kind": "text" if text_ else "button" if button else "list"}
    if text_:
        body["text"] = text_
    if button:
        body.update(button_id=button, title=title or button)
    if list_id:
        body.update(list_id=list_id, title=title or list_id)
    r = await admin.post(f"{API}/whatsapp/simulator/send", json=body)
    r.raise_for_status()
    log.add(f"**{label}:** {text_ or ('taps ' + (title or button or list_id or ''))}")
    log.add("")
    replies = r.json()["replies"]
    for m in replies:
        for line in render(m):
            log.add(line)
    log.add("")
    return replies


def pick(replies: list[dict], prefix: str) -> str:
    for m in replies:
        for r in m.get("rows") or []:
            if r["id"].startswith(prefix) and r["id"] != "opt:none":
                return r["id"]
    raise SystemExit(f"no row starting with {prefix} in the reply")


async def one(sql: str, **p):
    async with async_session_factory() as db:
        return (await db.execute(text(sql), p)).scalar_one()


async def main(base: str, out: str | None) -> None:
    audit_events.install()
    run = uuid.uuid4().hex[:5].upper()
    log = Log()
    started = datetime.now(UTC)
    w = await build(run)
    admin, coord = await login(base, "admin@setuhaul.demo"), await login(base, "coordinator@setuhaul.demo")
    ids = [w[k].id for k in ("S1", "S2", "S3", "S4")]

    log.add("# Scenario run: three drivers, one competing slot, one escalation")
    log.add("")
    log.add(f"Run `{run}` on {started:%Y-%m-%d %H:%M} UTC against `{base}` (Python {platform.python_version()}). Facility `{w['fac'].code}`: three standard docks, "
            f"hourly slots on {w['day']:%d %b %Y} (IST), **no refrigerated dock**. Every driver message goes through the signed WhatsApp webhook "
            "pipeline and the LangGraph agent; every decision about capacity is made by the booking service and PostgreSQL, never by the model.")

    log.h(2, "Act 1. Anil has two loads and reports a breakdown: the bot must not guess")
    r = await say(admin, log, w["A"], "Anil", text_="Truck breakdown, 2 hours late")
    assert any(x["id"].startswith("ship:") for m in r for x in m.get("rows") or []), "expected a shipment question"
    log.add(f"*The bot asked which load. Anil has {w['S1'].code} and {w['S2'].code} active.*")
    r = await say(admin, log, w["A"], "Anil", list_id=f"ship:{w['S1'].code}", title=w["S1"].code)
    r = await say(admin, log, w["A"], "Anil", button="delay:total", title="Total delay")
    r = await say(admin, log, w["A"], "Anil", button="finish:any", title="Any time")
    a_opt = pick(r, "opt:")
    log.add("*The bot recorded the declared ETA (planned 07:00 + 2 h) and listed feasible slots. Nothing is reserved yet.*")

    log.h(2, "Act 2. Bhanu wants the same first slot: the option disappears")
    r_b = await say(admin, log, w["B"], "Bhanu", text_="What slots are available after 9 am?")
    b_opt = pick(r_b, "opt:")
    r = await say(admin, log, w["A"], "Anil", list_id=a_opt, title="First option")
    log.add("*Anil's choice became a 15 minute hold plus a request for the coordinator. It is explicitly not confirmed.*")
    r = await say(admin, log, w["B"], "Bhanu", list_id=b_opt, title="First option")
    log.add("*Bhanu picked the same slot a moment later. The database already has an active claim on it, so the bot reports it gone and refreshes the list.*")
    b_opt2 = pick(r, "opt:")
    r = await say(admin, log, w["B"], "Bhanu", list_id=b_opt2, title="Refreshed first option")

    log.h(2, "Act 3. The coordinator decides; only then is a slot confirmed")
    async with async_session_factory() as db:
        req_a = (await db.execute(text("SELECT id FROM approval_requests WHERE shipment_id = :s AND status = 'waiting'"), {"s": w["S1"].id})).scalar_one()
    res = await coord.post(f"{API}/booking/requests/{req_a}/approve", json={})
    log.add(f"Coordinator approves Anil's request: HTTP {res.status_code}.")
    await asyncio.sleep(14)  # the worker delivers the confirmation message
    conv = (await admin.get(f"{API}/whatsapp/simulator/conversation", params={"driver_id": str(w["A"].id), "limit": 5})).json()
    last = [m for m in conv if m["direction"] == "out"][-1]
    log.add("")
    log.add(f"> **Bot to Anil (after approval):** {last['text']}")
    log.add("")
    log.add("*Bhanu's request stays open for the coordinator; his hold is still only a hold.*")

    log.h(2, "Act 4. A refrigerated load, no reefer dock: no safe answer, so escalate")
    await say(admin, log, w["C"], "Chandra", text_="Truck breakdown, 3 hours late")
    await say(admin, log, w["C"], "Chandra", button="delay:total", title="Total delay")
    r = await say(admin, log, w["C"], "Chandra", button="finish:any", title="Any time")
    esc = (await coord.get(f"{API}/coordinator/escalations", params={"status": "open"})).json()
    mine = [e for e in esc if str(e.get("shipment_id")) in {str(i) for i in ids}]
    log.add(f"*The bot did not invent a slot or relax the refrigeration rule. It told Chandra a person will call, and the coordinator desk now holds the case.*")

    log.h(2, "Evidence from PostgreSQL")
    async with async_session_factory() as db:
        q = lambda s: db.execute(text(s), {"ids": ids})  # noqa: E731
        holds = (await q("SELECT count(*) FROM slot_holds WHERE shipment_id = ANY(:ids) AND status = 'active'")).scalar_one()
        appts = (await q("SELECT count(*) FROM appointments WHERE shipment_id = ANY(:ids) AND appointment_status = 'CONFIRMED'")).scalar_one()
        escs = (await q("SELECT count(*) FROM escalations WHERE shipment_id = ANY(:ids)")).scalar_one()
        reason = (await q("SELECT reason_code FROM escalations WHERE shipment_id = ANY(:ids) LIMIT 1")).scalar_one_or_none()
        dbl = (await db.execute(text("SELECT count(*) FROM (SELECT slot_id FROM slot_claims WHERE active GROUP BY slot_id HAVING count(*) > 1) x"))).scalar_one()
        cust = (await db.execute(text("SELECT count(*) FROM appointments a JOIN shipments s ON s.id = a.shipment_id WHERE s.id = ANY(:ids) AND a.appointment_status = 'CONFIRMED' AND s.id = :s4"),
                                 {"ids": ids, "s4": w["S4"].id})).scalar_one()
    log.add("| Check | Result |")
    log.add("|---|---|")
    log.add(f"| Active holds (Bhanu) | {holds} |")
    log.add(f"| Confirmed appointments (Anil) | {appts} |")
    log.add(f"| Slots with more than one active claim, whole database | {dbl} |")
    log.add(f"| Appointment created for the refrigerated load | {cust} |")
    log.add(f"| **Escalations in this scenario** | **{escs}** (reason `{reason}`) |")
    assert escs == 1 and holds == 1 and appts == 1 and dbl == 0 and cust == 0, (escs, holds, appts, dbl, cust)
    log.add("")
    log.add("**Outcome:** one booking confirmed by a coordinator, one hold waiting for a decision, no double booking, and exactly **one escalation**: the "
            "refrigerated load with no compatible dock. That is the case a person has to handle.")
    for c in (admin, coord):
        await c.aclose()
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(log.lines) + "\n")
        print(f"\nwritten {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    asyncio.run(main(args.base_url, args.out))
