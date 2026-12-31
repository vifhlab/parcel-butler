"""Where to collect a parcel: from its carrier, or else from the mail that says that it is there."""

from datetime import timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.mail.parse import open_mail, read_mail
from custom_components.parcel_butler.parcels import Parcel

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails, track
from .test_integration import act, parcels

UPS_SHOP = "UPS <mcinfo@ups.com>"
POINT = "Corner Shop, 12 High Street, 63000 Springfield"


def pickup(sender: str, subject: str, text: str = "", html: str = "") -> str:
    reading = read_mail(open_mail(raw(sender, subject, text, html)))
    assert reading and reading.stage == "ready_for_pickup"
    return reading.pickup


def ready(point: str) -> bytes:
    return raw(UPS_SHOP, "Your package is ready for pickup", f"Tracking number: {UPS}\nPickup point\n{point}\n")


@pytest.mark.parametrize(("sender", "subject", "text", "html", "expected"), [
    ("Mondial Relay <noreply@mondialrelay.fr>", "Votre colis 12345678 est disponible 📦", "",
     "<div>Votre colis n°<a href='https://example.com'>12345678</a> est</div><div>disponible !</div><div>CODE DE RETRAIT</div><div>000000</div><div>LOCKER</div><div><span>LOCKER 24/7 GARE</span><br>avenue Exemple<br>75000 VILLE</div>"
     "<div>RETRAIT JUSQU’AU</div>", "LOCKER 24/7 GARE, avenue Exemple, 75000 VILLE"),
    ("Mondial Relay <noreply@mondialrelay.fr>", "Votre colis est disponible en Point Relais",
     "Votre colis 12345678 est disponible dans votre Point Relais® LES FLEURS - 1 rue Exemple 75000 Ville-Haute. Venez vite.", "",
     "LES FLEURS, 1 rue Exemple 75000 Ville-Haute"),
    ("DPD Pickup <dpd@network1.pickup.fr>", "Votre colis est arrivé en relais Pickup",
     "Votre colis est disponible en relais.\nDétails du relais Pickup\nTABAC DU CENTRE\n3 rue Exemple\n75000 VILLE\nVoir sur la carte", "",
     "TABAC DU CENTRE, 3 rue Exemple, 75000 VILLE"),
    ("DHL <noreply@dhl.de>", "Ihr Paket liegt zur Abholung bereit", "Ihr Abholort:\nPackstation 101\nMusterstr. 1\n53113 Musterstadt", "",
     "Packstation 101, Musterstr. 1, 53113 Musterstadt"),
    ("UPS <mcinfo@ups.com>", "Your package is ready for pickup", "Your pickup point\nCorner Shop\n1 High Street\nLondon SW1A 1AA", "",
     "Corner Shop, 1 High Street, London SW1A 1AA"),
    ("UPS <mcinfo@ups.com>", "Your package is ready for pickup", "Pickup location\nThe Store\n1 Main St\nSpringfield, IL 62701", "",
     "The Store, 1 Main St, Springfield, IL 62701"),
    ("PostNL <noreply@postnl.nl>", "Je pakket ligt klaar", "Je pakket ligt klaar.\nAfhaalpunt\nDe Winkel\nDorpsstraat 1\n1234 AB Dorp", "",
     "De Winkel, Dorpsstraat 1, 1234 AB Dorp"),
    ("InPost <info@inpost.pl>", "Paczka gotowa do odbioru", "Paczkomat\nABC01M\nul. Prosta 1\n00-001 Warszawa", "",
     "ABC01M, ul. Prosta 1, 00-001 Warszawa"),
    # Without a whole address, or when a title is only a word of the mail: nothing rather than anything.
    ("DPD Pickup <dpd@network1.pickup.fr>", "Votre colis est arrivé en relais Pickup",
     "Votre relais Pickup\nHoraires d'ouverture :\nlun. 09:00 - 19:00\nDPD France, 1 rue du Siège\n75000 PARIS", "", ""),
    ("UPS <mcinfo@ups.com>", "Your package is ready for pickup", "How to use a pickup point?\nBring your code 63000 with you.", "", ""),
])
def test_in_a_mail(sender, subject, text, html, expected) -> None:
    assert pickup(sender, subject, text, html) == expected


@pytest.mark.parametrize("subject", [
    "Votre colis 12345678 est disponible !", "Tu paquete ya está disponible", "Il tuo pacco 12345678 è disponibile", "Je pakket is beschikbaar",
])
def test_available_means_ready(subject) -> None:
    pickup("Mondial Relay <noreply@mondialrelay.fr>", subject)


@pytest.mark.parametrize("subject", [
    "L'heure estimée de livraison de votre colis est disponible", "Le suivi de votre colis est disponible",
])
def test_something_else_is_available(subject) -> None:
    reading = read_mail(open_mail(raw("GLS France <no_reply@gls-france.com>", subject, "Consultez votre suivi.")))
    assert reading is None or reading.stage != "ready_for_pickup"


def test_only_once_it_is_there() -> None:
    reading = read_mail(open_mail(raw(UPS_SHOP, "Your package is out for delivery", f"Pickup point\nCorner Shop\n1 High Street\n63000 Springfield\n{UPS}")))
    assert reading and reading.pickup == ""


async def test_the_carrier_knows_better_than_the_mail(hass, engine, new_entry, inbox) -> None:
    entry = await new_entry(MAILBOX)
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit", "events": []}}
    await mails(hass, entry, inbox, ready("Corner Shop\n12 High Street\n63000 Springfield"))
    (parcel,) = await parcels(hass)
    assert (parcel["pickup_point"], parcel["pickup_until"]) == (POINT, None)

    engine.answer = {"carrier": "ups", "result": {
        "current_stage": "ready_for_pickup", "events": [], "pickup_point": "THE LOCKER\n1  Station Road\n63000 Springfield\n",
        "pickup_deadline": "2030-01-04",
    }}
    await track(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["pickup_point"], parcel["pickup_until"]) == ("THE LOCKER, 1 Station Road, 63000 Springfield", "2030-01-04")

    # Read again, the mail does not take it back, and neither does an answer that says nothing of it.
    engine.answer = {"carrier": "ups", "result": {"current_stage": "ready_for_pickup", "events": []}}
    await mails(hass, entry, inbox, ready("Corner Shop\n12 High Street\n63000 Springfield"))
    await track(hass, entry)
    assert (await parcels(hass))[0]["pickup_point"].startswith("THE LOCKER")


async def test_anything_else_is_not_a_pickup_point(hass, engine, new_entry) -> None:
    await new_entry()
    engine.answer = {"carrier": "ups", "result": {
        "current_stage": "ready_for_pickup", "events": [], "pickup_point": {"name": "x"}, "pickup_deadline": "soon",
    }}
    await act(hass, "add_parcel", number=UPS)
    (parcel,) = await parcels(hass)
    assert (parcel["pickup_point"], parcel["pickup_until"]) == ("", None)


def test_two_entries_of_the_same_parcel() -> None:
    now = dt_util.utcnow()
    first = Parcel(added=now.isoformat(), pickup="From a mail")
    first.absorb(Parcel(added=now.isoformat(), pickup="From the carrier", pickup_sure=True, pickup_until="2030-01-04"), now)
    assert (first.pickup, first.pickup_sure, first.pickup_until) == ("From the carrier", True, "2030-01-04")


@pytest.mark.parametrize(("steps", "point", "collected"), [
    (["delivered", "ready_for_pickup", "out_for_delivery"], None, True),
    (["delivered", "out_for_delivery"], None, False),
    (["delivered", "in_transit"], POINT, True),  # no step says that it waited there
    (["delivered", "out_for_delivery", "ready_for_pickup"], POINT, False),  # brought home in the end
])
async def test_collected_or_delivered(hass, engine, new_entry, steps, point, collected) -> None:
    now = dt_util.utcnow()
    engine.answer = {"carrier": "ups", "result": {"current_stage": "delivered", "pickup_point": point, "events": [
        {"time": (now - timedelta(hours=i)).isoformat(), "description": stage, "stage": stage} for i, stage in enumerate(steps)
    ]}}
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await track(hass, entry)
    (parcel,) = [entry.runtime_data.summary(p) for p in entry.runtime_data.parcels.values()]
    assert (parcel["stage"], parcel["collected"]) == ("delivered", collected)
