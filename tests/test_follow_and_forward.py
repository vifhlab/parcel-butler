"""Mails that only say how to follow a parcel, and mails that someone passed on."""

from datetime import UTC, date, datetime

import pytest

from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.parse import LABEL, open_mail, read_mail

from .conftest import MAILBOX
from .samples import raw

SHOP, NUMBER, ORDER = "Boutique <hello@boutique.example>", "6A12345678901", "2712345678"
WHEN = datetime(2026, 12, 30, 20, 0, tzinfo=UTC)
LINK = f'<p><a href="https://click.boutique.example/x">{NUMBER}</a></p>'
SUBJECT = f"Commande n° {ORDER} – suivi de l’envoi"
FOLLOW = f"<p>Commande {ORDER}</p><h1>Suivi de votre envoi</h1><p>Vous pouvez suivre l’acheminement de votre envoi via le lien suivant:</p>{LINK}"


def read(subject, html="", text="", sender=SHOP, country="FR"):
    return read_mail(open_mail(raw(sender, subject, text, html, when=WHEN)), country)


def numbers(reading):
    return [(c.kind, c.text) for c in reading.candidates]


@pytest.mark.parametrize(("subject", "says"), [
    (f"Commande {ORDER}", "Suivre votre colis :"),
    (f"Order {ORDER}", "You can track your shipment here:"),
    (f"Bestellung {ORDER}", "Hier können Sie Ihre Sendung verfolgen:"),
    (f"Bestellung {ORDER}", "Zur Sendungsverfolgung:"),
    (f"Pedido {ORDER}", "Aquí puedes seguir tu envío:"),
    (f"Ordine {ORDER}", "Segui la tua spedizione:"),
    (f"Bestelling {ORDER}", "Volg je pakket:"),
    (f"Encomenda {ORDER}", "Acompanhe a sua encomenda aqui:"),
    (f"Zamówienie {ORDER}", "Śledź swoją przesyłkę:"),
    (f"Order {ORDER}", "Spåra din försändelse:"),
    ("Din pakke", "Følg din pakke:"),
])
def test_a_number_to_click_on_to_follow_the_parcel(subject, says) -> None:
    reading = read(subject, f"<h1>Boutique</h1><p>1, rue Exemple, 75000 Paris</p><p>{says}</p>{LINK}")
    assert (reading.stage, reading.shop, reading.track_url) == ("shipped", "Boutique", "https://click.boutique.example/x")
    assert (LABEL, NUMBER) in numbers(reading)


def test_the_mail_that_confirms_the_sending() -> None:
    """The subject has no other word of a parcel, and the apostrophe can be missing in the text."""
    said = f"<h2>Votre commande est en route!</h2><p>Nous avons remis votre commande {ORDER}.</p><p>Numero d envoi: {NUMBER}</p>"
    for sender in (SHOP, "info@alternate.fr"):
        reading = read("Boutique – Confirmation d’envoi", said, sender=sender)
        assert (reading.stage, reading.order) == ("shipped", ORDER)
        assert (LABEL, NUMBER) in numbers(reading)
    assert read("Confirmation d'envoi", "<p>Bonjour</p>", sender="info@alternate.fr").stage == "shipped"


@pytest.mark.parametrize("subject", [
    "Votre colis Boutique va être remis à Chronopost", "Your order will soon be handed over to UPS", "Ihre Bestellung wird in Kürze an DHL übergeben",
])
def test_a_parcel_that_the_carrier_does_not_have_yet(subject) -> None:
    """With an order and a number, it is an order that has not left. The number comes with the next mail."""
    said = f"Votre commande a été préparée avec soin.\nNº de colis : {NUMBER}\nNº de commande : {ORDER}"
    reading = read(subject, text=said)
    assert (reading.stage, reading.order, reading.candidates) == ("ordered", ORDER, [])
    assert read(subject, text="Votre commande est prête.") is None
    assert read(subject, text=said + "\nImprimez votre étiquette") is None


def test_a_delivery_put_off_by_two_days() -> None:
    said = f"Numéro de commande {ORDER}\nElle ne pourra pas être livrée demain comme prévu : la livraison est reprogrammée sous 48h."
    reading = read("Votre commande prend un peu plus de temps", text=said, sender="noreply@service.decathlon.com")
    assert (reading.stage, reading.order, reading.expected) == (None, ORDER, date(2027, 1, 1))


def test_a_message_that_was_sent_is_not_a_parcel() -> None:
    for subject in ("Confirmation d'envoi", "Confirmation d'envoi de votre message"):
        assert read(subject, "<p>Votre message a bien été envoyé. Une réponse suivra sous 48 heures.</p>") is None


def test_the_same_without_html_or_with_words_before_the_number() -> None:
    assert read(SUBJECT, text=f"Suivre votre envoi :\n{NUMBER} <https://click.boutique.example/x>").stage == "shipped"
    assert numbers(read("Suivi de votre colis", text=f"Bonjour, voici votre numéro de suivi : {NUMBER}. À bientôt")) == [(LABEL, NUMBER)]


@pytest.mark.parametrize(("subject", "html"), [
    # Nothing to follow yet, or nothing that tells the number.
    (SUBJECT, "<p>Vous pouvez suivre votre envoi dans votre espace client.</p>"),
    (f"Commande {ORDER}", f"<p>Dès que votre commande part, vous pourrez suivre votre colis ici :</p>{LINK}"),
    # The number is the one of the order, of an article, or a phone.
    (SUBJECT, f'<p>Suivre votre envoi :</p><a href="https://boutique.example/x">{ORDER}</a>'),
    (f"Commande {ORDER}", '<p>Suivre votre envoi. Article n° <a href="https://boutique.example/x">3412345678901</a></p>'),
    (f"Commande {ORDER}", '<p>Suivre votre envoi :</p><a href="https://boutique.example/x">0612345678</a>'),
    # Not said to be for the parcel.
    (f"Commande {ORDER}", f"<p>Voici une information :</p>{LINK}"),
    (f"Commande {ORDER}", f"<p>Suivre votre envoi</p><p>{'Texte sans rapport. ' * 15}</p>{LINK}"),
    # A parcel that the reader sends.
    (f"Commande {ORDER}", f"<p>Imprimez votre étiquette. Suivre votre envoi :</p>{LINK}"),
])
def test_in_doubt_nothing(subject, html) -> None:
    assert read(subject, html) is None


def copied(who, subject, to, sent, author="Ma Boutique &lt;hello@boutique.example&gt;", title=SUBJECT):
    return f"<p>Pour toi</p><p>----------</p>{who} {author}<br>{sent}<br>{subject} {title}<br>{to} Jane Roe &lt;jane@example.org&gt;<br><br>"


@pytest.mark.parametrize(("prefix", "head"), [
    ("Fwd: ", copied("De :", "Subject:", "To:", "Date: lun. 28 déc. 2026 à 10:02")),
    ("TR: ", copied("<b>De :</b>", "<b>Objet :</b>", "<b>À :</b>", "<b>Envoyé :</b> lundi 28 décembre 2026 10:02")),
    ("WG: ", copied("Von:", "Betreff:", "An:", "Gesendet: Montag, 28. Dezember 2026 10:02")),
    ("RV: ", copied("De:", "Asunto:", "Para:", "Enviado el: lunes, 28 de diciembre de 2026 10:02")),
    ("I: ", copied("Da:", "Oggetto:", "A:", "Inviato: lunedì 28 dicembre 2026 10:02")),
    ("Doorst: ", copied("Van:", "Onderwerp:", "Aan:", "Verzonden: maandag 28 december 2026 10:02")),
    ("FW: ", copied("From:", "Subject:", "To:", "Sent: Monday, December 28, 2026 10:02 AM")),
    ("Fwd: ", copied("From:", "Subject:", "To:", "Date: 2026-12-28 10:02")),
])
def test_a_mail_passed_on_is_the_one_of_its_shop(prefix, head) -> None:
    mail = open_mail(raw("Jane Roe <jane@example.org>", prefix + SUBJECT, "", head + FOLLOW, when=WHEN, ident="<outer@test>"))
    assert (mail.sender, mail.display, mail.message_id) == ("hello@boutique.example", "Ma Boutique", "<outer@test>")
    assert (mail.when.date(), mail.dated) == (date(2026, 12, 28), True)
    assert "Jane" not in mail.text and "Pour toi" not in mail.text
    reading = read_mail(mail, "FR")
    assert (reading.stage, reading.shop, reading.order) == ("shipped", "Ma Boutique", ORDER)
    assert numbers(reading) == [(LABEL, NUMBER)]


def test_passed_on_twice_in_plain_text() -> None:
    text = (
        "---------- Forwarded message ---------\nFrom: Jane Roe <jane@example.org>\nDate: Tue, Dec 29, 2026 at 9:00 AM\nSubject: Fwd: Your parcel\n"
        "To: John\n\n> From: Amazon.fr <shipment-tracking@amazon.fr>\n> Date: Mon, Dec 28, 2026 at 9:00 AM\n> Subject: Your parcel\n> To: Jane\n>\n"
        "> Your parcel has been shipped. It arrives tomorrow.\n> Order 171-1234567-1234567"
    )
    reading = read("Fwd: Fwd: Your parcel", text=text, sender="John Doe <john@example.org>")
    assert (reading.stage, reading.shop, reading.expected) == ("shipped", "Amazon", date(2026, 12, 29))


@pytest.mark.parametrize("sent", ["Date: 28/12/26", "Date: 31 février 2026", "Date: 15 janvier 2027", "Date: 2026-13-45", "Cc: x"])
def test_without_a_sure_day_tomorrow_means_nothing(sent) -> None:
    html = copied("De :", "Objet :", "À :", sent) + f"<p>Votre colis a été expédié. Livraison prévue demain. Commande {ORDER}</p>"
    mail = open_mail(raw("Jane Roe <jane@example.org>", "TR: " + SUBJECT, "", html, when=WHEN))
    assert (mail.when, mail.dated) == (WHEN, False)
    reading = read_mail(mail, "FR")
    assert (reading.stage, reading.shop, reading.expected) == ("shipped", "Ma Boutique", None)


def test_the_name_of_who_passed_it_on_is_never_a_shop() -> None:
    said = f"Votre colis a été expédié. Commande {ORDER}"
    assert read("Fwd: " + SUBJECT, text=said, sender="Jane Roe <jane@example.org>").shop == ""
    # Some programs only copy the name, without the address.
    html = copied("De :", "Objet :", "À :", "Date : 28 décembre 2026", author="Ma Boutique") + said
    assert read("TR : " + SUBJECT, html, sender="Jane Roe <jane@example.org>").shop == "Ma Boutique"
    undated = open_mail(raw("Jane Roe <jane@example.org>", "TR : " + SUBJECT, "", html).replace(b"\nDate: ", b"\nX-Date: "))
    assert (undated.when, undated.dated) == (None, False)


def test_an_answer_that_quotes_a_mail_is_left_as_it_is() -> None:
    mail = open_mail(raw("Jane Roe <jane@example.org>", "Re: " + SUBJECT, "", copied("De :", "Objet :", "À :", "Date : x") + FOLLOW))
    assert mail.sender == "jane@example.org"


async def test_a_mail_passed_on_in_the_list(hass, engine, inbox, new_entry) -> None:
    """Then the same mail straight from the shop: one parcel, not two."""
    head = copied("De :", "Objet :", "À :", "Date : 28 décembre 2026")
    passed = open_mail(raw("Jane Roe <jane@example.org>", "Fwd: " + SUBJECT, "", head + FOLLOW, ident="<1@test>"))
    direct = open_mail(raw(SHOP, SUBJECT, "", FOLLOW, ident="<2@test>"))
    inbox.return_value = {"INBOX": Scan([passed, direct], {"validity": 1, "uid": 2})}
    entry = await new_entry(MAILBOX)
    (parcel,) = hass.config_entries.async_get_entry(entry.entry_id).runtime_data.parcels.values()
    assert (parcel.number, parcel.order, parcel.shop) == (NUMBER, ORDER, "Ma Boutique")
