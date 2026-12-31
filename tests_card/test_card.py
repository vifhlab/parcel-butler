"""The card, in a browser: what it shows, and what it asks Home Assistant when it is used."""


from conftest import Card, parcel
from playwright.sync_api import expect
import pytest

PIXEL = "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="


# --- The list ---


def test_sections(card) -> None:
    card.show(
        parcel("a", title="Une lampe"), parcel("b", title="Un livre", number="", needs="number", stage="shipped"),
        delivered=[parcel("c", title="Un pull", stage="delivered", delivered="2026-12-29T15:00:00+01:00")],
        problems=[parcel("d", title="Un vase", stage="returned"), parcel("e", title="Une chaise", stage="exception")],
    )
    expect(card.page.locator("h2")).to_have_text("Mes colis")
    expect(card.page.locator("h3")).to_have_text(["À compléter", "En cours", "Livrés récemment"])
    # A parcel with a problem is still in progress: only the returned ones come from that list.
    expect(card.page.locator(".name")).to_have_text(["Un livre", "Une lampe", "Un vase", "Un pull"])
    expect(card.page.locator(".stage")).to_have_text(["Expédié", "En route", "Renvoyé", "Livré"])


def test_nothing_to_show(card) -> None:
    expect(card.show().page.locator(".empty")).to_have_text("Aucun colis en cours")
    card.give({})
    expect(card.page.locator(".empty")).to_have_text("Intégration Parcel Butler introuvable")


def test_just_installed(card) -> None:
    """Without a mailbox or an account, nothing comes by itself: the card tells what to do, to who can do it."""
    card.page.evaluate("sources = []")
    card.show()
    expect(card.page.locator(".start")).to_contain_text("Ajouter une boîte mail")
    link = card.page.get_by_role("link", name="Ajouter une boîte mail")
    expect(link).to_have_attribute("href", "/config/integrations/integration/parcel_butler")
    card.show(parcel())
    expect(link).to_have_count(0)
    card.page.evaluate("user = {is_admin: false}")
    card.show()
    expect(card.page.locator(".empty")).to_be_visible()
    expect(link).to_have_count(0)
    card.page.evaluate("user = {is_admin: true}; sources = ['read_account']")
    card.show(language="en")
    expect(card.page.locator(".empty")).to_have_text("No parcel on its way")
    expect(card.page.get_by_role("link")).to_have_count(0)


def test_the_tracking_link_is_for_administrators(card) -> None:
    card.show(parcel(needs="trackingUrl"))
    expect(card.page.locator(".ask input")).to_be_visible()
    card.page.evaluate("user = {is_admin: false}")
    card.show(parcel(needs="trackingUrl"))
    expect(card.page.locator(".news")).to_contain_text("Un administrateur doit coller le lien de suivi")
    expect(card.page.locator(".ask")).to_have_count(0)
    card.show(parcel(needs="postcode"))
    expect(card.page.locator(".ask input")).to_be_visible()


def test_settings_of_the_card(card) -> None:
    done = [parcel(stage="delivered")]
    card.show(delivered=done, config={"title": "Colis", "show_delivered": False, "show_add": False})
    expect(card.page.locator("h2")).to_have_text("Colis")
    expect(card.page.locator(".parcel")).to_have_count(0)
    expect(card.button("Ajouter un colis")).to_be_hidden()
    card.page.evaluate("document.querySelector('#it').setConfig({})")
    expect(card.page.locator("h2")).to_have_text("Mes colis")
    expect(card.page.locator(".parcel")).to_have_count(1)
    expect(card.button("Ajouter un colis")).to_be_visible()


def test_what_the_editor_of_dashboards_asks(card) -> None:
    form = card.page.evaluate("""() => {
        const type = customElements.get("parcel-butler-card"), form = type.getConfigForm(), card = new type();
        return [form.schema.map((f) => [f.name, form.computeLabel(f)]), type.getStubConfig(), card.getCardSize(),
                card.getGridOptions().columns, customCards.map((c) => c.type)];
    }""")
    assert form == [
        [["title", "Titre"], ["show_delivered", "Montrer les colis livrés"], ["show_add", "Montrer le bouton d'ajout"]],
        {}, 4, 12, ["parcel-butler-card"],
    ]


@pytest.mark.parametrize(("language", "title"), [
    ("en-GB", "My parcels"), ("de", "Meine Pakete"), ("es", "Mis paquetes"), ("it", "I miei pacchi"), ("sv", "My parcels"),
])
def test_languages(card, language, title) -> None:
    card.show(parcel())
    expect(card.page.locator("h2")).to_have_text("Mes colis")
    card.show(parcel(), language=language)
    expect(card.page.locator("h2")).to_have_text(title)
    expect(card.page.locator(".parcel")).to_have_count(1)


def test_nothing_from_a_mail_is_read_as_html(card) -> None:
    bad = "<img src=x onerror=\"document.title='run'\">"
    box = card.show(parcel(
        title=bad, shop=bad, contents=bad + "2", status=bad, subject=bad, note=bad + "3", order=bad, stage="ready_for_pickup",
        pickup_point=bad, events=[{"time": bad, "text": bad, "place": bad}], url="javascript:alert(1)", order_url="javascript:alert(1)",
        mail_url="javascript:alert(1)", charges={"amount": 1, "currency": bad, "paid": False, "url": "javascript:alert(1)"},
    )).open("<img")
    expect(box.locator("li")).to_contain_text("<img")
    expect(card.page.locator("img")).to_have_count(0)
    expect(card.page.locator("a")).to_have_count(0)
    assert card.page.title() == ""


# --- One parcel ---


@pytest.mark.parametrize(("known", "name", "lines"), [
    # The name given by the user first, then what was bought.
    ({"title": "Cadeau", "contents": "Une lampe"}, "Cadeau", ["Une lampe", "Boutique, UPS"]),
    ({"title": "Boutique", "contents": "Une lampe"}, "Une lampe", ["Boutique, UPS"]),
    # Nothing else tells two parcels of a shop apart.
    ({"title": "Boutique"}, "Boutique", ["UPS, 1Z999AA10123456784"]),
    ({"title": "Boutique", "stage": "ordered", "subject": "Merci pour ta commande"}, "Boutique", ["Merci pour ta commande"]),
    ({"delivery_carrier_name": "Colissimo"}, "Une lampe", ["Boutique, UPS, Colissimo"]),
])
def test_names(card, known, name, lines) -> None:
    card.show(parcel(**known))
    expect(card.page.locator(".name")).to_have_text(name)
    expect(card.page.locator(".under > .sub")).to_have_text(lines)


@pytest.mark.parametrize(("known", "day"), [
    ({"expected": "2026-12-30"}, "Prévu aujourd'hui"),
    ({"expected": "2026-12-31"}, "Prévu demain"),
    ({"expected": "2027-01-04"}, "Prévu lun. 4 janv."),
    ({"expected_from": "2026-12-30T14:00:00+01:00", "expected_until": "2026-12-30T16:00:00+01:00"}, "Prévu aujourd'hui, 14:00 - 16:00"),
    ({"expected_from": "2026-12-30T14:00:00+01:00"}, "Prévu aujourd'hui, 14:00"),
    ({"expected": "2026-12-31", "expected_from": "2026-12-31T00:00:00"}, "Prévu demain"),
    ({"expected_from": "2026-12-31", "expected_until": "2027-01-04"}, "Prévu demain - lun. 4 janv."),
    ({"expected_from": "2026-12-31", "expected_until": "2026-12-31"}, "Prévu demain"),
    ({"stage": "ready_for_pickup", "pickup_until": "2027-01-04", "expected": "2026-12-30"}, "Dernier jour lun. 4 janv."),
])
def test_days(card, known, day) -> None:
    card.show(parcel(**known))
    expect(card.page.locator(".day")).to_have_text(day)


@pytest.mark.parametrize("status", ["In transit", "At the depot. " * 20])
def test_the_day_stays_on_the_right(card, status) -> None:
    card.show(parcel(status=status, expected="2026-12-31T10:30:00", expected_from="2026-12-31T10:30:00", expected_until="2026-12-31T14:30:00"))
    line, day = card.page.locator(".news").bounding_box(), card.page.locator(".news .day").bounding_box()
    assert day["x"] + day["width"] == pytest.approx(line["x"] + line["width"], abs=1)
    assert (day["y"] > line["y"] + 10) == (len(status) > 20)  # below when the news are long


@pytest.mark.parametrize("expected", [None, "soon"])
def test_no_day(card, expected) -> None:
    card.show(parcel(expected=expected))
    expect(card.page.locator(".day")).to_have_count(0)


@pytest.mark.parametrize(("known", "text"), [
    ({"stage": "out_for_delivery", "stops": 0}, "Prochain arrêt du livreur"),
    ({"stage": "out_for_delivery", "stops": 1}, "1 arrêt avant la livraison"),
    ({"stage": "out_for_delivery", "stops": 7}, "7 arrêts avant la livraison"),
    ({"action": "duties", "returning": True}, "Taxes ou frais à payer pour recevoir le colis. Retour à l'expéditeur en cours"),
    ({"status": "Trié à Lyon"}, "Trié à Lyon"),
    ({"error": "not_found"}, "Pas encore connu du transporteur"),
    ({"error": "not_found", "status": "Trié à Lyon"}, "Trié à Lyon"),
    ({"error": "browser_needed"}, "Ce transporteur demande l'application Parcel Browser, qui n'est pas installée"),
    ({"needs": "carrier", "error": "invalid_number"}, "Numéro refusé par ce transporteur. Quel transporteur ?"),
    ({"stage": "ready_for_pickup", "pickup_point": "Tabac de la gare"}, "Tabac de la gare"),
])
def test_news(card, known, text) -> None:
    card.show(parcel(**known))
    expect(card.page.locator(".row").get_by_text(text, exact=True)).to_be_visible()


def test_almost_nothing_is_known(card) -> None:
    """An older version of the integration, or a parcel of which only the number is known."""
    card.show({"id": "p1", "number": "X1", "stage": "ready_for_pickup", "needs": "new_need"})
    expect(card.page.locator(".name")).to_have_text("X1")
    expect(card.page.locator(".ask input")).to_have_attribute("placeholder", "new_need")
    card.show({"id": "p1", "title": "Une lampe", "stage": "in_transit", "events": [{"text": "Parti"}]})
    box = card.open("Une lampe")
    expect(box.locator("li")).to_have_text("Parti")
    card.button("Modifier").click()
    for label in ("Nom", "Transporteur", "Numéro de suivi"):
        expect(box.locator("form").get_by_label(label)).to_have_value("")


def test_the_same_list_again(card) -> None:
    """Home Assistant gives everything at each change of any entity: the card then stays as it is."""
    card.show(parcel())
    card.page.evaluate("document.querySelector('#it').shadowRoot.querySelector('.parcel').dataset.same = 'yes'")
    card.show(parcel())
    expect(card.page.locator(".parcel")).to_have_attribute("data-same", "yes")


def test_progress_and_problem(card) -> None:
    card.show(parcel(stage="customs"), parcel("b", stage="failed_attempt"), parcel("c", stage="new_stage"))
    assert card.page.locator(".bar").evaluate_all("bars => bars.map(b => b.querySelectorAll('.on').length)") == [2, 3]  # none for a parcel that has not started
    expect(card.page.locator(".parcel.bad")).to_have_count(1)
    expect(card.page.locator(".stage").last).to_have_text("new_stage")


def test_collected(card) -> None:
    card.show(delivered=[parcel(stage="delivered", collected=True, delivered="2026-12-30T09:00:00+01:00")])
    expect(card.page.locator(".stage")).to_have_text("Retiré")
    expect(card.page.locator(".news")).to_contain_text("aujourd'hui")
    card.show(delivered=[parcel(stage="delivered", delivered="2026-12-29T09:00:00+01:00")])
    expect(card.page.locator(".news")).to_contain_text("hier")


def test_details(card) -> None:
    box = card.show(parcel(
        stage="ready_for_pickup", order="A-1", subject="Ton colis est parti", note="Casier 4", signature=True,
        delivery_carrier_name="Colissimo", delivery_number="6A123", url="https://ups.example/1", order_url="https://shop.example/1",
        mail_url="https://outlook.example/1", charges={"amount": 12.5, "currency": "EUR", "paid": False, "url": "https://pay.example/1"},
        pickup_hours=[{"day": "2026-12-30", "hours": ["09:00-12:00", "14:00-18:00"]}, {"day": "2026-12-31", "hours": []}],
        events=[{"time": "2026-12-29T16:07:00+01:00", "text": "Arrivé", "place": "Lyon"}, {"time": "2026-12-28", "text": "Parti", "place": ""}],
    )).open("Une lampe")
    expect(box.locator("dt")).to_have_text(
        ["Numéro de suivi", "Livré par", "Taxes et frais", "Horaires", "Précision", "", "Commande", "Mail"])
    facts = [text.replace("\u202f", " ").replace("\xa0", " ") for text in box.locator("dd").all_text_contents()]
    assert facts == [
        "1Z999AA10123456784", "Colissimo, 6A123", "12,50 €, à payer", "aujourd'hui : 09:00-12:00, 14:00-18:00\ndemain : fermé",
        "Casier 4", "Signature demandée à la livraison", "A-1", "Ton colis est parti",
    ]
    expect(box.locator("li")).to_have_text(["Arrivémar. 29 déc., 16:07, Lyon", "Partilun. 28 déc."])
    links = box.locator("a").evaluate_all("all => all.map(a => [a.textContent, a.href, a.target, a.rel])")
    assert links == [[text, url, "_blank", "noopener noreferrer"] for text, url in (
        ("Payer les taxes", "https://pay.example/1"), ("Suivre sur le site", "https://ups.example/1"),
        ("Ouvrir le mail", "https://outlook.example/1"), ("Voir la commande", "https://shop.example/1"),
    )]


def test_what_changes_the_list_is_apart(card) -> None:
    box = card.show(parcel(url="https://ups.example/1")).open("Une lampe")
    expect(box.locator(".actions")).to_have_text(["Suivre sur le site", "ModifierMarquer livréEnlever de la liste"])
    card.show(parcel(status="Trié à Lyon"))
    expect(card.page.locator(".actions")).to_have_count(1)  # no empty line without any link


def test_unfold_and_fold(card) -> None:
    box = card.show(parcel()).open("Une lampe")
    row = box.locator(".row")
    expect(box.locator(".more")).to_be_visible()
    expect(box.locator(".more")).to_contain_text("Pas encore de détail du transporteur")
    expect(row).to_have_attribute("aria-expanded", "true")
    card.show(parcel(status="Trié à Lyon"))
    expect(card.page.locator(".more")).to_be_visible()  # a new list does not fold it
    row.click()
    expect(card.page.locator(".more")).to_be_hidden()
    expect(row).to_have_attribute("aria-expanded", "false")


def test_photo(card) -> None:
    card.page.evaluate("pixel => { photo = Uint8Array.from(atob(pixel), (c) => c.charCodeAt(0)) }", PIXEL)
    known = parcel("a b", stage="delivered", photo=True)
    card.show(delivered=[known])
    assert card.calls == []  # only asked for when it is wanted
    box = card.open("Une lampe")
    expect(box.locator("img")).to_be_visible()
    card.show(delivered=[{**known, "status": "Remis"}])
    expect(card.page.locator("img")).to_be_visible()
    assert card.calls == [["/api/parcel_butler/photo/a%20b"]]


def test_no_photo_in_the_end(card) -> None:
    box = card.show(delivered=[parcel(stage="delivered", photo=True)]).open("Une lampe")
    card.page.wait_for_function("calls.length === 1")
    expect(box.locator("img")).to_be_hidden()


# --- What is asked of Home Assistant ---


def test_add(card) -> None:
    card.show()
    card.button("Ajouter un colis").click()
    number = card.page.get_by_label("Numéro ou lien de suivi")
    expect(number).to_be_focused()
    number.fill("1Z999AA10123456784")
    card.page.get_by_label("Nom (facultatif)").fill("Une lampe")
    card.button("Ajouter").click()
    expect(number).to_be_hidden()
    assert card.calls == [["parcel_butler.add_parcel", {"number": "1Z999AA10123456784", "name": "Une lampe"}]]
    card.button("Ajouter un colis").click()
    expect(number).to_have_value("")


@pytest.mark.parametrize(("error", "shown"), [
    ({"message": "Bad", "translation_key": "unknown_carrier", "translation_domain": "parcel_butler",
      "translation_placeholders": {"name": "X"}}, "Transporteur inconnu : X"),
    ({"message": "Bad", "translation_key": "other", "translation_domain": "parcel_butler"}, "Bad"),
    ({"message": "Connection lost"}, "Connection lost"),
    ("Lost", "Lost"),
])
def test_refused(card, error, shown) -> None:
    card.show()
    card.page.evaluate("error => { refuse = error }", error)
    card.button("Ajouter un colis").click()
    card.page.get_by_label("Numéro ou lien de suivi").fill("X")
    card.button("Ajouter").click()
    expect(card.page.get_by_role("alert")).to_have_text(shown)
    # What was typed is still there, to be corrected.
    expect(card.page.get_by_label("Numéro ou lien de suivi")).to_have_value("X")
    card.page.evaluate("refuse = null")
    card.button("Ajouter").click()
    expect(card.page.get_by_role("alert")).to_have_count(0)


def test_refresh(card) -> None:
    card.show()
    card.button("Actualiser").click()
    expect(card.button("Actualiser")).to_be_enabled()
    assert card.calls == [["parcel_butler.refresh", {}]]


def test_mark_delivered(card) -> None:
    card.show(parcel()).open("Une lampe")
    card.button("Marquer livré").click()
    assert card.calls == []  # it cannot be undone
    card.button("Confirmer ?").click()
    assert card.calls == [["parcel_butler.mark_delivered", {"parcel": "p1"}]]


def test_remove_is_confirmed(card) -> None:
    card.show(parcel()).open("Une lampe")
    card.button("Enlever de la liste").click()
    expect(card.button("Confirmer ?")).to_be_visible()
    card.page.clock.run_for(4100)
    card.button("Enlever de la liste").click()  # too late: asked again
    assert card.calls == []
    card.button("Confirmer ?").click()
    assert card.calls == [["parcel_butler.remove_parcel", {"parcel": "p1"}]]


@pytest.mark.parametrize(("needs", "field", "label", "typed"), [
    ("number", "number", "Numéro ou lien de suivi", "X1"), ("postcode", "postcode", "Code postal", "75001"),
    ("phoneDigits", "phone_digits", "Derniers chiffres", "1234"), ("houseNumber", "house_number", "Numéro de rue", "4"),
    ("trackingUrl", "tracking_url", "https://…", "https://ups.example/1"),
])
def test_what_is_missing(card, needs, field, label, typed) -> None:
    card.show(parcel(needs=needs))
    card.page.locator(".ask").get_by_label(label).fill(typed)
    card.button("Valider").click()
    assert card.calls == [["parcel_butler.update_parcel", {"parcel": "p1", field: typed}]]


def test_which_carrier(card) -> None:
    card.show(parcel(needs="carrier", choices=[{"id": "ups", "name": "UPS"}, {"id": "gls", "name": "GLS"}]))
    card.button("GLS").click()
    expect(card.button("GLS")).to_be_enabled()
    expect(card.page.locator("datalist option")).to_have_count(2)
    card.page.get_by_label("Nom du transporteur").fill("la poste")
    card.button("Valider").click()
    assert card.calls == [["parcel_butler/carriers"]] + [
        ["parcel_butler.update_parcel", {"parcel": "p1", "carrier": carrier}] for carrier in ("gls", "la-poste")
    ]


def test_carriers_while_the_engine_starts(card) -> None:
    """Asked again until it knows them. Meanwhile, what is typed is sent as it is."""
    card.page.evaluate("carriers = []")
    card.show(parcel(needs="carrier"))
    card.page.wait_for_function("calls.length === 1")
    card.page.get_by_label("Nom du transporteur").fill("La Poste")
    card.button("Valider").click()
    assert card.calls[-1] == ["parcel_butler.update_parcel", {"parcel": "p1", "carrier": "La Poste"}]
    card.page.evaluate("carriers = null")  # an answer that cannot be read is no better
    card.show(parcel(needs="carrier", status="1"))
    card.page.wait_for_function("calls.length === 3")
    card.page.evaluate("carriers = [{id: 'ups', name: 'UPS'}]")
    card.show(parcel(needs="carrier", status="2"))
    expect(card.page.locator("datalist option")).to_have_count(1)


@pytest.mark.parametrize(("charges", "text"), [
    ({"amount": 3, "currency": "EUR", "paid": True}, "3,00 €, payé"), ({"amount": 3, "currency": "EUR"}, "3,00 €"),
    ({"amount": 3, "currency": "points", "paid": False}, "3 points, à payer"),
])
def test_charges(card, charges, text) -> None:
    box = card.show(parcel(number="", charges=charges)).open("Une lampe")
    assert box.locator("dd").inner_text().replace("\xa0", " ") == text
    expect(box.get_by_role("link")).to_have_count(0)


def test_edit(card) -> None:
    card.show(parcel(name="Lampe"), parcel("b", title="Un livre")).open("Une lampe")
    card.button("Modifier").click()
    form = card.page.locator("form.edit")
    expect(form.get_by_label("Nom")).to_be_focused()
    expect(form.get_by_label("Transporteur")).to_have_value("UPS")
    form.get_by_label("Nom").fill("Cadeau")
    form.get_by_label("Transporteur").fill("La Poste")
    form.get_by_label("Numéro de suivi").fill("6A123")
    card.page.wait_for_function("calls.length === 1")
    form.get_by_role("button", name="Valider").click()
    expect(form).to_have_count(0)
    assert card.calls[-1] == ["parcel_butler.update_parcel", {
        "parcel": "p1", "name": "Cadeau", "carrier": "la-poste", "number": "6A123"}]


def test_edit_nothing_or_give_up(card) -> None:
    card.show(parcel(name="Lampe"), parcel("b", title="Un livre")).open("Une lampe")
    form = card.page.locator("form.edit")
    card.button("Modifier").click()
    form.get_by_label("Transporteur").fill("")  # left empty, it stays as it is
    form.get_by_role("button", name="Valider").click()
    expect(form).to_have_count(0)
    card.button("Modifier").click()
    form.get_by_label("Nom").fill("Autre")
    form.get_by_role("button", name="Annuler").click()
    expect(form).to_have_count(0)
    assert [call for call in card.calls if "update" in call[0]] == []
    # One at a time.
    card.button("Modifier").click()
    card.open("Un livre")
    card.button("Modifier").last.click()
    expect(form).to_have_count(1)
    expect(form.get_by_label("Nom")).to_have_attribute("placeholder", "Un livre")
    card.button("Modifier").last.click()  # pressed again, it closes
    expect(form).to_have_count(0)


@pytest.mark.parametrize(("known", "shown"), [
    ({"title": "Boutique", "contents": "Une lampe"}, "Une lampe"), ({"title": "Cadeau", "name": "Cadeau"}, "Boutique"),
    ({"title": "Cadeau", "name": "Cadeau", "shop": ""}, "1Z999AA10123456784"),
])
def test_the_name_without_the_one_given(card, known, shown) -> None:
    card.show(parcel(**known)).open(known.get("name") or shown)
    card.button("Modifier").click()
    expect(card.page.get_by_label("Nom", exact=True)).to_have_attribute("placeholder", shown)


def test_an_error_shows_beside_what_was_pressed(card) -> None:
    card.show(parcel(), parcel("b", title="Un livre", needs="postcode")).open("Une lampe")
    card.page.evaluate("refuse = {message: 'Refusé'}")
    card.button("Marquer livré").click()
    card.button("Confirmer ?").click()
    expect(card.page.locator(".manage").get_by_role("alert")).to_have_text("Refusé")
    card.page.get_by_label("Code postal").fill("75001")
    card.button("Valider").click()
    expect(card.page.locator(".ask form").get_by_role("alert")).to_have_text("Refusé")
    card.button("Actualiser").click()
    expect(card.page.locator(".body > [role=alert]")).to_have_text("Refusé")
    expect(card.page.get_by_role("alert")).to_have_count(1)


def test_what_is_typed_is_never_wiped(card) -> None:
    card.show(parcel(needs="postcode"))
    field = card.page.get_by_label("Code postal")
    field.fill("750")
    card.show(parcel(needs="postcode"), parcel("b", title="Un livre"))
    expect(field).to_have_value("750")
    expect(card.page.locator(".parcel")).to_have_count(1)
    field.blur()
    card.page.clock.run_for(400)
    expect(card.page.locator(".parcel")).to_have_count(2)


# --- The link to the mail, on each device ---

GMAIL = "https://mail.google.com/mail/?authuser=me@example.org#all/thread-f:255"
APPLE = "message:%3C1@test%3E"
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) Mobile"
ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel) Chrome/140 Mobile"
TABLET = "Mozilla/5.0 (Linux; Android 16; Tab) Chrome/140"
ON_PHONE = "https://mail.google.com/mail/mu/mp/?authuser=me@example.org#cv/{}/ff"


@pytest.mark.parametrize(("agent", "url", "trashed", "link"), [
    (WINDOWS, GMAIL, False, GMAIL), (IPHONE, GMAIL, False, ON_PHONE.format("Inbox")),
    (ANDROID, GMAIL, True, ON_PHONE.format("Trash")), (TABLET, GMAIL, False, None),
    (ANDROID, "https://mail.google.com/mail/#search/x", False, None),
    (MAC, APPLE, False, APPLE), (IPHONE, APPLE, False, APPLE), (WINDOWS, APPLE, False, None), (WINDOWS, "http://x.example/", False, None),
])
def test_link_to_the_mail(new_page, agent, url, trashed, link) -> None:
    card = Card(new_page(user_agent=agent))
    box = card.show(parcel(mail_url=url, mail_trashed=trashed)).open("Une lampe")
    if link:
        expect(box.get_by_role("link", name="Ouvrir le mail")).to_have_attribute("href", link)
    else:
        expect(box.get_by_role("link")).to_have_count(0)


def test_links_are_asked_when_something_changes(card) -> None:
    """They are in no state. A mail may also have moved without any change: they are asked again for an open parcel."""
    page = card.page
    asked = lambda: page.evaluate("linksAsked")  # noqa: E731
    lamp = parcel(url="https://shop.example/1")
    card.show(lamp)
    assert asked() == 1
    card.show(lamp)
    assert asked() == 1
    page.evaluate("links.p1.url = 'https://shop.example/2'")
    box = card.open("Une lampe")
    expect(box.locator("a")).to_have_attribute("href", "https://shop.example/2")
    assert asked() == 2
    card.open("Une lampe")
    expect(box.locator(".more")).to_be_hidden()
    assert asked() == 2


def test_links_that_do_not_come(card) -> None:
    """The parcels show without them, and they are asked again a little later."""
    page = card.page
    page.evaluate("linksFail = true")
    lamp = parcel(url="https://shop.example/1")
    box = card.show(lamp).open("Une lampe")
    expect(box.locator("a")).to_have_count(0)
    page.evaluate("linksFail = false")
    page.clock.run_for(31000)
    card.show(lamp)
    expect(box.locator("a")).to_have_count(1)


def test_nothing_is_done_when_another_entity_changes(card) -> None:
    """Home Assistant tells the card about every change in the house."""
    card.show(parcel())
    done = card.page.evaluate("""() => {
        const it = document.querySelector("#it"), before = it._hass;
        let done = 0;
        const update = it._update;
        it._update = function () { done++; update.call(this); };
        it.hass = {...before, states: {...before.states, "light.kitchen": {state: "on", attributes: {}}}};
        const other = done;
        const mine = {...before.states["sensor.in_progress"]};
        it.hass = {...before, states: {...before.states, "sensor.in_progress": mine}};
        return [other, done];
    }""")
    assert done == [0, 1]


def test_links_come_without_waiting_for_a_change(card) -> None:
    page = card.page
    page.evaluate("linksFail = true")
    box = card.show(parcel(url="https://shop.example/1")).open("Une lampe")
    page.evaluate("linksFail = false")
    page.clock.run_for(31000)
    expect(box.locator("a")).to_have_count(1)


# --- The page in the sidebar ---


def test_panel(card) -> None:
    card.page.evaluate("""() => {
        const panel = document.createElement("parcel-butler-panel");
        addEventListener("hass-toggle-menu", () => calls.push(["menu"]));
        panel.id = "it";
        document.body.append(panel);
    }""")
    card.give({"in_progress": [parcel()]})
    expect(card.page.locator("main .name")).to_have_text("Une lampe")
    menu = card.page.get_by_title("ui.sidebar.sidebar_toggle")
    expect(menu).to_be_hidden()
    card.page.evaluate("document.querySelector('#it').narrow = true")
    menu.click()
    assert card.calls == [["menu"]]


@pytest.mark.parametrize("width", [320, 1280])
def test_nothing_overflows(new_page, width) -> None:
    card = Card(new_page(viewport={"width": width, "height": 800}))
    card.show(parcel(title="Un" + "e" * 80, needs="carrier", action="tax_id", choices=[{"id": str(i), "name": "Transporteur"} for i in range(8)]))
    card.open("Une").get_by_role("button", name="Modifier").click()
    assert card.page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [150, 250, 320, 374, 500, 900])
def test_the_card_fits_the_room_it_has(card, width) -> None:
    """Half a column of a dashboard, a phone, a whole page: whatever the size of the screen."""
    card.page.add_style_tag(content=f"#it {{ display: block; width: {width}px; }} ha-card {{ display: block; }}")
    card.show(
        parcel(title="Boutique du Potager", stage="out_for_delivery", expected_from="2026-12-30T14:00:00+01:00", expected_until="2026-12-30T16:00:00+01:00"),
        parcel("p2", title="Une veste", stage="ready_for_pickup", pickup_point="Tabac de la Gare, 69300 Caluire-et-Cuire", pickup_until="2027-01-04"),
        problems=[parcel("p3", title="Atelier", stage="pending", needs="carrier", choices=[{"id": "ups", "name": "Mondial Relay"}])],
    )
    box = card.open("Potager")
    outside = card.page.evaluate("""() => {
        const root = document.querySelector("#it").shadowRoot;
        return [...root.querySelectorAll(".parcel")].flatMap((parcel) => {
            const right = parcel.getBoundingClientRect().right;
            return [...parcel.querySelectorAll("*")].filter((e) => e.getBoundingClientRect().right > right + 1).map((e) => e.className || e.tagName);
        });
    }""")
    assert outside == []
    assert box.locator(".name").bounding_box()["width"] >= 50, "The name must stay readable"
    # Side by side only with enough room for two.
    first, second = (card.page.locator(".parcel", has_text=name).bounding_box() for name in ("Potager", "Une veste"))
    assert (first["x"] != second["x"]) == (width >= 860)


def test_the_menu_stays_at_hand(card) -> None:
    card.page.evaluate("""() => {
        const panel = document.createElement("parcel-butler-panel");
        panel.id = "it";
        panel.narrow = true;
        document.body.style.margin = 0;
        document.body.append(panel);
    }""")
    card.give({"in_progress": [parcel(f"p{i}", title=f"Colis {i}") for i in range(30)]})
    card.page.evaluate("scrollTo(0, 900)")
    assert card.page.evaluate("scrollY") > 0
    assert card.page.locator("header").bounding_box()["y"] == 0
    expect(card.page.get_by_title("ui.sidebar.sidebar_toggle")).to_be_in_viewport()


def test_the_apps_that_are_missing(card) -> None:
    """Above the list, with the way to install them for an administrator."""
    page = card.page
    card.show(parcel())
    assert not page.get_by_role("alert").filter(visible=True).count()
    page.evaluate("missing = [{app: 'engine', url: 'https://my.test/engine'}, {app: 'browser', url: 'https://my.test/browser'}]")
    card.show(parcel())
    engine, browser = page.locator(".missing").all()
    assert "Parcel Engine n'est pas installée" in engine.inner_text() and "Parcel Browser" in browser.inner_text()
    links = page.get_by_role("link", name="Installer", exact=True)
    assert [link.get_attribute("href") for link in links.all()] == ["https://my.test/engine", "https://my.test/browser"]
    page.evaluate("user = {is_admin: false}")
    card.show(parcel())
    assert page.locator(".missing").count() == 2 and not links.count()
    page.evaluate("missing = []")
    card.show(parcel())
    assert not page.locator(".missing").count()


def test_mails_being_read_again(card) -> None:
    """It takes minutes: without a word, the button seems to do nothing. It also shows while something is typed."""
    page = card.page
    card.show(parcel(needs="number"))
    told = page.locator(".reading")
    expect(told).to_be_hidden()
    page.locator("input").last.fill("6A")
    page.evaluate("rereading = true")
    card.show(parcel(needs="number"))
    expect(told).to_have_text("Relecture des mails en cours. Elle peut prendre quelques minutes.")
    expect(page.locator("input").last).to_have_value("6A")
    page.evaluate("rereading = false")
    card.show(parcel(needs="number"))
    expect(told).to_be_hidden()
