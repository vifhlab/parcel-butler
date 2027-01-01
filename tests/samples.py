"""Sample mails, written by hand in the style of the shops. They are not real mails."""

from datetime import UTC, datetime
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from email.utils import format_datetime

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


def photo_mail(sender, subject, photo, text="Your package was delivered.", ident=None, filename=None):
    """A mail that comes with a picture: shown in its text (`ident`), or as a file."""
    m = message_from_bytes(raw(sender, subject, f"{text}\n"), policy=default)
    kind = "png" if photo.startswith(b"\x89PNG") else "jpeg"
    if ident:
        m.make_related()
        m.add_related(photo, "image", kind, cid=ident, disposition="inline")
    else:
        m.add_attachment(photo, "image", kind, filename=filename)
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
    # The marketplaces in other languages, modelled on the wording of real mails with invented numbers.
    ("steps forwarded", "Jane Roe <jane@example.org>", "Fwd: Your order is on its way", "Order number: A100200", "", "shipped", None, ""),
    ("amazon de shipped", "Amazon.de <versandbestaetigung@amazon.de>", "Versendet: „USB-Kabel...“",
     "Dein Paket wurde versendet!\nBestellt\nVersendet\nIn Zustellung\nZugestellt\nZustellung: Donnerstag\nBestellnr.\n171-1234567-1234567", "",
     "shipped", None, "Amazon"),
    ("amazon de out", "Amazon.de <shipment-tracking@amazon.de>", "In Zustellung: „USB-Kabel...“",
     "Dein Paket befindet sich in Zustellung!\nAnkunft heute\nBestellnr.\n171-1234567-1234567", "", "out_for_delivery", None, "Amazon"),
    ("amazon de attempt", "Amazon.de <order-update@amazon.de>", "Versuchte Zustellung: „USB-Kabel...“",
     "Deine Zustellung wurde versucht\nBestellnr.\n171-1234567-1234567", "", "shipped", None, "Amazon"),
    ("amazon es out", "Amazon.es <shipment-tracking@amazon.es>", 'En reparto: "Cable USB..."',
     "Pedido\nEnviado\nEn reparto\nEntregado\nPedido n.º 171-1234567-1234567", "", "out_for_delivery", None, "Amazon"),
    ("amazon nl", "Amazon.nl <verzending@amazon.nl>", 'Onderweg: "USB-kabel..."', "Bestelnummer 171-1234567-1234567", "", "shipped", None, "Amazon"),
    ("amazon pl", "Amazon.pl <order-update@amazon.pl>", "Wysłano: „Kabel USB...”", "171-1234567-1234567", "", "shipped", None, "Amazon"),
    ("amazon uk today", "Amazon.co.uk <shipment-tracking@amazon.co.uk>", "Your Amazon.co.uk order #171-1234567-1234567",
     "Your package with 1 item will be delivered today.", "", "out_for_delivery", None, "Amazon"),
    ("aliexpress customs", "AliExpress <transaction@notice.aliexpress.com>", "Paket LP00123456789012: Exportverzollung gestartet",
     "Ihr Paket durchläuft derzeit die Exportverzollung.", "", "shipped", "LP00123456789012", "AliExpress"),
    ("aliexpress in your country", "AliExpress <transaction@notice.aliexpress.com>", "Package LP00123456789012: in your country/region",
     "Confirmed\nShipped\nIn your country/region\nDelivered", "", "shipped", "LP00123456789012", "AliExpress"),
    ("aliexpress collected", "AliExpress <transaction@notice.aliexpress.com>", "Colis LP00123456789012 : récupéré par le transporteur",
     "Votre colis a été récupéré par le transporteur.", "", "shipped", "LP00123456789012", "AliExpress"),
    ("aliexpress order in transit", "AliExpress <transaction@notice.aliexpress.com>", "Bestellung 8012345678901234: Paket im Transit",
     "Ihre Bestellung ist jetzt auf dem Weg zu Ihnen.\nVersandt\nIm Transit\nZugestellt", "", "shipped", None, "AliExpress"),
    ("aliexpress behind apple", "AliExpress <transaction_at_notice_aliexpress_com_0a1b2c3d4e_5f6a7b8c@privaterelay.appleid.com>",
     "Packstück LP00123456789012: In Ihrem Land / Ihrer Region", "In Ihrem Land / Ihrer Region eingetroffen", "",
     "shipped", "LP00123456789012", "AliExpress"),
    ("ebay de handed over", "eBay <ebay@ebay.com>", "Ihre Sendung ist jetzt beim Versanddienstleister!",
     "Jetzt können Sie Ihre Sendung verfolgen!\nArtikelnr.:\n123456789012\nGeliefert an:\nMax Mustermann", "", "shipped", None, "eBay"),
    ("ebay de delivered", "eBay <ebay@ebay.com>", "📦PAKET ZUGESTELLT: USB-Kabel", "Artikelnr.:\n123456789012", "", "delivered", None, "eBay"),
    ("ebay delivered", "eBay <ebay@ebay.com>", "📦 ORDER DELIVERED: USB cable", "Item number: 123456789012", "", "delivered", None, "eBay"),
    ("ebay update", "eBay <ebay@ebay.co.uk>", "🚚 ORDER UPDATE: USB cable", f"Tracking number: {UPS}\nItem number: 123456789012\nDelivered to:\nJohn", "",
     "shipped", UPS, "eBay"),
    ("temu en", "Temu <transaction@order.temu.com>", "Order Shipped and UPS Tracking Number is Ready (Order ID: #PO-147-01234567890123456)",
     f"Your order has been shipped and the UPS tracking number is {UPS}.", "", "shipped", UPS, "Temu"),
    ("temu carrier before the number", "Temu <transaction@order.temu.com>", "Votre commande a été expédiée",
     "Le numéro de suivi Colissimo est 6A12345678901.", "", "shipped", "6A12345678901", "Temu"),
    ("target", "Target <orders@oe.target.com>", "Good news! Your order is on its way.", f"United Parcel Service Tracking # {UPS}", "",
     "shipped", UPS, "Target"),
    ("dhl de soon", "DHL <zustellung@dhl.de>", "Ihre Beispiel GmbH Sendung wird gleich zugestellt",
     "Ihre Sendung wird voraussichtlich\ninnerhalb der nächsten 15 Minuten\nzugestellt.\nIhre Sendungsnummer\n00340434161094042557", "",
     "out_for_delivery", "00340434161094042557", None),
    ("hermes de spot", "Hermes <noreply@paketankuendigung.myhermes.de>", "Dein Hermes Paket wurde an deinen WunschAblageort zugestellt.",
     "Sendungsnummer H1000123456789012345", "", "delivered", "H1000123456789012345", None),
    ("dpd de shop", "DPD <noreply@service.dpd.de>", "Im Pickup Paketshop wartet Ihr DPD Paket auf Sie", "Paketnummer: 01234567890123", "",
     "ready_for_pickup", "01234567890123", None),
]

BAD = [
    ("amazon de ordered", "Amazon.de <bestellbestaetigung@amazon.de>", "Bestellt: „USB-Kabel...“", "Bestellt\nVersendet\nIn Zustellung\nZugestellt\nZustellung: Freitag"),
    ("aliexpress ready to ship", "AliExpress <transaction@notice.aliexpress.com>", "Bestellung 8012345678901234: versandfertig",
     "Ihre Bestellung wurde verpackt und ist nun bereit für den Versand.\nBestätigt\nVerpackt\nZugestellt"),
    ("aliexpress to confirm", "AliExpress <transaction@notice.aliexpress.com>", "Bestellung 8012345678901234: auf Bestätigung wird gewartet",
     "Bestätigt\nVersandt\nZugestellt"),
    ("ebay label to print", "eBay <ebay@ebay.com>", "Your shipping label is ready", f"Tracking number: {UPS}"),
    ("rules of a shop", "Shop <info@shop.example>", "Important delivery update", "Customs clearance can take a week."),
    ("amazon de cancelled", "Amazon.de <order-update@amazon.de>", "Erfolgreiche Stornierung von Artikeln", "Ihr Paket wurde versendet"),
    ("invoice", "Amazon.fr <auto@amazon.fr>", "Votre facture est disponible", "Commande 171-1234567-1234567"),
    ("promo", "Cdiscount <promo@cdiscount.com>", "Livraison offerte ce week-end", "Votre colis est expédié en 24h"),
    ("return", "Zalando <info@zalando.fr>", "Ton retour a été livré", "Nous avons reçu ton colis"),
    ("sale", "Vinted <no-reply@vinted.fr>", "Ton bordereau d'envoi", "Tu as vendu un article"),
    ("order received", "Fnac <no-reply@fnac.com>", "Confirmation de votre commande",
     "Merci ! Vous recevrez un mail dès que votre commande sera expédiée."),
    ("personal", "Paul <paul@example.org>", "Dîner samedi", "On se voit samedi ? Mon numéro 0612345678"),
    ("review", "Darty <x@darty.com>", "Donnez votre avis sur votre livraison", "Votre colis a été livré"),
    ("cancelled", "Temu <x@temu.com>", "Votre commande a été annulée", "Le colis expédié..."),
    ("order received", "Boutique <info@boutique.example>", "Votre commande sur Boutique a été reçue !",
     "Merci ! Votre colis est expédié sous 48 h."),
    ("mail that was sent", "Shop <no-reply@shop.example>", "Your order", "This email has been sent to you by Shop."),
    ("mail that was sent, in German", "Shop <no-reply@shop.example>", "Deine Bestellung",
     "Diese E-Mail wurde an test@example.org versendet."),
    ("mail that was sent, in Spanish", "Shop <no-reply@shop.example>", "Tu pedido",
     "Este correo ha sido enviado por Shop."),
    ("mail that was sent, in Italian", "Shop <no-reply@shop.example>", "Il tuo ordine",
     "Questa e-mail è stata spedita da Shop."),
    ("release", "robot <notifications@github.com>", "[someone/parcel-butler] Pre-release 0.1.0",
     "Your parcel is ready for pickup. Commit: a1b2c3d4"),
]

# Nothing has left yet: (name, sender, subject, text, what links it to the next mails).
ORDERED = [
    ("amazon", "Amazon.fr <confirmation-commande@amazon.fr>", "Commandé : « Chaussettes... »",
     "Merci pour votre commande.\nCommandé\n\nExpédié\n\nEn cours de livraison\n\nLivré\n\nArrive le mardi\nN° de commande\n171-7654321-1234567",
     "171-7654321-1234567"),
    ("amazon several", "Amazon.fr <confirmation-commande@amazon.fr>", "Commandés : 2 « GPS Tracker Carte... »",
     "Merci pour votre commande.\nCommandé\nExpédié\nEn cours de livraison\nLivré\nArrive le lundi\nN° de commande\n171-7654321-1234567\n"
     "Vendu par Une Boutique\nÉtat: Neuf\nQuantité: 2\nLes articles expédiés par Amazon sont vendus par des tiers.", "171-7654321-1234567"),
    ("amazon es several", "Amazon.es <confirmar-envio@amazon.es>", "Pedidos: 2 \"Lámpara...\"",
     "Gracias por tu pedido.\nPedido n.º\n171-7654321-1234567", "171-7654321-1234567"),
    ("amazon it several", "Amazon.it <conferma-ordine@amazon.it>", "Ordinati: 2 \"Lampada...\"",
     "Grazie per il tuo ordine.\nOrdine n.\n171-7654321-1234567", "171-7654321-1234567"),
    ("amazon de", "Amazon.de <bestellbestaetigung@amazon.de>", "Bestellt: 2 \"Lampe...\"",
     "Danke für deine Bestellung.\nBestellnr.\n171-7654321-1234567", "171-7654321-1234567"),
    ("vinted", "Vinted <no-reply@vinted.fr>", "Ton reçu pour la commande « Un livre »",
     "Ton paiement a été reçu.\nNous t'enverrons un message dès que Paul aura expédié l'article.\n"
     "Cet e-mail t'a été envoyé par Vinted.", "Un livre"),
    ("english", "Maker Shop <no-reply@maker.example>", "Your order #7001234567 has been received",
     "You will get tracking information for your order by mail.", "7001234567"),
    ("german", "Shop <info@shop.example>", "Bestellbestätigung",
     "Vielen Dank für Ihre Bestellung Nr. 123456789. Sobald sie versandt wurde, erhalten Sie eine E-Mail.", "123456789"),
    ("spanish", "Tienda <info@tienda.example>", "Confirmación de tu pedido 123456789", "Te avisaremos cuando lo enviemos. Entrega en casa.", "123456789"),
    ("italian", "Negozio <info@negozio.example>", "Grazie per il tuo ordine", "Ordine n. 123456789. Ti scriveremo quando sarà spedito.", "123456789"),
    ("dutch", "Winkel <info@winkel.example>", "Bevestiging van je bestelling", "Bestelnummer 123456789. Bezorging: vrijdag.", "123456789"),
    ("polish", "Sklep <info@sklep.example>", "Potwierdzenie zamówienia 123456789", "Zamówienie nr 123456789. Dostawa kurierem.", "123456789"),
    ("purchase", "Shop <info@shop.example>", "Thank you for your purchase!", "Order #2212345678\nShipping address: 1 Example Street", "2212345678"),
    ("only in the text", "Boutique <info@boutique.example>", "Votre commande n° 2212345678",
     "Bonjour, nous avons bien reçu votre commande.\nVotre commande est confirmée. Livraison à domicile.", "2212345678"),
]

# No parcel will come from these, or nothing could link them to it.
NOT_ORDERED = [
    ("no number", "Fnac <no-reply@fnac.com>", "Confirmation de votre commande", "Vous recevrez un mail dès son expédition."),
    ("meal", "Uber Eats <noreply@uber.com>", "Votre commande est confirmée", "Commande n° 2212345678. Livraison dans 30 min."),
    ("ticket", "Theatre <info@theatre.example>", "Order confirmation", "Order number 2212345678. Your seats: A1, A2."),
    ("download", "Amazon.fr <digital-no-reply@amazon.fr>", "Merci pour votre commande", "Commande n° D01-1234567-1234567"),
    ("own sale", "Etsy <transaction@etsy.com>", "You received an order! Order #2212345678", "Your order has been received. Ship it by Friday."),
]

# Groceries to collect at the shop, whatever their mail says.
COLLECTED = [
    ("drive", "Auchan <noreply@serviceclients.auchan.net>", "Commande n°370000000 validée",
     "Votre commande Auchan n°370000000 a bien été prise en compte, votre paiement est validé.\nVous venez de faire vos courses avec Auchan.\n"
     "Votre commande est conservée 24h après votre créneau de livraison.\nDrive\nAuchan Drive Centre\nRetrait prévu le :\nlundi 28 décembre entre 14:00 et 14:30"),
    ("drive paid", "Auchan <noreply@auchan.net>", "Votre commande Auchan a bien été payée",
     "Votre commande Auchan n°370000000 a bien été payée\nVotre commande est bien validée.\nLes produits non livrés ne vous ont pas été facturés.\n"
     "Drive\nRetrait prévu le :\nlundi 28 décembre entre 14:00 et 14:30"),
    ("drive ready", "Carrefour <info@carrefour.fr>", "Votre commande Drive vous attend", "Commande n° 370000000. Elle est prête."),
    ("shop of drives", "E.Leclerc <noreply@leclercdrive.fr>", "Votre commande est confirmée", "Commande n° 370000000. Livraison au coffre."),
    ("english", "Tesco <orders@tesco.example>", "Your order is confirmed",
     "Order number 370000000. Click & Collect grocery order. Your collection slot: 2pm. Delivered to your car."),
    ("ready in english", "Shop <orders@shop.example>", "Your groceries are ready for pickup", "Order number 370000000. Curbside: stay in your car."),
    ("german", "Markt <info@markt.example>", "Bestellbestätigung", "Bestellnummer 370000000. Ihr Einkauf im Abholservice. Abholzeit: 14 Uhr. Lieferung ins Auto."),
    ("italian", "Super <info@super.example>", "Conferma ordine", "Ordine n. 370000000. Clicca e ritira: la tua spesa. Consegna in auto."),
    ("spanish", "Super <info@super.example>", "Confirmación de tu pedido", "Pedido 370000000. Supermercado. Franja de recogida: 14:00. Entrega en el coche."),
]

# The same shops send parcels, and others can be collected at a shop.
NOT_COLLECTED = [
    ("order of the same shop", "Auchan <noreply@serviceclients.auchan.net>", "Commande n°370000000 validée",
     "Votre commande Auchan n°370000000 a bien été prise en compte.\nDrive | Magasins | Promotions\nLivraison à domicile prévue lundi.", "ordered"),
    ("both in one order", "Auchan <noreply@serviceclients.auchan.net>", "Commande n°370000000 validée",
     "Votre commande Auchan n°370000000 a bien été prise en compte.\nDrive\nRetrait prévu le : lundi\nLivraison : 1 colis à domicile", "ordered"),
    ("shipped by the same shop", "Auchan <noreply@auchan.net>", "Votre commande a été expédiée",
     "Commande n°370000000. Votre colis est en route.\nDrive | Magasins", "shipped"),
    ("hard drive", "Shop <info@shop.example>", "Your order has shipped", "Order number 370000000. 1 x Hard drive 2 TB", "shipped"),
    ("flash drive", "Amazon.com <shipment-tracking@amazon.com>", "Shipped: Flash Drive 64 GB", "Your order 171-1234567-1234567 is on its way.", "shipped"),
    ("usb drive at a shop", "Fnac <no-reply@fnac.com>", "Votre commande : USB Drive 64 Go", "Commande n° 370000000 confirmée. Retrait prévu lundi. "
     "Livraison gratuite en magasin.", "ordered"),
    ("click and collect", "Mode <info@mode.example>", "Order confirmation", "Order number 370000000. Click & Collect. Collection time: we will tell you "
     "when it is delivered to our shop. Thank you for shopping with us.", "ordered"),
    ("parcel at a shop", "Fnac <no-reply@fnac.com>", "Votre commande vous attend", "Commande n° 370000000. Venez retirer votre commande en magasin.",
     "ready_for_pickup"),
]

CANCELLED = [
    ("french", "Temu <x@temu.com>", "Votre commande a été annulée", "Commande n° 2212345678. Le colis expédié..."),
    ("english", "Shop <x@shop.example>", "Your order #2212345678 has been cancelled", "You will be refunded."),
    ("german", "Shop <x@shop.example>", "Stornierung deiner Bestellung", "Bestellnummer 2212345678"),
    ("in the text", "Shop <x@shop.example>", "Your order #2212345678", "Your order was canceled by the shop."),
]
