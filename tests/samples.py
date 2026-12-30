"""Sample mails, written by hand in the style of the shops. They are not real mails."""

from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, UTC

NOW = datetime.now(UTC).replace(microsecond=0)


def raw(sender, subject, text="", html="", when=None, ident=None):
    m = EmailMessage()
    m["From"], m["Subject"], m["To"] = sender, subject, "test@example.org"
    m["Date"] = format_datetime(when or NOW)
    m["Message-ID"] = ident or f"<{abs(hash((sender, subject, text, html)))}@test>"
    m.set_content(text or "HTML version")
    if html:
        m.add_alternative(html, subtype="html")
    return m.as_bytes()


UPS = "1Z999AA10123456784"

# (name, sender, subject, text, html, expected stage, expected number or None if to be completed, expected shop)
GOOD = [
    ("amazon shipped", "Amazon.fr <confirmation-commande@amazon.fr>", "Expédié : « Câble USB-C »",
     "", '<p>Votre colis a été expédié !</p><p>Commande nº 171-1234567-1234567</p><p>Livraison prévue : demain</p>'
     '<a href="https://www.amazon.fr/progress-tracker/package/ref=x?orderId=171-1234567-1234567">Suivre votre colis</a>',
     "shipped", None, "Amazon"),
    ("amazon out", "Amazon.fr <shipment-tracking@amazon.fr>", "En cours de livraison : « Câble USB-C »",
     "Votre colis arrive aujourd'hui. Commande 171-1234567-1234567", "", "out_for_delivery", None, "Amazon"),
    ("amazon delivered", "Amazon.fr <shipment-tracking@amazon.fr>", "Livré : « Câble USB-C »",
     "Votre colis a été livré. Commande 171-1234567-1234567", "", "delivered", None, "Amazon"),
    ("amazon weekday", "Amazon.fr <confirmation-commande@amazon.fr>", 'Expédié : "Bottes pour..."',
     "Votre colis a été expédié.\nArrive le samedi\nN° de commande\n171-1234567-7654321\n"
     "Les coûts sont plus élevés si le produit ne peut pas être retourné normalement par la poste.", "",
     "shipped", None, "Amazon"),
    ("amazon steps", "Amazon.fr <confirmation-commande@amazon.fr>", 'Expédié : "Chaussettes..."',
     "Votre colis a été expédié !\nCommandé\n\nExpédié\n\nEn cours de livraison\n\nLivré\n\nArrive demain\nN° de commande\n171-7654321-1234567", "",
     "shipped", None, "Amazon"),
    ("steps in a row", "Boutique <info@boutique.example>", "Votre commande est en route", "",
     "<table><tr><td>Commandé</td><td>Expédié</td><td>En livraison</td><td>Livré</td></tr></table>"
     f"<p>Numéro de suivi : {UPS}</p>", "shipped", UPS, "Boutique"),
    ("colissimo today", "La Poste-Colissimo <noreply@notif-colissimo-laposte.info>",
     "Précisions sur la livraison de votre colis…", "",
     "<p>N° du colis \ufeff<a href='http://t.notif-colissimo-laposte.info/x'>6A12345678901</a></p>"
     "<p>Votre colis <b>Amazon</b> sera livré ce jour.</p>", None, "6A12345678901", "Amazon"),
    ("colissimo delivered", "La Poste-Colissimo <noreply@notif-colissimo-laposte.info>",
     "Votre colis a bien été livré !", "",
     "<p>N° du colis \ufeff<a href='http://t.notif-colissimo-laposte.info/x'>6A12345678901</a></p>"
     "<p>Votre colis <b>Amazon</b> a été livré dans votre boite aux lettres.</p>", "delivered", "6A12345678901", "Amazon"),
    ("number in groups", "Colis Prive <livraison@notification.colisprive.com>", "Votre colis est en cours de livraison",
     "Votre livreur a pris en charge votre colis AMAZON 500 000 000 001. Il vous sera livré aujourd'hui.", "",
     "out_for_delivery", "500000000001", None),
    ("cdiscount ups", "Cdiscount <infos@service.cdiscount.com>", "Votre commande a été expédiée",
     f"Bonjour, votre commande n° 2512281234ABCDE est en route. Transporteur : UPS. Numéro de suivi : {UPS}", "",
     "shipped", UPS, "Cdiscount"),
    ("fnac link", "Fnac.com <no-reply@fnac.com>", "Ta commande est expédiée", "",
     f'<p>Votre colis a été expédié par UPS.</p><a href="https://www.ups.com/track?tracknum={UPS}">Suivre mon colis</a>',
     "shipped", UPS, "Fnac"),
    ("vinted no number", "Vinted <no-reply@vinted.fr>", "Ton colis est en route !",
     "Le vendeur a envoyé ton article. Tu recevras une notification dès que ton colis sera livré.", "",
     "shipped", None, "Vinted"),
    ("zalando", "Zalando <info@service-mail.zalando.fr>", "Ton colis est en chemin",
     "Ta commande 10105123456789 vient d'être expédiée.", "", "shipped", None, "Zalando"),
    ("ebay en", "eBay <ebay@ebay.com>", "Your order has shipped",
     f"Good news, your package is on its way. Tracking number: {UPS}. Estimated delivery: January 4", "",
     "shipped", UPS, "eBay"),
    ("schema", "Petite Boutique <hello@petite-boutique.fr>", "Votre commande est en route", "",
     '<script type="application/ld+json">{"@type":"ParcelDelivery","trackingNumber":"' + UPS + '"}</script><p>Merci !</p>',
     "shipped", UPS, "Petite Boutique"),
    ("german", "OTTO <service@otto.de>", "Deine Bestellung wurde versandt",
     f"Deine Sendung ist unterwegs. Sendungsnummer: {UPS}", "", "shipped", UPS, "Otto"),
    ("spanish", "El Corte Ingles <info@elcorteingles.es>", "Tu pedido ha sido enviado",
     f"Número de seguimiento: {UPS}", "", "shipped", UPS, None),
    ("italian", "Zalando <info@service-mail.zalando.it>", "Il tuo ordine è stato spedito",
     f"Codice di tracciamento: {UPS}", "", "shipped", UPS, "Zalando"),
    ("chronopost", "Chronopost <chronopost@notification.chronopost.fr>", "Votre colis sera livré aujourd'hui",
     "Votre colis XY123456789FR est en cours de livraison. Expédié par Sephora.", "",
     "out_for_delivery", "XY123456789FR", "Sephora"),
    ("mondial relay", "Mondial Relay <noreply@mondialrelay.fr>", "Votre colis est disponible en Point Relais",
     "Votre colis n° 12345678 est disponible au point relais Tabac du centre.", "", "ready_for_pickup", "12345678", None),
    ("tracking information", "Maker Shop <no-reply@notify.maker.example>", "Tracking Information for Your Maker Order #7001234567",
     "Here is the tracking information for Your Order #7001234567:\nShipping Carrier: YanWen\nTracking Number: UL123456785YP", "",
     "shipped", "UL123456785YP", "Maker Shop"),
    ("shop through its carrier", "Chronopost via La Petite Boutique <notification@carriers.relay.example>",
     "Votre colis est en cours de livraison XG123456789JB",
     "Ref commande : 21412345\nLa livraison est prévue le lundi 21 décembre.", "",
     "out_for_delivery", "XG123456789JB", "La Petite Boutique"),
    ("cainiao", "Cainiao France <france-noreply@eu-service.cainiao.com>", "Colis DOFR9001234567890HD – Livraison réussie",
     "Bonjour, j'ai bien été livré ce jour dans la boîte aux lettres.", "", "delivered", "DOFR9001234567890HD", None),
    ("gls", "GLS France <no_reply@gls-france.com>", "Votre colis est livré",
     "Votre colis zooplus SE a été livré à votre adresse.\nNuméro de colis\n00ABC2D3\nExpéditeur\nzooplus SE\nAdresse de livraison", "",
     "delivered", "00ABC2D3", "zooplus SE"),
    ("colis privé", "Colis Prive <livraison@notification.colisprive.com>", "Nous avons un colis pour vous !",
     "Votre colis AMAZON 520 012 345 678 vient d'être pris en charge par nos équipes.", "", "shipped", "520012345678", "Amazon"),
]

BAD = [
    ("invoice", "Amazon.fr <auto@amazon.fr>", "Votre facture est disponible", "Commande 171-1234567-1234567"),
    ("promo", "Cdiscount <promo@cdiscount.com>", "Livraison offerte ce week-end", "Votre colis est expédié en 24h"),
    ("return", "Zalando <info@zalando.fr>", "Ton retour a été livré", "Nous avons reçu ton colis"),
    ("sale", "Vinted <no-reply@vinted.fr>", "Ton bordereau d'envoi", "Tu as vendu un article"),
    ("order received", "Fnac <no-reply@fnac.com>", "Confirmation de votre commande",
     "Merci ! Vous recevrez un mail dès que votre commande sera expédiée."),
    ("personal", "Paul <paul@example.org>", "Dîner samedi", "On se voit samedi ? Mon numéro 0612345678"),
    ("review", "Darty <x@darty.com>", "Donnez votre avis sur votre livraison", "Votre colis a été livré"),
    ("cancelled", "Temu <x@temu.com>", "Votre commande a été annulée", "Le colis expédié..."),
    ("order with steps", "Amazon.fr <confirmation-commande@amazon.fr>", "Commandé : « Chaussettes... »",
     "Merci pour votre commande.\nCommandé\n\nExpédié\n\nEn cours de livraison\n\nLivré\n\nArrive le mardi\nN° de commande\n171-7654321-1234567"),
    ("update with steps", "Amazon.fr <shipment-tracking@amazon.fr>", "Mise à jour concernant la livraison : « Switch... »",
     "Commandé\n\nExpédié\n\nEn cours de livraison\n\nLivré\n\nArrive le mercredi\nN° de commande\n171-7654321-1234567"),
    ("order received", "Boutique <info@boutique.example>", "Votre commande sur Boutique a été reçue !",
     "Merci ! Votre colis est expédié sous 48 h."),
    ("receipt", "Vinted <no-reply@vinted.fr>", "Ton reçu pour la commande « Un livre »",
     "Ton paiement a été reçu.\nNous t'enverrons un message dès que Paul aura expédié l'article.\n"
     "Cet e-mail t'a été envoyé par Vinted."),
    ("mail that was sent", "Shop <no-reply@shop.example>", "Your order", "This email has been sent to you by Shop."),
    ("mail that was sent, in German", "Shop <no-reply@shop.example>", "Deine Bestellung",
     "Diese E-Mail wurde an test@example.org versendet."),
    ("mail that was sent, in Spanish", "Shop <no-reply@shop.example>", "Tu pedido",
     "Este correo ha sido enviado por Shop."),
    ("mail that was sent, in Italian", "Shop <no-reply@shop.example>", "Il tuo ordine",
     "Questa e-mail è stata spedita da Shop."),
    ("release", "robot <notifications@github.com>", "[someone/parcel-butler] Pre-release 0.1.0",
     "Your parcel is ready for pickup. Commit: a1b2c3d4"),
    ("tracking to come", "Maker Shop <no-reply@maker.example>", "Your order #7001234567 has been received",
     "You will get tracking information for your order by mail."),
]
