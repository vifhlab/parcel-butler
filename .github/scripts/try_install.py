"""Adds Parcel Butler to a brand new Home Assistant OS, from its own screens, then tries the card and the settings.

What is wrong is listed at the end, and fails the run. Screenshots and answers go to <folder>/out.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from typing import Any

import aiohttp
from playwright.async_api import Page, async_playwright

TEMP = Path(sys.argv[1])
OUT = TEMP / "out"
URL = "http://127.0.0.1"  # a new Home Assistant OS answers on port 80, where port 8123 sends too
CLIENT = f"{URL}/"
SSH = ["ssh", "-i", str(TEMP / "key"), "-p", "22222", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=10", "root@127.0.0.1"]
START = time.monotonic()
wrong: list[str] = []


def say(*what: Any) -> None:
    print(f"[{time.monotonic() - START:6.0f}s]", *what, flush=True)


def check(ok: Any, what: str) -> None:
    say("OK   " if ok else "WRONG", what)
    if not ok:
        wrong.append(what)


class HA:
    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.session, self.tokens = session, {}
        self.until = 0.0

    async def up(self, seconds: float = 480) -> None:
        last = ""
        async with asyncio.timeout(seconds):
            while True:
                try:
                    async with self.session.get(f"{URL}/api/onboarding", timeout=aiohttp.ClientTimeout(total=5)) as r:
                        if r.status in (200, 401, 404):
                            return
                        now = f"{r.status} {(await r.text())[:200]}"
                except (aiohttp.ClientError, TimeoutError) as err:
                    now = f"{type(err).__name__} {err}"
                if now != last:
                    say("Not yet:", now)
                    last = now
                await asyncio.sleep(3)

    async def token(self, **grant: str) -> str:
        if grant or time.time() > self.until - 120:
            grant = grant or {"grant_type": "refresh_token", "refresh_token": self.tokens["refresh_token"]}
            async with self.session.post(f"{URL}/auth/token", data={**grant, "client_id": CLIENT}) as r:
                self.tokens |= await r.json()
                self.until = time.time() + self.tokens["expires_in"]
        return self.tokens["access_token"]

    async def rest(self, method: str, path: str, body: Any = None, auth: bool = True) -> Any:
        head = {"Authorization": f"Bearer {await self.token()}"} if auth else {}
        async with self.session.request(method, URL + path, json=body, headers=head, timeout=aiohttp.ClientTimeout(total=300)) as r:
            text = await r.text()
            if r.status >= 400:
                raise RuntimeError(f"{method} {path}: {r.status} {text[:500]}")
            try:
                return json.loads(text)
            except ValueError:
                return text

    async def ws(self, kind: str, **body: Any) -> Any:
        async with self.session.ws_connect(f"{URL}/api/websocket", max_msg_size=0) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": await self.token()})
            assert (await ws.receive_json())["type"] == "auth_ok"
            await ws.send_json({"id": 1, "type": kind, **body})
            async with asyncio.timeout(300):
                answer = await ws.receive_json()
        if not answer.get("success"):
            raise RuntimeError(f"{kind}: {answer.get('error')}")
        return answer["result"]

    async def supervisor(self, path: str) -> Any:
        return await self.ws("supervisor/api", endpoint=path, method="get")

    async def apps(self) -> dict[str, dict[str, Any]]:
        return {a["slug"].split("_", 1)[1]: a for a in (await self.supervisor("/addons"))["addons"] if "parcel" in a["slug"]}

    async def act(self, action: str, answer: bool = False, /, **data: Any) -> Any:
        result = await self.ws(
            "call_service", domain="parcel_butler", service=action, service_data=data, **({"return_response": True} if answer else {})
        )
        return result.get("response")

    async def parcels(self) -> list[dict[str, Any]]:
        return (await self.act("get_parcels", True))["parcels"]


async def shot(page: Page, name: str) -> None:
    await page.wait_for_timeout(1200)
    await page.screenshot(path=OUT / f"{name}.png")


async def until(what: str, seconds: float, test: Any, pause: float = 5) -> Any:
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        try:
            if found := await test():
                say(f"{what}: after {time.monotonic() - began:.0f} s")
                return found
        except (RuntimeError, TypeError, aiohttp.ClientError, TimeoutError) as err:
            say(f"{what}: {type(err).__name__} {err}")
        await asyncio.sleep(pause)
    check(False, f"{what}: not within {seconds:.0f} s")
    return None


# The settings as the form shows them, across the shadow roots.
FIELDS = """() => { const found = []; const walk = (root) => { for (const e of root.querySelectorAll('*')) {
  if (/^HA-FORM-(BOOLEAN|STRING|SELECT)$|^HA-SELECTOR-(BOOLEAN|NUMBER|TEXT|SELECT)$/.test(e.tagName))
    found.push([e.schema?.name || e.label || '', e.tagName, e.data ?? e.value ?? null, e.label || '']);
  if (e.shadowRoot) walk(e.shadowRoot); } }; walk(document); return found; }"""


async def press(page: Page, *names: str) -> None:
    """The button that has one of these names."""
    for name in names:
        button = page.get_by_role("button", name=name, exact=True)
        if await button.count():
            await button.first.click()
            return
    check(False, f"no button {names}")


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        ha = HA(session)
        await ha.up()
        # The landing page answers first, while Home Assistant itself is downloaded.
        async def ready() -> bool:
            steps = await ha.rest("GET", "/api/onboarding", auth=False)
            return isinstance(steps, list) and any(s.get("step") == "user" for s in steps)
        await until("Home Assistant is ready for its first user", 1500, ready)
        user = await ha.rest("POST", "/api/onboarding/users", {
            "client_id": CLIENT, "name": "Essai", "username": "essai", "password": secrets.token_urlsafe(16), "language": "fr",
        }, auth=False)
        await ha.token(grant_type="authorization_code", code=user["auth_code"])
        for step in ("core_config", "analytics"):
            await ha.rest("POST", f"/api/onboarding/{step}", {})
        await ha.rest("POST", "/api/onboarding/integration", {"client_id": CLIENT, "redirect_uri": f"{URL}/?auth_callback=1"})
        await ha.ws("config/core/update", language="fr", country="FR", time_zone="Europe/Paris")
        config = await ha.rest("GET", "/api/config")
        say("Home Assistant", config["version"], "Supervisor", (await ha.supervisor("/supervisor/info"))["version"])
        check(not await ha.apps(), "no Parcel app before")

        folder = "/mnt/data/supervisor/homeassistant/custom_components"
        subprocess.run([*SSH, f"mkdir -p {folder}"], check=True)
        packed = subprocess.Popen(["tar", "-C", str(TEMP / "pb"), "-c", "parcel_butler"], stdout=subprocess.PIPE)
        subprocess.run([*SSH, f"tar -C {folder} -x"], stdin=packed.stdout, check=True)
        await restart(ha)

        async with async_playwright() as p:
            browser = await p.chromium.launch()
            context = await browser.new_context(viewport={"width": 1100, "height": 1000}, locale="fr-FR", device_scale_factor=2)
            await ha.token()
            tokens = {**ha.tokens, "hassUrl": URL, "clientId": CLIENT, "expires": int(ha.until * 1000)}
            await context.add_init_script(f"if (!localStorage.hassTokens) localStorage.hassTokens = {json.dumps(json.dumps(tokens))}")
            page = await context.new_page()
            errors: list[str] = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            try:
                await tour(ha, page, context)
            except Exception as err:  # noqa: BLE001
                await page.screenshot(path=OUT / "failure.png")
                check(False, f"stopped: {type(err).__name__} {err}")
            (OUT / "browser-errors.txt").write_text("\n".join(errors))
            say("Errors of the pages about us:", [e[:300] for e in errors if "parcel" in e.lower()])
            await browser.close()
    say("Wrong:", *(f"\n - {w}" for w in wrong or ["nothing"]))
    sys.exit(bool(wrong))


async def restart(ha: HA) -> None:
    for _ in range(60):
        try:
            await ha.ws("call_service", domain="homeassistant", service="restart")
        except RuntimeError as err:
            # The Supervisor is still busy with the first start.
            say("Not restarted yet:", err)
            await asyncio.sleep(5)
        except (aiohttp.ClientError, TypeError, TimeoutError):
            break  # cut by the restart
        else:
            break

    async def down() -> bool:
        try:
            async with ha.session.get(f"{URL}/manifest.json", timeout=aiohttp.ClientTimeout(total=3)) as r:
                return r.status != 200
        except (aiohttp.ClientError, TimeoutError):
            return True
    await until("Home Assistant stops", 180, down, 0.5)
    await ha.up()

    async def running() -> bool:
        return (await ha.rest("GET", "/api/config"))["state"] == "RUNNING"
    await until("Home Assistant restarted", 300, running)


async def tour(ha: HA, page: Page, context: Any) -> None:
    # 1. The screen that a new user sees first.
    await page.goto(f"{URL}/config/integrations/dashboard/add?domain=parcel_butler")
    await page.wait_for_timeout(5000)
    await shot(page, "01-ask")
    await press(page, "OK", "Ok", "Oui", "Ajouter")
    await page.get_by_text("Parcel Butler installe et démarre").wait_for(timeout=60000)
    await page.wait_for_timeout(2000)
    await shot(page, "02-form-top")
    fields = await page.evaluate(FIELDS)
    say("Form:", json.dumps(fields, ensure_ascii=False))
    (OUT / "form.json").write_text(json.dumps(fields, ensure_ascii=False, indent=1))
    await page.locator("ha-selector-number").last.evaluate("e => e.scrollIntoView()")
    await shot(page, "03-form-bottom")
    began = time.monotonic()
    await press(page, "Valider", "Soumettre", "Envoyer")
    await page.wait_for_timeout(5000)
    await shot(page, "04-progress")

    # 2. The engine.
    async def entry() -> Any:
        return await ha.ws("config_entries/get", domain="parcel_butler")
    entries = await until("the integration is added", 1200, entry)
    say(f"From the form to the integration: {time.monotonic() - began:.0f} s")
    await shot(page, "05-added")
    entry_id = entries[0]["entry_id"]
    say(json.dumps(entries[0]))
    check(entries[0]["state"] == "loaded", "the integration is loaded")

    # 3. The browser, in the background, while the card already works.
    await page.goto(f"{URL}/parcel-butler")
    say("Page:", page.url, "Panels:", [k for k in await ha.ws("get_panels") if "parcel" in k])
    await page.wait_for_timeout(3000)
    await shot(page, "06-page-empty")

    async def installed() -> bool:
        return (await ha.apps()).get("parcel_browser", {}).get("state") == "started"
    await until("the browser runs", 1200, installed, 10)
    settled: list[bool] = []

    async def known() -> bool:
        engine = (await ha.apps())["parcel_engine"]
        info = await ha.supervisor(f"/addons/{engine['slug']}/info")
        # Its address is written just before the engine restarts: only a state that lasts counts.
        settled.append(info["state"] == "started" and bool(info["options"].get("browser_url")))
        return len(settled) > 2 and all(settled[-3:])
    await until("the engine knows its browser, and has restarted", 180, known)
    wanted = dict(re.findall(r'^(ENGINE|BROWSER)_VERSION = "(.+)"', (TEMP / "pb/parcel_butler/const.py").read_text("utf-8"), re.M))
    for slug, name in (("parcel_engine", "ENGINE"), ("parcel_browser", "BROWSER")):
        app = (await ha.apps()).get(slug)
        info = await ha.supervisor(f"/addons/{app['slug']}/info") if app else {}
        kept = {k: info.get(k) for k in ("version", "version_latest", "state", "watchdog", "boot", "options", "apparmor", "rating")}
        say(slug, json.dumps(kept))
        check(info.get("state") == "started" and info.get("watchdog"), f"{slug} runs, with its watchdog")
        check(info.get("version") == wanted[name], f"{slug} is at version {wanted[name]}")

    ours = [i for i in (await ha.ws("repairs/list_issues"))["issues"] if i["domain"] == "parcel_butler"]
    check(not ours, f"no repair: {ours}")

    # 4. The card: add, then the button "Modifier".
    await ha.act("add_parcel", number="RB123456785FR", name="Colis d'essai", carrier="la-poste")
    await page.reload()
    row = page.locator("button.row").first
    await row.wait_for(timeout=60000)
    await shot(page, "07-page-parcel")
    await row.click()
    await page.get_by_role("button", name="Modifier", exact=True).click()
    await shot(page, "08-edit")
    labels = page.locator("form.edit input")
    check(await labels.count() == 3, "the form has a name, a carrier and a number")
    offered = await page.locator("datalist option").evaluate_all("all => all.map(o => o.value)")
    check(len(offered) > 100, f"{len(offered)} carriers suggested")
    say([o for o in offered if "ainiao" in o or "UPS" in o])
    await labels.nth(0).fill("Cadeau de Léa")
    await labels.nth(1).fill("UPS")
    await labels.nth(2).fill("1Z999AA10123456784")
    await page.locator("form.edit button[type=submit]").click()

    async def edited() -> Any:
        parcels = await ha.parcels()
        return next((q for q in parcels if (q["name"], q["carrier"], q["number"]) == ("Cadeau de Léa", "ups", "1Z999AA10123456784")), None)
    parcel = await until("the parcel is changed", 60, edited, 2)
    say(json.dumps(parcel, ensure_ascii=False))
    await shot(page, "09-edited")
    check(await page.locator("form.edit").count() == 0, "the form is closed")
    check(await page.get_by_text("Cadeau de Léa").count(), "the card shows the new name")

    # A carrier that requires the browser.
    await ha.act("add_parcel", number="12345678", name="Point relais", carrier="mondial-relay", postcode="75001")

    async def asked() -> Any:
        found = next((q for q in await ha.parcels() if q["name"] == "Point relais"), {})
        return found if found.get("error") or found.get("events") or found.get("needs") else None
    relay = await until("Mondial Relay answers", 180, asked)
    say(json.dumps(relay, ensure_ascii=False))
    check(relay and relay["error"] != "browser_needed", "the browser is used")

    # 5. The card on a dashboard, on a computer and on a phone.
    await ha.ws("lovelace/dashboards/create", url_path="essai-colis", title="Essai", require_admin=False, show_in_sidebar=True)
    await ha.ws("lovelace/config/save", url_path="essai-colis", config={"views": [{"title": "Essai", "cards": [{"type": "custom:parcel-butler-card"}]}]})
    await page.goto(f"{URL}/essai-colis/0")
    await page.locator("parcel-butler-card button.row").first.wait_for(timeout=60000)
    await shot(page, "10-dashboard")
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.reload()
    await page.locator("parcel-butler-card button.row").first.click()
    await page.get_by_role("button", name="Modifier", exact=True).first.click()
    await shot(page, "11-phone")
    await page.set_viewport_size({"width": 1100, "height": 1000})

    # 6. After a restart, everything is still there.
    await restart(ha)
    check(len(await ha.parcels()) == 2, "the parcels are kept after a restart")
    states = {k: v["state"] for k, v in (await ha.apps()).items()}
    check(states == {"parcel_engine": "started", "parcel_browser": "started"}, f"the apps after a restart: {states}")

    # 7. The browser can be turned off, and all leaves with the integration.
    await page.goto(f"{URL}/config/integrations/integration/parcel_butler")
    await page.wait_for_timeout(4000)
    await shot(page, "12-integration")
    flow = await ha.rest("POST", "/api/config/config_entries/options/flow", {"handler": entry_id})
    shown = {f["name"]: (f.get("description") or {}).get("suggested_value", f.get("default")) for f in flow["data_schema"]}
    say("Settings:", json.dumps(shown))
    check(shown["browser"] is True, "the settings show the browser on")
    answer = {k: v for k, v in shown.items() if v not in (None, "")} | {"browser": False}
    await ha.rest("POST", f"/api/config/config_entries/options/flow/{flow['flow_id']}", answer)

    async def removed() -> bool:
        return "parcel_browser" not in await ha.apps()
    await until("the browser is removed", 300, removed)
    await ha.rest("DELETE", f"/api/config/config_entries/entry/{entry_id}")

    async def gone() -> bool:
        return not await ha.apps()
    await until("the apps leave with the integration", 300, gone)
    repositories = [r["source"] for r in await ha.supervisor("/store/repositories")]
    check(not any("parcel" in r for r in repositories), f"the repository is removed: {repositories}")


asyncio.run(main())
