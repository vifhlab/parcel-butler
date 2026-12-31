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
from urllib.parse import quote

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
    await page.get_by_text("Parcel Engine").first.wait_for(timeout=60000)
    await shot(page, "02-how-to-install")
    check(not await ha.apps(), "nothing is installed without the user")

    # 2. The engine, from the link that this screen gives. In another tab, as a new user would.
    const = (TEMP / "pb/parcel_butler/const.py").read_text("utf-8")
    known = dict(re.findall(r'^(ENGINE_REPOSITORY|ENGINE_REPOSITORY_SLUG|ENGINE_VERSION|BROWSER_VERSION) = "(.+)"', const, re.M))
    slugs = {key: f"{known['ENGINE_REPOSITORY_SLUG']}_{key}" for key in ("parcel_engine", "parcel_browser")}
    store = await context.new_page()
    await store.goto(f"{URL}/_my_redirect/supervisor_addon?addon={slugs['parcel_engine']}&repository_url={quote(known['ENGINE_REPOSITORY'], safe='')}")
    await store.get_by_role("button", name="Ajouter", exact=True).last.click(timeout=60000)
    await store.get_by_role("button", name="Installer", exact=True).wait_for(timeout=180000)
    await shot(store, "03-app-page")

    async def install(slug: str) -> None:
        """What the buttons Install and Start of the page of an app do."""
        began = time.monotonic()
        try:
            await ha.ws("supervisor/api", endpoint=f"/store/addons/{slug}/install", method="post", timeout=None)
        except (RuntimeError, TimeoutError) as err:
            say("Installation:", type(err).__name__, err)  # it can outlast the question

        async def there() -> bool:
            return any(app["slug"] == slug for app in (await ha.apps()).values())
        await until(f"{slug} is installed", 1500, there, 10)
        say(f"{slug}: {time.monotonic() - began:.0f} s")
        await ha.ws("supervisor/api", endpoint=f"/addons/{slug}/start", method="post", timeout=None)

    await press(page, "Suivant", "Valider")
    await page.get_by_text("n'est pas encore installé").wait_for(timeout=30000)
    await install(slugs["parcel_engine"])
    await page.wait_for_timeout(5000)
    await press(page, "Suivant", "Valider")
    await page.get_by_text("Le moteur de suivi est prêt").wait_for(timeout=60000)
    await page.wait_for_timeout(2000)
    await shot(page, "04-form")
    fields = await page.evaluate(FIELDS)
    say("Form:", json.dumps(fields, ensure_ascii=False))
    (OUT / "form.json").write_text(json.dumps(fields, ensure_ascii=False, indent=1))
    await press(page, "Valider", "Soumettre", "Envoyer")

    async def entry() -> Any:
        found = await ha.ws("config_entries/get", domain="parcel_butler")
        return found if found and found[0]["state"] != "setup_in_progress" else None
    entries = await until("the integration is added", 120, entry)
    await shot(page, "05-added")
    entry_id = entries[0]["entry_id"]
    say(json.dumps(entries[0]))
    check(entries[0]["state"] == "loaded", "the integration is loaded")

    # 3. The browser, once a parcel needs it.
    await page.goto(f"{URL}/parcel-butler")
    say("Page:", page.url, "Panels:", [k for k in await ha.ws("get_panels") if "parcel" in k])
    await page.wait_for_timeout(3000)
    await shot(page, "06-page-empty")

    async def repairs() -> dict[str, Any]:
        return {i["issue_id"]: i for i in (await ha.ws("repairs/list_issues"))["issues"] if i["domain"] == "parcel_butler"}

    async def fix(issue: str) -> None:
        """Submit a repair, and wait for its end."""
        flow = await ha.rest("POST", "/api/repairs/issues/fix", {"handler": "parcel_butler", "issue_id": issue})
        step = await ha.rest("POST", f"/api/repairs/issues/fix/{flow['flow_id']}", {})

        async def over() -> bool:
            return issue not in await repairs()
        await until(f"{issue} is fixed ({step['type']})", 300, over)

    check(not await repairs(), f"no repair: {await repairs()}")
    # An invented number whose check digit is right: the engine refuses any other before it asks the carrier.
    await ha.act("add_parcel", number="24563781", name="Point relais", carrier="mondial-relay", postcode="75001")

    async def told() -> bool:
        return "browser_missing" in await repairs()
    await until("the missing browser is told", 300, told)
    await page.reload()
    await page.locator(".missing").wait_for(timeout=60000)
    await shot(page, "06b-browser-missing")
    await install(slugs["parcel_browser"])

    async def waits() -> bool:
        return "engine_settings" in await repairs()
    await until("the browser waits to be connected", 180, waits)
    await page.goto(f"{URL}/config/repairs")
    await shot(page, "06c-repairs")
    await fix("engine_settings")
    for slug, name in (("parcel_engine", "ENGINE"), ("parcel_browser", "BROWSER")):
        info = await ha.supervisor(f"/addons/{slugs[slug]}/info")
        kept = {k: info.get(k) for k in ("version", "version_latest", "state", "watchdog", "boot", "options", "apparmor", "rating")}
        say(slug, json.dumps(kept))
        check(info.get("version") == known[f"{name}_VERSION"], f"{slug} is at version {known[f'{name}_VERSION']}")

    async def quiet() -> bool:
        return not await repairs()
    await until("no repair is left", 180, quiet)
    await page.goto(f"{URL}/parcel-butler")

    # 4. The card: add, then the button "Modifier".
    await ha.act("add_parcel", number="RB123456785FR", name="Colis d'essai", carrier="la-poste")
    await page.reload()
    row = page.locator("button.row", has_text="Colis d'essai")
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
    async def asked() -> Any:
        found = next((q for q in await ha.parcels() if q["name"] == "Point relais"), {})
        return found if found.get("error") not in ("", None, "browser_needed") or found.get("events") or found.get("needs") else None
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

    # 7. An app that is stopped, or uninstalled, is told. Deleting the integration leaves the apps.
    await page.goto(f"{URL}/config/integrations/integration/parcel_butler")
    await page.wait_for_timeout(4000)
    await shot(page, "12-integration")
    await ha.ws("supervisor/api", endpoint=f"/addons/{slugs['parcel_browser']}/stop", method="post", timeout=None)

    async def stopped() -> bool:
        return "apps_stopped" in await repairs()
    await until("the stopped browser is told", 300, stopped)
    await fix("apps_stopped")
    check((await ha.apps())["parcel_browser"]["state"] == "started", "the browser runs again")
    await ha.ws("supervisor/api", endpoint=f"/addons/{slugs['parcel_engine']}/uninstall", method="post", timeout=None)

    async def missing() -> bool:
        return "engine_missing" in await repairs()
    await until("the missing engine is told", 180, missing)
    await page.goto(f"{URL}/parcel-butler")
    await page.locator(".missing").first.wait_for(timeout=60000)
    await shot(page, "13-engine-missing")
    await ha.rest("DELETE", f"/api/config/config_entries/entry/{entry_id}")
    check(not await repairs(), "the repairs leave with the integration")
    check("parcel_browser" in await ha.apps(), "the apps stay")


asyncio.run(main())
