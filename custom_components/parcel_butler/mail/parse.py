"""What a mail says about a parcel: its stage, its possible numbers, its order.

Numbers found here are only candidates: the engine then confirms which ones are real tracking numbers.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from email import message_from_bytes, policy
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
import json
import re
from urllib.parse import unquote, urlsplit

from .items import items_in, join
from .pictures import photo_in, photo_name
from .senders import (
    NAMES,
    brand_of,
    carrier_at,
    carrier_of,
    country_of,
    domain_of,
    known_shop,
    listed_name,
    settle,
    shop_name,
)

# A mail is read whole in one go, which nothing can interrupt. No real one comes close to these lengths.
MAX_TEXT, MAX_LINKS, MAX_SUBJECT, MAX_ADDRESS = 200_000, 2_000, 1_000, 320

ORDERED, CANCELLED = "ordered", "cancelled"
SHIPPED, OUT, READY, DELIVERED = "shipped", "out_for_delivery", "ready_for_pickup", "delivered"

LINK, SCHEMA, LABEL, PATTERN = "link", "schema", "label", "pattern"

_F = re.IGNORECASE

# --- Sorting by subject, before opening the mail ---

SUBJECT_WORDS = re.compile(
    r"colis|livr|exp[ée]di|confirmation d'envoi|suivi|transporteur|en route|en chemin|point relais|command|achat|retrait|"
    r"parcel|package|ship|deliver|dispatch|tracking|on (?:its|the) way|order|courier|"
    r"paket|packst[üu]ck|sendung|versand|versendet|verschickt|zustell|zugestellt|zoll|unterwegs|bestellung|"
    r"env[ií]o|enviad|paquete|pedido|entrega|en camino|en reparto|seguimiento|aduan|"
    r"lieferung|geliefert|abhol|recog|spedi|pacco|consegn|ordine|ritir|in arrivo|dogan|customs|d[ée]douan|"
    r"verzonden|verstuurd|bezorg|pakket|onderweg|bestelling|afgehaald|levering|zending|"
    r"encomenda|rastre|entregue|enviad|a caminho|przesy|paczk|wys[łl]an|zam[óo]wieni|dostaw|dor[ęe]cz|dostarcz|odbior|"
    r"bestellbest|^\W*(?:bestellt|besteld|ordinat[oi])\s*:|auftragsbest|purchase|compra|acquisto|ordrebek|"
    r"leverans|levere|f[öo]rs[äa]ndelse|skickat|pakke|forsendelse|afsendt|p[åa] v(?:[äa]g|ej|ei)\b",
    _F,
)

_IGNORE_SUBJECT = re.compile(
    r"\bretour\b|rembours|refund|\breturn(?:s|ed|ing)?\b|r[üu]cksendung|devoluci|\breso\b|"
    r"votre avis|ton avis|donnez|[ée]valu|enqu[êe]te|satisfaction|feedback|review|rate your|bewert|"
    r"facture|invoice|rechnung|newsletter|"
    r"article vendu|avez vendu|as vendu|bordereau|[ée]tiquette d'(?:envoi|exp)|you(?:'ve)? sold|"
    r"annul|cancel|stornier|abgebrochen|kauf abbrechen|"
    r"erstattung|gutschrift|gutschein|umfrage|hast .{0,60}verkauft|(?:gratis|kostenlose[rn]?) ?(?:versand|lieferung)|versandkostenfrei|"
    r"factura|reembolso|opini[óo]n|valora (?:tu|su)|has vendido|env[íi]o gratis|"
    r"fattura|rimborso|recension|annullat|hai venduto|spedizione gratuita|"
    r"factuur|geannuleerd|terugbetaling|beoordel|je hebt .{0,60}verkocht|gratis (?:verzending|bezorging)|"
    r"fatura|frete gr[áa]tis|avalie|vendeste|voc[êe] vendeu|faktur|anulowan|\bzwrot|darmowa dostawa|fri frakt|"
    r"livraison (?:offerte|gratuite)|free (?:shipping|delivery)|frais de port|-\s?\d{2}\s?%|code promo|soldes",
    _F,
)

# --- Stages ---

# What has not happened yet: removed from the text before looking for a stage.
_NOT_YET = re.compile(
    r"(?:d[èe]s que|lorsque|quand|une fois|apr[èe]s que|as soon as|once|when|after|if|sobald|wenn|nachdem|cuando|una vez que|en cuanto|quando|(?:non )?appena|"
    r"dopo che|zodra|wanneer|nadat|assim que|gdy|kiedy|n[äå]r)\b"
    r"[^.!?\n]{0,120}|"
    r"(?:sera|seront|va [êe]tre|vont [êe]tre|will be|wird(?! (?:heute|gleich|jetzt|gerade)\b)|werden(?! heute)|ser[áa]n?|sar[àa]|zal|kommer att|vil blive?|zostanie)(?: \w+){0,2} "
    r"(?:livr|exp[ée]di|envoy|remis|deliver|ship|dispatch|sent|versandt|verschickt|geliefert|zugestellt|enviad|entreg"
    r"|spedit|consegnat|bezorgd|geleverd|verzonden|leverer|dostarczon|dor[ęe]czon)\w*\b(?! (?:today|aujourd'hui|hoy|oggi|hoje))|"
    r"(?:wird|werden)(?! (?:heute|gleich|jetzt|gerade)\b) [^.!?\n]{0,60}\b(?:zugestellt|geliefert)|"
    r"(?:pas encore|not yet|bient[ôo]t|soon|noch nicht|nicht zugestellt|todav[íi]a no|a[úu]n no|non ancora|nog niet|ainda n[ãa]o|jeszcze nie)[^.!?\n]{0,60}",
    _F,
)

# "This mail was sent by the shop": the mail, not the parcel.
_THIS_MAIL = re.compile(
    r"\b(?:cet?|this|diese[rs]?|est[ea]|quest[oa]|dit|deze|ten|ta|detta|det h[äa]r|dette|denne) "
    r"(?:(?:automatic|automated|automatische) )?"
    r"(?:e-?mails?|mail|courriel|message|nachricht|correo|mensaje|messaggio|bericht|mensagem|wiadomo[śs][ćc]|meddelande|mejl|besked|melding)\b"
    r"[^.!?\n]{0,80}",
    _F,
)

_STAGES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (DELIVERED, re.compile(
        r"(?:a|ai|avez|ont) (?:bien )?[ée]t[ée] (?:livr[ée]|remis(?:e)? (?:[àa]|en main|dans)|distribu[ée]|(?:retir[ée]|r[ée]cup[ée]r[ée])(?!e?s? par ))|"
        r"(?:est|sont) (?:bien )?(?:livr[ée]|arriv[ée]e?s? (?:chez vous|[àa] destination))|livraison effectu[ée]e|"
        r"^\s*livr[ée]e?s?\b(?! par| en| sous| avant| gratuit| [àa] ?:)|"
        r"(?:has|have|was|were) (?:been )?(?:successfully )?delivered|^\s*delivered\b(?! to ?:)|"
        r"^\s*(?:(?:order|package|parcel|item)s? delivered|(?:commande|colis) livr[ée]e?|(?:bestellung|paket|sendung) (?:zugestellt|geliefert)|"
        r"(?:pedido|paquete) entregado|(?:ordine|pacco) consegnato|(?:bestelling|pakket) bezorgd)\s*(?=[:!.\n]|$)|"
        r"(?:wurde|wurden|ist) (?:(?:erfolgreich|heute|soeben|gerade|eben|bereits|ihnen|dir) ){0,3}(?:zugestellt|geliefert)\b|"
        r"^\s*(?:zugestellt|geliefert)\b(?! (?:von|bis|am|an|in|durch|nach)\b)|(?:paket|sendung) erfolgreich zugestellt|"
        r"(?:wurde|wurden)(?:(?!\bnicht\b)[^.!?\n]){0,40}(?:ablageort|wunschort|haust[üu]r|briefkasten|gew[üu]nschten ort)"
        r" (?:erfolgreich )?(?:zugestellt|abgestellt|abgelegt|eingeworfen)|erfolgreiche (?:haust[üu]r)?zustellung|liegt im briefkasten|"
        r"(?:bestellung|paket|sendung) ist angekommen(?=[.!\n]|$)|"
        r"(?:beim|(?:bei|an) (?:ihren|ihrem|deinen|deinem|einen|einem)) nachbarn? (?:abgegeben|zugestellt)|"
        r"(?:ha sido|fue) entregad[oa](?! a(?:l| la| los)? (?:transport|correos|mensaj|agencia))|se ha entregado (?!al? )|"
        r"hemos entregado|^\s*entregad[oa]\b(?! (?:por|en|al?)\b)|entrega realizada|"
        r"[èe] stat[oa] consegnat[oa](?! a(?:l|lla|lle)? (?:corriere|spedizion|poste))|abbiamo consegnato|"
        r"^\s*consegnat[oa]\b(?! (?:da|al?)\b)|consegna (?:effettuata|completata|avvenuta)|"
        r"(?:is|zijn|hebben (?:we|wij) [^.!?\n]{0,30}) ?bezorgd|^\s*(?:bezorgd|afgeleverd)\b(?! door)|is afgeleverd|"
        r"foi entregue(?! a(?:o|os)? (?:transport|correio))|^\s*entregue\b(?! (?:por|em|ao?)\b)|"
        r"zosta[łl][aoy]? (?:dostarczon|dor[ęe]czon)[aey]?|^\s*(?:dostarczono|dor[ęe]czono)\b|^\s*(?:levererat|leveret|levert)\b(?! til)|"
        r"har (?:levererats|blivit levererad|blevet leveret|blitt levert)(?! til)|(?:[äa]r|er) (?:levererat?|leveret|levert)\b(?! til)",
        _F | re.M)),
    (READY, re.compile(
        r"(?:disponible|pr[êe]te?|arriv[ée]e?)[^.!?\n]{0,30}(?:relais|locker|consigne|bureau de poste|point de retrait|retir[ée])|"
        # Alone, only with the parcel first: the delivery slot of a parcel can be "available" too.
        r"(?:^|\n)\W*(?:(?:votre|ton) colis|(?:tu|su) paquete|il (?:tuo|suo) pacco|(?:je|uw) pakket|(?:a tua|a sua) encomenda)"
        r"(?: [^\s.!?]{4,40})? (?:est|(?:ya )?est[áa]|[èe]|is) (?:disponible|disponibile|beschikbaar|dispon[íi]vel)\b(?! (?:en ligne|sur|dans votre espace|online|en l[íi]nea))|"
        r"(?:vous|t')\s?attend|peut [êe]tre retir[ée]|venez (?:le )?(?:chercher|retirer|r[ée]cup[ée]rer)|"
        r"ready (?:for|to) (?:be )?(?:pick(?:ed)?[ -]?up|collect\w*)|available for (?:pick ?up|collection)|"
        r"liegt[^.!?\n]{0,60}(?:bereit|zur abholung)|abholbereit|zur abholung bereit|(?:paketshop|filiale|packstation) wartet|"
        r"wartet[^.!?\n]{0,40} (?:paketshop|filiale|packstation)|kann (?:(?!ab\b)\w+ ){0,4}abgeholt werden|"
        r"list[oa] para (?:recoger|ser recogid[oa]|(?:su|la) recogida)|disponible para (?:(?:su |la )?recogida|recoger)|"
        r"(?:puedes|puede) (?:pasar a )?recoger|"
        r"pront[oa] (?:per (?:il |essere )?|al )ritir|disponibile (?:per il|al) ritiro|(?:puoi|pu[òo]) (?:gi[àa] |ora )?ritirar|"
        r"ligt[^.!?\n]{0,60}klaar|klaar om (?:op|af) ?(?:gehaald|te halen)|kan worden (?:op|af)gehaald|"
        r"pront[oa] para (?:levanta|retira|recolh)|dispon[íi]vel para (?:levanta|retira|recolh)|"
        r"gotow[aey] do odbioru|czeka na odbi[óo]r|"
        r"(?:redo|klar[at]?) (?:att h[äa]mtas|til (?:af)?henting|til afhentning)|finns att h[äa]mta|kan h(?:entes|[äa]mtas)", _F)),
    (OUT, re.compile(
        r"en cours de livraison|(?:livr[ée]e?s?|arrive|livraison)[^.!?\n]{0,25}aujourd'hui|en tourn[ée]e|"
        r"out for delivery|(?:arriving|delivered|delivery|arrives|delivering it) today|with your local (?:\w+ )?courier|"
        r"in zustellung|(?:kommt|lieferung|zustellung|trifft) heute|wird heute|(?:paket|sendung|lieferung) wird (?:gleich|jetzt|gerade) zugestellt|(?:im|in das) zustellfahrzeug|"
        r"en reparto|(?:sale|salido|sali[óo]) a reparto|(?:llega|entrega) hoy|"
        r"(?<!pres[oa] )in consegna|(?:arriva|consegna) oggi|"
        r"wordt vandaag|vandaag bezorgd|(?:komt|bezorging) vandaag|bezorger is onderweg|"
        r"saiu para entrega|em distribui[çc][ãa]o|(?:chega|entrega) hoje|"
        r"wydan[aey] do dor[ęe]czenia|w dor[ęe]czeniu|dzi[śs] dor[ęe]cz\w+|"
        r"ute f[öo]r leverans|under utdelning|ude til levering|ute til levering", _F)),
    (SHIPPED, re.compile(
        r"(?:a|ont) (?:bien )?[ée]t[ée] (?:exp[ée]di|envoy|confi|remise? (?:au|[àa] notre) transporteur|pris(?:e)? en charge)\w*|"
        r"vient d'[êe]tre (?:exp[ée]di|envoy|confi|pris(?:e)? en charge)\w*|(?:est|sont) (?:exp[ée]di\w*|en route|en chemin|partie?s?\b|en transit)|"
        r"avons (?:exp[ée]di|envoy)\w*|a envoy[ée] (?:ton|votre) (?:colis|article)|^\s*exp[ée]di[ée]e?s?\b|"
        r"en cours d'acheminement|exp[ée]dition de (?:votre|ta) commande|confirmation d'exp[ée]dition|"
        r"(?:votre|ton) colis (?:est|arrive)|"
        r"(?:has|have) (?:been )?(?:packed and )?(?:shipped|dispatched|sent)|(?:is|are) on (?:its|the|their) way|^\s*(?:shipped|dispatched)\b|"
        r"^tracking (?:information|details|number) for your (?:[\w.-]+ ){0,2}order|"
        r"(?:order|package|parcel|item)s? (?:has |have )?(?:just )?shipped|shipping confirmation|we(?:'ve| have) shipped|"
        r"(?:wurde|wurden|haben (?:wir )?|hat )[^.!?\n]{0,50}(?:versandt|verschickt|versendet|abgeschickt)\b|"
        r"^\s*(?:versandt|verschickt|versendet)\b|^\s*(?:onderweg|unterwegs)\s*:|zustellung (?:wurde )?versucht|versuchte zustellung|aktualisierung der lieferung|"
        r"(?:beim|dem) versand(?:dienstleister|unternehmen|partner)|ist (?:unterwegs|auf dem weg)|auf den weg gebracht|versandbest[äa]tigung|"
        r"(?:ha sido|fue|hemos|se ha) enviad[oa]|^\s*enviad[oa]\b|en camino|en tr[áa]nsito|confirmaci[óo]n de(?:l)? env[íi]o|"
        r"(?:[èe] stat[oa]|abbiamo) spedit[oa]|^\s*spedit[oa]\b|[èe] (?:in viaggio|in arrivo|partit[oa])|"
        r"pres[oa] in (?:carico|consegna)|conferma (?:di|della) spedizione|"
        r"is (?:verzonden|verstuurd|onderweg)|hebben [^.!?\n]{0,40}(?:verzonden|verstuurd)|^\s*verzonden\b|verzendbevestiging|"
        r"foi (?:enviad|expedid|despachad|postad)[oa]|a caminho|em tr[âa]nsito|"
        r"zosta[łl][aoy]? (?:wys[łl]an|nadan)[aey]?|(?:jest|ju[żz]) w drodze|wys[łl]ali[śs]my|^\s*wys[łl]ano\b|^\s*skickat\b|"
        r"har skickats|(?:[äa]r|er) p[åa] v(?:[äa]g|ej|ei)\b|er (?:afsendt|sendt)", _F | re.M)),
)

# The progress bar of a shop names every step, whatever the parcel is at: "Commandé, Expédié, En cours de livraison, Livré".
_STEP = (
    r"(?:command[ée]e?|commande (?:pass[ée]e|re[çc]ue|confirm[ée]e|valid[ée]e)|(?:en )?pr[ée]paration|pr[ée]par[ée]e?|"
    r"exp[ée]di[ée]e?|en (?:transit|route|livraison|cours de livraison)|livr[ée]e?|"
    r"ordered|order (?:placed|received|confirmed)|processing|preparing|packed|shipped|dispatched|in transit|"
    r"out for delivery|delivered|"
    r"bestellt|in bearbeitung|versandt|verschickt|versendet|unterwegs|in zustellung|zugestellt|geliefert|"
    r"pedido|preparado|en preparaci[óo]n|enviado|en (?:camino|tr[áa]nsito|reparto)|entregado|"
    r"ordinato|in preparazione|spedito|in (?:transito|consegna)|consegnato|"
    r"besteld|in behandeling|verzonden|onderweg|bezorgd|"
    r"em (?:prepara[çc][ãa]o|tr[âa]nsito)|saiu para entrega|entregue|"
    r"zam[óo]wiono|w przygotowaniu|wys[łl]ano|w drodze|dostarczono|"
    # Those of the marketplaces that send from another continent.
    r"confirm[ée]e?|emball[ée]e?|(?:arriv[ée]e? )?dans votre pays(?: ?/ ?(?:votre )?r[ée]gion)?|"
    r"confirmed|ready to ship|(?:arrived )?in your country(?: ?/ ?(?:your )?region)?|"
    r"best[äa]tigt|verpackt|versandfertig|im transit|in ihrem land(?: ?/ ?ihrer region)?(?: (?:eingetroffen|angekommen))?|"
    r"confirmado|empaquetado|embalado|(?:ha llegado a|en) (?:tu|su) pa[íi]s(?: ?/ ?regi[óo]n)?|"
    r"confermato|imballato|(?:arrivato )?nel (?:tuo|suo) paese(?: ?/ ?(?:nella (?:tua|sua) )?regione)?|"
    r"bevestigd|verpakt|potwierdzono|spakowano)"
)
_STEPS = re.compile(rf"(?<!\w){_STEP}(?:\W+{_STEP}){{2,}}(?!\w)", _F)
# Where a parcel from another continent is. In a subject only: elsewhere, the words are also those of sale conditions.
_MOVING = re.compile(
    r"\bin transit\b|(?:collected|picked up) by (?:the |our )?(?:carrier|courier)|sorting cent(?:er|re)|customs (?:clearance|cleared)|"
    r"(?:left|departed)(?: from)? the (?:departure|origin)|handed (?:over )?to (?:the |an )?(?:airline|carrier)|(?:in|reached) your country|"
    r"delivery (?:status )?update|delivery attempt|"
    r"\ben transit\b|(?:r[ée]cup[ée]r[ée]|retir[ée]|collect[ée])e? par (?:le |notre )?(?:transporteur|coursier|livreur)|centre de tri|"
    r"d[ée]douanement|dans votre pays|tentative de livraison|"
    r"\bim transit\b|vom (?:kurier|versandpartner|versanddienstleister) abgeholt|sortierzentrum|verzollung|zollabfertigung|beim zoll|"
    r"abflugregion|an fluggesellschaft|in ihrem land|neuer lieferstatus|zustellversuch|"
    r"en tr[áa]nsito|recogid[oa] por (?:el |la )?(?:transportista|mensajer|courier)|centro de clasificaci[óo]n|despacho (?:de aduanas|aduanero)|"
    r"en (?:tu|su) pa[íi]s|intento de entrega|"
    r"in transito|ritirat[oa] dal corriere|centro di smistamento|sdoganamento|nel (?:tuo|suo) paese|tentativo di consegna|"
    r"opgehaald door (?:de |het )?(?:koerier|vervoerder)|sorteercentrum|"
    r"em tr[âa]nsito|(?:coletad|recolhid)[oa] pel[ao] transportador|centro de triagem|desembara[çc]o|"
    r"w tranzycie|odebran[aey] przez (?:kuriera|przewo[źz]nika)|sortowni|odprawa celna",
    _F,
)
# "Confirmation d'envoi": of a parcel from a shop, but a form on a website says it of a message too.
_SENDING = re.compile(r"\bconfirmation d'envoi\b", _F)
# An order confirmation: nothing has left yet, whatever its text says about what comes next.
_ORDERED = re.compile(
    r"^\W*(?:command[ée]e?s?|ordered|bestellt|pedidos?|ordinat[oi]|besteld|zam[óo]wiono)\s*:|"
    r"\b(?:commande|order|bestellung|pedido|ordine|bestelling|zam[óo]wienie)\b[^.!?\n]{0,40}\b(?:re[çc]ue|enregistr[ée]e|confirm[ée]e|valid[ée]e|"
    r"received|confirmed|best[äa]tigt|eingegangen|confirmad[oa]|recibid[oa]|confermat[oa]|ricevut[oa]|"
    r"ontvangen|bevestigd|recebid[oa]|potwierdzone|przyj[ęe]te)\b|"
    r"confirmation (?:de |d')(?:votre |ta |la )?commande|merci (?:pour|de) (?:votre|ta) commande|order confirmation|"
    r"thank(?:s| you) for your order|(?:bestell|auftrags)best[äa]tigung|confirmaci[óo]n de(?:l| tu| su) pedido|conferma (?:dell')?ordine|"
    r"\bre[çc]u (?:pour|de) (?:votre |ta |la )?commande|\breceipt for (?:your |the )?(?:order|purchase)|"
    r"dank f[üu]r (?:ihre|deine|die) bestellung|gracias por (?:tu|su) (?:pedido|compra)|grazie per (?:il (?:tuo|suo) |l')ordine|"
    r"(?:order|bestel)bevestiging|bevestiging van (?:je|uw) bestelling|orderbekr[äa]ftelse|ordrebekr(?:æ|e)ftelse|"
    r"confirma[çc][ãa]o (?:do|da|de) (?:(?:teu|tua|seu|sua) )?(?:pedido|encomenda|compra)|potwierdzenie (?:przyj[ęe]cia )?zam[óo]wienia|"
    r"thank(?:s| you) for your purchase|merci (?:pour|de) (?:votre|ton|ta) (?:achat|commande)|"
    r"bedankt voor (?:je|uw) bestelling|obrigad[oa] pel[ao] (?:tua|sua|seu) (?:encomenda|compra|pedido)",
    _F,
)
# The parcel is packed and has its number, but the carrier does not have it yet.
_HANDED_SOON = re.compile(
    r"va (?:bient[ôo]t )?[êe]tre (?:remise?|confi[ée]e?) [àa]|pr[êe]te? [àa] (?:[êe]tre exp[ée]di|partir)|"
    r"will (?:soon |shortly )?be handed (?:over )?to|(?:about|ready) to (?:be )?ship|"
    r"wird (?:(?:in k[üu]rze|bald|demn[äa]chst) )?an [^.!?\n]{2,30} [üu]bergeben|versandbereit|bereit (?:f[üu]r den|zum) versand|"
    r"va a ser entregad[oa] a|list[oa] para (?:ser enviad|el env[íi]o)|sar[àa] affidat[oa] a|pront[oa] per (?:la spedizione|essere spedit)", _F
)
_ORDER_NOUN = r"(?:commande|order|bestellung|pedido|ordine|bestelling|encomenda|zam[óo]wienie)"
# The order will not come. Conditions say that it can be cancelled, so the text has to say that it was.
_CANCELLED_SUBJECT = re.compile(
    rf"\b{_ORDER_NOUN}\b.{{0,60}}\b(?:annul[ée]e|cancell?ed|storniert|cancelad[oa]|annullat[oa]|geannuleerd|anulowan[eoa])\b|"
    rf"\b(?:annulation|cancell?ation|stornierung|cancelaci[óo]n|annullamento|annulering|cancelamento|anulowanie)\b.{{0,20}}\b{_ORDER_NOUN}\b", _F
)
_CANCELLED_TEXT = re.compile(
    rf"\b{_ORDER_NOUN}\b[^.!?\n]{{0,40}} (?:a (?:bien )?[ée]t[ée] annul[ée]e|(?:has been|was) cancell?ed|wurde (?:\w+ )?storniert|"
    r"(?:ha sido|fue|se ha) cancelad[oa]|[èe] stat[oa] annullat[oa]|(?:is|werd) geannuleerd|foi cancelad[oa]|zosta[łl][oa] anulowan[eoa])", _F
)
# The mail that a shop gets for its own sale.
_ORDER_TO_SEND = re.compile(
    r"^\W*(?:(?:vous avez|tu as) (?:re[çc]u )?une nouvelle commande|nouvelle commande|new order|neue bestellung|nuevo pedido|nuovo ordine|"
    r"nieuwe bestelling|nova encomenda|novo pedido|nowe zam[óo]wienie)|you(?:'ve| have)? (?:received|got) an? (?:new )?order", _F
)
# Meals and groceries, without any parcel.
_MEALS = re.compile(
    r"[@.](?:uber|ubereats|deliveroo|just-?eat|lieferando|takeaway|thuisbezorgd|doordash|grubhub|glovoapp|glovo|foodora|foodpanda|wolt|pyszne|"
    r"dominos|pizzahut|picnic|flink|getir|gopuff|instacart|ocado|coursesu|[\w-]*drive)\.", _F
)
# Groceries that the customer collects by car: "Drive" in French. Shops that offer it also send real parcels.
# Not the hard drive that someone ordered.
_DRIVE_SUBJECT = re.compile(r"\b(?:commande|courses|retrait|panier|pedido|encomenda|zam[óo]wieni\w*)\b[^.!?:«\"\n]{0,30}\bdrive\b", _F)
_DRIVE = re.compile(
    r"(?<!hard )(?<!flash )(?<!usb )(?<!pen )(?<!thumb )(?<!state )(?<!ssd )(?<!disk )(?<!disc )(?<!google )\bdrive\b(?! (?:up|to|in)\b)", _F
)
_DRIVE_SLOT = re.compile(
    r"retrait (?:pr[ée]vu|de (?:votre|ta) commande)|(?:cr[ée]neau|heure|date|jour) de retrait|(?:retirer|r[ée]cup[ée]rer|chercher) (?:votre|ta) commande|"
    r"(?:recogida|recoger|levantamento|recolha)\b[^.!?\n]{0,40}(?:pedido|encomenda|tienda|loja|hora|franja)|(?:ritiro|ritirare)\b[^.!?\n]{0,40}(?:ordine|spesa|orari)|"
    r"(?:odbi[óo]r|odebra[ćc])\b[^.!?\n]{0,40}(?:zam[óo]wieni|zakup)", _F
)
_GROCERIES = re.compile(
    r"\b(?:groceries|grocery|weekly shop|supermarkte?t?|abholservice|wocheneinkauf|lebensmittel|courses|supermercado|spesa|boodschappen|spo[żz]ywcz\w+)\b", _F
)
_COLLECTED = re.compile(
    r"\bclick ?(?:&|and|\+|et|e|y|n) ?(?:collect|car)\b|\b(?:collection|pick-?up) (?:slot|time|window)|curbside|kerbside|grocery pick-?up|"
    r"abholservice|abhol(?:zeit)?fenster|abholzeit|franja (?:horaria )?de recogida|hora de recogida|clicca (?:e|&) ritira|fascia (?:oraria )?di ritiro|"
    r"ritiro della spesa|(?:afhaal|ophaal)(?:moment|tijd|service)|clique e retire|hor[áa]rio de (?:recolha|levantamento)|kliknij i odbierz|"
    r"odbi[óo]r zakup[óo]w|godzina odbioru", _F
)
# These words are only in the mail when something is sent, even if the rest of the order is collected.
_SENT_TOO = re.compile(
    r"\bcolis\b|point relais|num[ée]ro de suivi|\bparcels?\b|tracking|\bpaket\b|sendungs|\bpaquete|seguimiento|\bpacco\b|tracciamento|\bpakket|"
    r"track ?(?:&|and|en) ?trace|encomenda (?:enviada|expedida)|rastre|\bpaczk|przesy[łl]k", _F
)
_DOWNLOAD = re.compile(r"\bD\d{2}-\d{7}-\d{7}\b")  # an order of Amazon with nothing to send
_TO_DELIVER = re.compile(
    r"exp[ée]di|livr|colis|suivi|\bship|dispatch|deliver|parcel|package|tracking|versand|versend|zustell|liefer|paket|sendung|"
    r"env[ií]o|enviar|entreg|paquete|seguimiento|sped|consegn|pacco|verzend|verzond|bezorg|pakket|encomenda|rastre|"
    r"wys[łl]|dostaw|dostarcz|paczk|leverans|leverer|levering", _F
)
_MOVES = re.compile(r"exp[ée]di|livr|ship|dispatch|deliver|versand|versend|zustell|liefer|envi|entreg|sped|consegn|verzond|bezorg|wys[łl]a|dostarcz|leverer", _F)

# --- Numbers ---

_CARRIERS = "|".join(re.escape(name).replace(r"\ ", " ") for name in sorted(NAMES, key=len, reverse=True))
# "Package 123: customs clearance started", in the subject of a shop.
_SUBJECT_NUMBER = re.compile(
    r"\b(?:paket|packst[üu]ck|package|parcel|colis|paquete|pacote|encomenda|pacco|pakket|paczk[ai]|przesy[łl]k[ai]|"
    r"(?:zollabfertigung|customs clearance|d[ée]douanement|despacho de aduanas|sdoganamento|desembara[çc]o aduaneiro)(?: \w+){1,3}) "
    r"([A-Z0-9]{8,35})\b(?! ?€)", _F
)
# A label to print is for a parcel that the reader sends.
_LABEL_TO_PRINT = re.compile(
    r"(?:versand|r[üu]cksende|paket)(?:etikett|marke|schein\b)|(?:shipping|return|postage) label|[ée]tiquette|etiqueta|etichetta|etykiet|verzendlabel", _F
)
_LABEL = re.compile(
    r"(?:(?:num[ée]ro|n[°ºo]\.?|code|r[ée]f(?:[ée]rence|\.)?) ?(?:de |du |d['’ ])?(?:votre )?"
    r"(?:suivi|colis|exp[ée]dition|envoi)(?: (?:du |de (?:votre )?)?colis\b)?|"
    r"(?:colis|suivi|envoi) ?(?:n[°ºo]\.?|num[ée]ro)|"
    r"(?:tracking|parcel|shipment|package|waybill|consignment|awb)[ -]?(?:number|no\.?|id|code|ref(?:erence)?|#|nr\.?)|\bawb\b|"
    r"(?:sendungs|paket|paketschein|frachtbrief|tracking)[ -]?(?:verfolgungs)?(?:nummer|nr\.?|code|id)|"
    r"(?:n[úu]mero|n[°ºo.]{1,2}|c[óo]digo) (?:de |do |da )?(?:seguimiento|env[íi]o|expedici[óo]n|paquete|gu[íi]a|localizador|"
    r"rastreo|rastreio|rastreamento|encomenda|objeto|envio)|"
    r"(?:codice|numero|n[°ºo.]{1,2}) (?:di |del |della )?(?:tracciamento|tracciabilit[àa]|tracking|spedizione|pacco|collo)|lettera di vettura|"
    r"track ?(?:&|en|and) ?trace(?:[ -]?(?:code|nummer|number))?|(?:volg|zendings?|pakket)[ -]?(?:nummer|code)|"
    r"(?:numer|nr) (?:przesy[łl]ki|paczki|listu przewozowego)|"
    r"(?:kolli|sp[åa]rnings|f[öo]rs[äa]ndelse|paket|pakke|sporings|forsendelses)(?:nummer|nr\.?|id|-id))",
    _F,
)
# "Your tracking number is 123", "votre numéro de suivi Colissimo est 123".
_AFTER_LABEL = re.compile(
    r"[\s:：#°()\-–>]*"
    rf"(?:(?i:(?:de|d'|von|bei|di|del|van|bij|da|for|with|chez) ?)?(?i:{_CARRIERS})\b[\s:：#()]*)?"
    r"(?:(?:est|is|ist|es|è|é|lautet|le|the|n°)\b[\s:：]*)?([A-Z0-9][A-Z0-9 .\-]{5,48})(?![a-zà-ÿ])"
)
# In the mail of a carrier: "votre colis AMAZON 520 011 114 705", without the words "tracking number".
_IN_GROUPS = re.compile(
    r"\b(?:colis|parcel|package|paket|sendung|paquete|env[íi]o|pacco|pakket|encomenda|przesy[łl]ka|paczka)\b(?: [\w.&'-]{2,20}){0,2}? "
    r"(\d{2,5}(?: \d{2,5}){1,7})(?![\w/€$£%:]| ?(?:€|eur\b))", _F
)
_TOKEN = re.compile(r"(?<![\w@/.=%&+-])[A-Z0-9]{8,35}(?![\w@/=%&-])")
# A French phone number has a shape of its own. Any other one is only known by what comes before it.
_PHONE = re.compile(r"^(?:0[1-9]\d{8}|(?:0033|33)[1-9]\d{8})$")
_CALL = re.compile(
    r"(?:(?<![\w+])\+(?=\d)|\b(?:t[ée]l(?:[ée]phone|[ée]fono|efon|efono|efoon)?|phone|fax|hotline|mobile?|mobil|m[óo]vil|"
    r"cellulare|whatsapp|rufnummer|call(?: us)?(?: at| on)?|appele[rz](?: le| au)?)\b\.?[ :]{0,3}\+?)"
    r"\(?\d[\d ()./-]{5,18}\d", _F
)
# A link to the order: its text says so, or its address has the number of the order.
_ORDER_WORD = r"(?:commande|order|bestellung|bestelling|pedido|orden|ordine|zam[óo]wieni[ea])"
_SEE = (
    r"(?:voir|vois|afficher?|consulter?|acc[ée]der|g[ée]rer|d[ée]tails?|view|see|show|manage|check|ansehen|anzeigen|zeigen|"
    r"zu deiner|zur|ver|consultar|vedi|visualizza|bekijk)"
)
_ORDER_TEXT = re.compile(rf"^(?=.*\b{_SEE}\b)(?=.*\b{_ORDER_WORD}\b).{{5,60}}$", _F)
_ORDER_PATH = re.compile(r"order|commande|bestell|pedido|orden|ordin[ei]|zamowieni|purchase|achat", _F)
_NOT_THE_ORDER = re.compile(
    r"track|suiv|retour|return|cancel|annul|invoice|facture|rechnung|review|avis|feedback|survey|help|aide|contact|"
    r"r[üu]cksend|r[üu]ckgabe|stornier|sendung|verfolg|bewert|hilfe|kontakt|seguim|rastre|devol|factura|fatura|ayuda|opini|"
    r"tracci|\breso\b|fattura|recension|aiuto|volg|hulp|factuur|zwrot|pomoc|"
    r"support|unsubscribe|qr-?code|conditions|autres?\b|other\b|histor", _F
)
_CARRIER_NAMES = re.compile(rf"\b({_CARRIERS})\b", _F)
_AMAZON_ORDER = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
# "Commande n. : 123", "commande Auchan n°123", "order with the reference 123". What follows is only looked at, not
# consumed: in "Détails de la commande / Commande : 123", the second word has its chance too.
_ORDER = re.compile(
    r"(?i:commande|\border|\borden\b|bestell(?:nummer|ung|[ -]?nr\.?)|auftrags(?:nummer|[ -]?nr\.?)|bestelnummer|bestelling|pedido|"
    r"ordine|zam[óo]wieni[ea])"
    rf"(?:(?: (?!(?i:colis|suivi|parcel|package|paket|sendung|pakket|pacco|paquete|tracking|{_CARRIERS})\b)[A-Z][\w&'.-]{{1,20}}){{1,2}}"
    r"(?= (?i:n[°ºo]|n\.|num[ée]ro|number|nummer|#)))?"
    r"[\s:：#(]*"
    r"(?i:(?:(?:with (?:the )?|avec la |mit der |con (?:el |il )?|com o |met )?(?:r[ée]f(?:[ée]rence|\.)|n[úu]m[ée]ro|numer|number|nummer)|"
    r"id\b|n\.?[°ºo]\.?|n\.|nr\.?))?"
    r"[\s:：#]*(?=([A-Za-z0-9][A-Za-z0-9\-_/]{4,60}))"
)
_DATE = re.compile(r"\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})|\d{4}[/-]\d{1,2}[/-]\d{1,2}")
# "21412345Date de commande": two cells of a table without a space in between.
_NEXT_CELL = re.compile(r"(?<=\d)[A-Z][a-z]{2,}.*$")
_CUSTOMER = re.compile(
    r"(?:(?:customer|client|kunden|klant|kund)[ -]?(?:number|no\.?|id|nummer|nr\.?)|(?:num[ée]ro|n[°ºo]\.?) (?:de )?client|"
    r"n[úu]mero de cliente|(?:codice|numero) cliente)[\s:：#]*([A-Z0-9]{5,20})\b",
    _F,
)
# The number of an article looks like that of a parcel.
_ITEM = re.compile(
    r"(?:(?:artikel|item|article|produkt|product|object|sku)[ -]?(?:number|no\.?|id|nummer|nr\.?|n[°ºo]\.?|#)|\bsku|"
    r"(?:num[ée]ro|n[°ºo]\.?) (?:de |d'|de l')?(?:objet|article)|n[úu]mero (?:de(?:l)? )?art[íi]culo|(?:numero|codice) (?:dell')?(?:oggetto|articolo))"
    r"[\s:：#(]*([A-Z0-9]{8,20})\b", _F
)
# The orders in a parcel, in the links of AliExpress.
_ORDERS_IN_LINK = re.compile(r"[?&](?:tradeOrderIds?|o_ids|orderIds?)=([\d,]{8,})(?:&|$)")
_SENT_BY = re.compile(
    r"(?i:exp[ée]di[ée]e? par|envoy[ée]e? par|de la part de|commande chez|colis de(?: chez)?|(?:votre|ton) colis|sent by|parcel from|package from|"
    r"order from|(?:versendet|verschickt|versandt|paket|sendung|bestellung) von|(?:enviado|remetido) por|(?:spedito|inviato) da|"
    r"(?:verzonden|verstuurd) door|(?:pakket|zending|bestelling) van) "
    r"(?!notre|votre|nos|our|your|the|la |le |les |(?i:ihre|deine|unsere|uns\b|einem|der |die |dem |el |il |un|je |uw |ons|de |het )|N(?:o|r|um[ée]ro)\b)([A-Z0-9][\w&'. -]{1,30}?)"
    r"(?= (?:est|a|sera|va|vous|is|has|will|ist|wird|wurde|kommt|ha|est[áa]|è|sar[àa]|wordt|foi)\b| \d{2}|[.,;:!\n]|$)"
)
_SENDER = re.compile(
    r"\b(?:exp[ée]diteur|sender|absender|remitente|mittente|afzender|remetente|nadawca|avs[äa]ndare|afsender|avsender)(?: ?[:：]\s*|\n)"
    r"(?!destinataire|adresse|recipient|address|empf[äa]nger|destinatar|direcci|indirizzo|ontvanger)(\w[\w&'. -]{1,30}?)(?=[,;:!\n]|$)",
    _F,
)

_TRACK_TEXT = re.compile(
    r"suiv(?:re|i|ez)|track|o[ùu] est|sendung|verfolg|seguir|seguimiento|rastre|traccia|segui|volg|[śs]led|sp[åa]r|spor|d[óo]nde est|dov.[èe]|waar is|wo ist", _F
)
# "You can follow your shipment", for a mail that says nothing else of where the parcel is. Not "follow your order": it may not
# have left.
_FOLLOW = re.compile(
    r"\bsuiv(?:i|re|ez|s) (?:(?:de |du |d')?(?:l'(?:acheminement|exp[ée]dition|envoi|[ée]tat) (?:de |du |d')?)?)?(?:l'|(?:votre|ton|le|la) )?"
    r"(?:envoi|colis|exp[ée]dition|livraison|acheminement)\b|"
    r"\btrack(?:ing)? (?:(?:information |details )?(?:of |for |on )?(?:your |the )?)(?:shipment|parcel|package|delivery)\b|"
    r"\bfollow (?:your|the) (?:shipment|parcel|package|delivery)\b|\b(?:shipment|parcel|package|delivery) tracking\b|"
    r"\b(?:sendungs|paket)(?:ver|nachver)folgung|\b(?:sendung|paket|lieferung) (?:[\w:]+ ){0,4}(?:nach)?(?:zu)?verfolgen\b|"
    r"\bverfolge(?:n sie)? (?:ihre?|deine?|die|das) (?:sendung|paket|lieferung)\b|"
    r"\b(?:seguimiento de(?:l)?|(?:hacer )?seguir|sigue|siga|rastrea[r]?|rastree) (?:(?:tu|su|el|al?) )?(?:env[íi]o|paquete)\b|"
    r"\b(?:tracciamento|traccia(?:re)?|segui(?:re)?|monitora(?:re)?) (?:(?:del(?:la)?|la|il|tua|tuo|sua|suo) ){0,2}(?:spedizione|pacco|consegna)\b|"
    r"\b(?:volg|track|traceer) (?:hier )?(?:je|jouw|uw|de|het) (?:zending|pakket|pakje|levering)\b|"
    r"\b(?:zending|pakket|pakje) (?:\w+ ){0,3}volgen\b|"
    r"\b(?:seguimento|rastreamento|rastreio|acompanh(?:e|ar|a)|rastre(?:ie|ar)|seguir) (?:(?:d?[oa]|teu|tua|seu|sua) ){0,2}(?:envio|encomenda|pacote|entrega)\b|"
    r"\b[śs]led(?:zenie|zi[ćc]|[źz]) (?:(?:twoj|swoj)\w+ )?(?:przesy[łl]k|paczk)\w+|"
    r"\b(?:sp[åa]ra|sporing av|spor|f[öoø]lj?g?) (?:(?:din|ditt|dit|en|et) )?(?:f[öo]rs[äa]ndelse|paket|pakken?|forsendelsen?|sendingen?|leverans(?:en)?)\b",
    _F,
)
# In a mail without HTML, a link follows its own text: "6A12345678901 <https://...>".
_TEXT_OF_LINK = re.compile(r"(?<![\w-])([A-Z0-9]{8,35}) ?[<(\[] ?https?://")

# Tracking pages that shops share, often with the number in their address: AfterShip, Narvar, Sendcloud, parcelLab...
_SHARED_PAGE = re.compile(
    r"(?:^|\.)(?:aftership\.com|narvar\.com|sendcloud\.sc|shipping-portal\.com|delivery-status\.com|versand-status\.de|"
    r"shipstation\.com|17track\.net|parcelsapp\.com)$"
)
_TRACK_PATH = re.compile(r"track|suivi|trace|parcel|colis|sendung|seguimiento|numero|barcode|shipment|spedizion|tracci|zending|verfolg|rastre|sledz|sporing", _F)
# "Chronopost via La Boutique": a shop that writes in the name of its carrier.
_VIA = re.compile(rf"^{_CARRIER_NAMES.pattern} via (?=\w)", _F)
# Return conditions name carriers too: "ne peut pas être retourné normalement par la poste".
_ABOUT_RETURNS = re.compile(r"^.*\b(?:retour|return|r[üu]cksend|r[üu]ckgabe|retoure|devol|reso\b|resi\b|restitu|zwrot).*$", _F | re.M)


_FAMILY_NAMES = {carrier: name.upper() if len(name) < 5 else name.title() for name, carrier in NAMES.items() if carrier.endswith("*")}


def _named(text: str) -> set[str]:
    return {NAMES[name.lower()] for name in _CARRIER_NAMES.findall(text)}


def carrier_named(text: str, country: str = "") -> tuple[str | None, bool]:
    """The only carrier that a short text names in this country, and whether we know the name at all."""
    named = _named(text)
    return settle(named, country)[0], bool(named)


# --- Expected date ---

# In French, English, German, Spanish, Italian, Dutch, Portuguese, Polish, Swedish, Danish and Norwegian.
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "janvier janv january jan januar jänner enero ene gennaio gen januari janeiro stycznia",
            "février fevrier févr february feb februar febrero febbraio februari fevereiro lutego",
            "mars march mar märz marzo maart mrt março marca marts",
            "avril avr april apr abril abr aprile kwietnia",
            "mai may mayo maggio mag mei maio maja maj",
            "juin june jun juni junio giugno giu junho czerwca",
            "juillet juil july jul juli julio luglio lug julho lipca",
            "août aout august aug agosto ago augustus augusti sierpnia",
            "septembre september sept sep septiembre setiembre settembre setembro września",
            "octobre october oct oktober okt octubre ottobre ott outubro października",
            "novembre november nov noviembre novembro listopada",
            "décembre decembre déc december dec desember dezember dez diciembre dicembre dic dezembro grudnia",
        ),
        1,
    )
    for name in names.split()
}
_WEEKDAYS = {
    name: number
    for number, names in enumerate((
        "lundi monday montag lunes lunedì maandag segunda-feira poniedziałek måndag mandag",
        "mardi tuesday dienstag martes martedì dinsdag terça-feira wtorek tisdag tirsdag",
        "mercredi wednesday mittwoch miércoles mercoledì woensdag quarta-feira środa środę onsdag",
        "jeudi thursday donnerstag jueves giovedì donderdag quinta-feira czwartek torsdag",
        "vendredi friday freitag viernes venerdì vrijdag sexta-feira piątek fredag",
        "samedi saturday samstag sonnabend sábado sabato zaterdag sobota sobotę lördag lørdag",
        "dimanche sunday sonntag domingo domenica zondag niedziela niedzielę söndag søndag",
    ))
    for name in names.split()
}
_M = "|".join(sorted(_MONTHS, key=len, reverse=True))
# In English, 01/05 is a day of January or of May, depending on the country.
_ETA_ENGLISH = (
    r"(?:estimated|expected|scheduled) (?:delivery|arrival|to arrive)|expected by|arriving|arrives|"
    r"arrive(?! (?:le|entre|ce|demain|aujourd|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\b)|will arrive|"
    r"will be delivered|delivery (?:date|day|by|on)"
)
_ETA_CUE = re.compile(
    rf"\b(?:({_ETA_ENGLISH})|"
    r"livraison (?:est |a [ée]t[ée] )?(?:(?:re)?pr[ée]vue|estim[ée]e|re(?:programm|port)[ée]e)|date de livraison|arriv(?:e|era|ée pr[ée]vue)|sera livr[ée]e?|livr[ée]e? (?:le|entre)|"
    r"voraussichtliche (?:zustell|liefer)zeit|lieferung ca\b|(?:liefer|zustell)(?:termin|datum|tag|zeitraum)|(?:voraussichtliche|gesch[äa]tzte|erwartete|geplante)[rs]? (?:lieferung|zustellung|ankunft)|"
    r"(?:lieferung|zustellung|ankunft|kommt|trifft)(?=:| (?:voraussichtlich|am|bis|zwischen|heute|morgen|[üu]bermorgen)\b)|"
    r"(?:wird|werden)(?= [^!?\n]{0,60}(?:zugestellt|geliefert|ankommen|eintreffen))|"
    r"(?:entrega|llegada) (?:prevista|estimada)|fecha (?:prevista |estimada )?de (?:entrega|llegada)|llegar?[áa]?(?= (?:el|hoy|ma[ñn]ana|entre|pasado)\b)|"
    r"ser[áa] entregad[oa]|(?:se )?entregar[áa]|"
    r"consegna (?:prevista|stimata|entro)|data di consegna|arriv(?:a|er[àa]|o previsto)|sar[àa] consegnat[oa]|"
    r"(?:verwachte|geschatte) (?:bezorging|levering|bezorgdatum|leverdatum|aankomst)|(?:bezorg|lever)(?:datum|dag|moment)|"
    r"(?:wordt|worden)(?= [^!?\n]{0,60}(?:bezorgd|geleverd))|komt(?= (?:op|vandaag|morgen|tussen)\b)|"
    r"entrega (?:prevista|estimada)|data (?:prevista )?de entrega|previs[ãa]o de entrega|chega(?:r[áa])?(?= (?:a|em|hoje|amanh[ãa]|entre)\b)|"
    r"(?:przewidywan|planowan|szacowan)\w+ (?:data |termin )?(?:dostaw|dor[ęe]czeni)\w+|data dostawy|zostanie (?:dostarczon|dor[ęe]czon)\w|"
    r"(?:ber[äa]knad|f[öo]rv[äa]ntad) leverans|leveransdatum|(?:forventet|estimeret) (?:levering|leveringsdato)|leveringsdato"
    r")", _F,
)
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:er|st|nd|rd|th|\.|º|ª|°)? (?:de |of )?({_M})\b\.?,?(?: (?:de |del )?(\d{{4}}))?", _F)
_MONTH_DAY = re.compile(rf"\b({_M})\b\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}}))?", _F)
_WEEKDAY = re.compile(rf"\b({'|'.join(sorted(_WEEKDAYS, key=len, reverse=True))})\b", _F)
_ISO = re.compile(r"\b(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})\b")
_DOTS = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?(?!\d)")
_NUMERIC = re.compile(
    r"\b(?<![/-])(?:(\d{1,2})([/-])(\d{1,2})\2(\d{4}|\d{2})|(\d{2})/(\d{1,2})|(\d)/(\d{2}))(?![\d/-])"
)
_IN_DAYS = re.compile(
    r"\b(?:(apr[èe]s-demain|day after tomorrow|[üu]bermorgen|pasado ma[ñn]ana|dopodomani|overmorgen|depois de amanh[ãa]|pojutrze)|"
    r"(aujourd'hui|ce jour|today|tonight|heute|hoy|oggi|vandaag|hoje|dzisiaj|dzi[śs]|i ?dag)|"
    r"(demain|tomorrow|morgen|(?<!la )(?<!de )ma[ñn]ana|domani|amanh[ãa]|jutro|i ?morgon|i morgen)|"
    r"(?:sous|d'ici|within|innerhalb von|entro|binnen) (24|48|72) ?(?:h|heures|hours|stunden|ore|uur))\b", _F
)


def written_day(text: str) -> tuple[int, int, int, int | None] | None:
    """The first day written with the name of its month: where it is, then day, month and year if it is given."""
    if m := _DAY_MONTH.search(text):
        day, month, year = m[1], m[2], m[3]
    elif m := _MONTH_DAY.search(text):
        day, month, year = m[2], m[1], m[3]
    else:
        return None
    return m.start(), int(day), _MONTHS[month.lower()], int(year) if year else None


@dataclass(frozen=True)
class Candidate:
    """A possible number. `text` is what the engine must recognize: a number or a link."""

    text: str
    kind: str


@dataclass
class Mail:
    message_id: str
    sender: str
    display: str
    subject: str
    when: datetime | None
    text: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)
    schema: list[str] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    """The articles, in its schema.org data."""
    dated: bool = True
    """`when` is the day it was written. If not, "tomorrow" means nothing."""
    thread: str = ""
    """The number of its conversation, that only Gmail gives."""
    unread: str = ""
    """Why only its headers are known, for the list of the ignored mails."""
    pictures: list[str] = field(default_factory=list)
    """The addresses of its pictures. Nothing opens them, except the photo of the delivery."""
    attached: dict[str, bytes] = field(default_factory=dict)
    """The pictures that come with it, only those with the name of a photo of delivery."""


@dataclass
class Reading:
    """What a mail says."""

    stage: str | None
    carrier: str | None
    """The carrier that writes, or the only one the mail names."""
    family: tuple[str, ...]
    """The other identifiers it can have, for a brand with one company per country."""
    carrier_text: str
    """Its name in the mail."""
    from_carrier: bool
    shop: str
    order: str
    expected: date | None
    candidates: list[Candidate]
    track_url: str = ""
    order_url: str = ""
    article: str = ""
    """What was bought, at a shop whose mails give no order number: Vinted."""
    shop_links: list[tuple[str, str]] = field(default_factory=list)
    """The links of a shop that is sending something, with their words: one may lead to the number."""
    contents: str = ""
    """What is in the parcel, in the words of the shop. It never links two mails."""
    hours: tuple[time, time] | None = None
    """Between which hours it comes, on the day `expected`."""
    pickup: str = ""
    """Where to collect it, once it is there: the name of the pickup point, then its address."""
    photo: bytes | str = ""
    """The photo of the delivery, or its address."""


class _Html(HTMLParser):
    """The readable text, links and schema.org data of an HTML mail."""

    _BLOCKS = frozenset({"p", "div", "tr", "br", "li", "h1", "h2", "h3", "h4", "table", "ul"})
    _VOID_META = frozenset({"meta", "link"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.schema: list[str] = []
        self.items: list[str] = []
        self.pictures: list[str] = []
        self._skip = 0
        self._json = False
        self._href: str | None = None
        self._anchor: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        prop = values.get("itemprop", "").lower()
        if prop == "trackingnumber" and values.get("content"):
            self.schema.append(values["content"])
        elif prop == "trackingurl" and (url := values.get("href") or values.get("content")):
            self.schema.append(url)
        if tag == "script" and "ld+json" in values.get("type", ""):
            self._json = True
        elif tag in ("style", "script", "title"):
            self._skip += 1
        elif tag == "a":
            self._href, self._anchor = values.get("href"), []
        elif tag == "img" and values.get("src"):
            self.pictures.append(values["src"].strip())
        if tag in self._BLOCKS:
            self.parts.append("\n")
        elif tag == "td":
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._json:
            self._json = False
        elif tag in ("style", "script", "title"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a" and self._href:
            self.links.append((self._href.strip(), " ".join("".join(self._anchor).split())))
            self._href = None
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._json:
            self._read_json(data)
        elif not self._skip:
            self.parts.append(data)
            if self._href is not None:
                self._anchor.append(data)

    def _read_json(self, data: str) -> None:
        try:
            pending = [json.loads(data)]
        except ValueError:
            return
        while pending:
            node = pending.pop()
            if isinstance(node, list):
                pending.extend(node)
            elif isinstance(node, dict):
                for key, value in node.items():
                    if key in ("itemShipped", "orderedItem", "itemOffered"):
                        things = value if isinstance(value, list) else [value]
                        names = (t.get("name") for t in things if isinstance(t, dict))
                        self.items += [" ".join(unescape(n).split()) for n in names if isinstance(n, str) and n.strip()]
                    if key in ("trackingNumber", "trackingUrl") and isinstance(value, str) and value:
                        self.schema.append(value)
                    elif isinstance(value, (dict, list)):
                        pending.append(value)


def _clean(text: str) -> str:
    text = re.sub("[\u200b-\u200f\u2060\ufeff\u00ad\u034f]", "", text).replace("’", "'").replace("\u00a0", " ")
    text = re.sub(r"[ \t\r\f\v\u2007\u202f]+", " ", text)
    return re.sub(r" ?\n[ \n]*", "\n", text).strip()


def _header(message: Message, name: str) -> str:
    try:
        return " ".join(str(message[name] or "").split())
    except Exception:  # noqa: BLE001  a malformed header must not stop the reading
        return ""


def _file_name(part: Message) -> str:
    try:
        return part.get_filename() or ""
    except Exception:  # noqa: BLE001  the same
        return ""


# "Hide My Email" of Apple: orders_at_mail_shop_com_1a2b3c_4d5e6f@privaterelay.appleid.com.
_RELAY = re.compile(r"^(.+)_at_([a-z0-9_-]+)_[a-z0-9]+_[a-z0-9]+@privaterelay\.appleid\.com$")


def _real_sender(address: str) -> str:
    """Who writes, behind the address that Apple puts instead."""
    relay = _RELAY.match(address) if len(address) <= MAX_ADDRESS else None
    return f"{relay[1]}@{relay[2].replace('_', '.')}" if relay else address


def open_mail(raw: bytes) -> Mail:
    """A mail as the server gives it, or its headers only."""
    message = message_from_bytes(raw, policy=policy.default)
    display, address = parseaddr(_header(message, "From"))
    try:
        when = parsedate_to_datetime(_header(message, "Date"))
    except (TypeError, ValueError):
        when = None
    mail = Mail(
        _header(message, "Message-ID"), _real_sender(address.lower()), display, _header(message, "Subject")[:MAX_SUBJECT].replace("’", "'"), when
    )
    plain, html = "", ""
    for part in message.walk():
        kind = part.get_content_type()
        if kind.startswith("image/") and (name := photo_name(_header(part, "Content-ID"), _file_name(part))):
            content = part.get_payload(decode=True)
            if isinstance(content, bytes):
                mail.attached[name] = content
            continue
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        if kind not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        try:
            text = payload.decode(part.get_content_charset() or "utf-8")
        except (LookupError, ValueError):  # also a charset that Python knows, and cannot read
            text = payload.decode("utf-8", "replace")
        if kind == "text/plain":
            plain += text + "\n"
        else:
            html += text
    if html:
        reader = _Html()
        reader.feed(html)
        reader.close()
        mail.links, mail.schema, mail.items, mail.pictures = reader.links, reader.schema, reader.items, reader.pictures
        mail.text = _clean("".join(reader.parts))[:MAX_TEXT]
    if len(mail.text) < 40 and plain:
        mail.text = _clean(plain)[:MAX_TEXT]
    if plain:
        known = {url for url, _ in mail.links}
        mail.links += [(u, "") for u in re.findall(r"https?://[^\s<>\")\]]+", plain[:MAX_TEXT]) if u not in known]
    del mail.links[MAX_LINKS:]
    return _inside(mail)


# How mail programs mark a mail passed on, in the languages of the mails: "Fwd: ", "TR : ", "WG: "...
_FORWARD = re.compile(r"^(?:(?:fwd?|tr|wg|rv|i|enc|doorst|vb|vs|pd|re[ée]nv|inoltro|weitergeleitet) ?: ?)+", _F)
# The headers that they copy above it.
_HEADERS = {
    "from": r"from|de|von|da|van|od|fr[åa]n|fra|exp[ée]diteur|absender|mittente|remitente|afzender|remetente|nadawca|avs[äa]ndare|afsender|avsender",
    "subject": r"subject|objet|sujet|betreff|asunto|oggetto|onderwerp|assunto|temat|[äa]mne|emne",
    "date": r"date|sent|envoy[ée](?: le)?|datum|gesendet(?: am)?|fecha|enviad[oa](?: el| em)?|data|inviato|verzonden|wys[łl]ano|skickat|dato|sendt",
    "to": r"to|cc|[àa]|pour|destinataires?|an|kopie|para|a|per|aan|do|dw|till?|kopia|kopi|reply-to|r[ée]pondre [àa]|antwort an",
}
_COPIED = re.compile(r"^[> *]*(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _HEADERS.items()) + r")[ *]*[:：][ *]*(?P<value>.*)$", _F)
_ADDRESS = re.compile(r"[\w.+%=-]+@[\w-]+(?:\.[\w-]+)+")


def _copied_headers(lines: list[str]) -> tuple[int, dict[str, str]]:
    """The headers of the mail inside, and the line where its text starts. Only with who wrote it and its subject."""
    index = 0
    while index < len(lines):
        found: dict[str, str] = {}
        while index < len(lines) and (header := _COPIED.match(lines[index])):
            name = next(k for k in _HEADERS if header[k])
            if name in found and name != "to":
                break  # those of another mail, passed on before
            found[name] = header["value"].strip()
            index += 1
        if found.get("from") and "subject" in found:
            return index, found
        index += not found
    return 0, {}


def _inside(mail: Mail) -> Mail:
    """The mail that someone passed on, in place of theirs: its shop, not their name."""
    for _ in range(3):  # it can be passed on again
        if not (prefix := _FORWARD.match(mail.subject)):
            break
        lines = mail.text.split("\n")
        start, headers = _copied_headers(lines)
        if not headers:
            # All we know is who passed it on, which says nothing of the shop. Without its text, it is not read yet.
            mail.subject = mail.subject[prefix.end():]
            mail.dated = False
            if mail.text:
                mail.sender = mail.display = ""
            break
        author = headers["from"]
        address = _ADDRESS.search(author)
        mail.sender = _real_sender(address[0].lower()) if address else ""
        mail.display = re.sub(r"\s*[<(\[]?(?:mailto:)?$", "", author[: address.start()] if address else author).strip(" \"'*")
        mail.subject = headers["subject"][:MAX_SUBJECT] or mail.subject[prefix.end():]
        mail.text = re.sub(r"^(?:> ?)+", "", "\n".join(lines[start:]), flags=re.M).strip()
        _written_on(mail, headers.get("date", ""))
    return mail


def _written_on(mail: Mail, text: str) -> None:
    """Take the day of the mail inside, if it is sure: programs write it in many ways."""
    mail.dated = False
    if mail.when is None:
        return
    iso, day = _ISO.search(text), written_day(text)
    try:
        if iso:
            written = date(int(iso[1]), int(iso[2]), int(iso[3]))
        elif day and day[3]:
            written = date(day[3], day[2], day[1])
        else:
            return
    except ValueError:
        return
    days = (mail.when.date() - written).days
    if days < -1:
        return  # nobody passes on a mail that is not written yet
    mail.dated = True
    if days > 0:
        mail.when = mail.when.replace(year=written.year, month=written.month, day=written.day, hour=12, minute=0, second=0)


# "[owner/repository] ...": GitHub and others, about software. This one has "parcel" in its name.
_REPOSITORY = re.compile(r"(re: ?)?\[[\w.-]+/[\w.-]+\]", re.I)


_ABOUT_SHIPPING = re.compile(r"shipment|shipping|dispatch|versand|exp[ée]dition|env[ií]o|spedizione|verzend|order-update", _F)


# "Order update for A blue dress": all that follows the first preposition is the title.
_ARTICLE_FOR = re.compile(r"^.*?\b(?:pour|for|f[üu]r|para|per|voor|dla|f[öo]r|til|pro|pentru|za) (.{2,150})$", _F)
# "Your receipt for the order « A blue dress »".
_ARTICLE_RECEIPT = re.compile(
    r"^.*?\b(?:re[çc]u|receipt)\b.*?\b(?:commande|order|purchase)\b[\s:]*[\"«“„']?\s*(.{2,150}?)\s*[\"»”“']?$", _F
)
# In the mails of Vinted Go: the title, then the price on the next line.
_ARTICLE_PRICED = re.compile(r"^(.{2,150})\n(?:[^\d\s]{1,3} ?)?\d{1,6}[.,]\d\d(?: ?[^\d\s]{1,3})?$", re.M)


def _article(mail: Mail) -> str:
    """The title of the article, as its seller wrote it."""
    if known_shop(mail.sender) != "Vinted":
        return ""
    if "vinted go" in mail.display.lower():
        found = _ARTICLE_PRICED.search(mail.text)
    else:
        found = _ARTICLE_RECEIPT.match(mail.subject) or _ARTICLE_FOR.match(mail.subject)
    return found[1].strip() if found else ""


# 'Shipped: "USB cable..." and 2 more items', 'Your order of "USB cable..." has been dispatched', in every language of Amazon.
_QUOTED = re.compile(r"[\"«“„] ?([^\"«»“”„]{2,150}?) ?[\"»“”]")
# "Delivery update: USB cable...": only a title is cut.
_CUT = re.compile(r"[:：] ?([^:：]{3,150}(?:\.{3}|…))$")
# "ORDER DELIVERED: USB cable", at eBay.
_AFTER_COLON = re.compile(r"^[^:]{4,60}: (.{5,150})$")


def _contents(mail: Mail) -> str:
    """What is in the parcel, as the shop writes it."""
    shop = known_shop(mail.sender)
    if carrier_of(mail.sender) or shop == "Vinted":
        return ""  # a carrier does not know, and Vinted has its own reading
    if mail.items:
        return join(mail.items)
    if shop == "Amazon" and (found := _QUOTED.search(mail.subject) or _CUT.search(mail.subject)):
        return found[1]
    listed = items_in(mail.text, shop == "AliExpress")
    if shop == "eBay" and (found := _AFTER_COLON.match(mail.subject)) and SUBJECT_WORDS.search(mail.subject.split(":")[0]):
        # Often cut, but surely the article: the mail only has to say the rest.
        return listed if listed.startswith(found[1].rstrip(".… ")) else found[1]
    return listed


# A pickup point, as the title of a block or in a sentence. In a block, its name and its address follow, one per line.
_POINT = (
    r"(?:point relais|relais pickup|point pickup|point de retrait|relais colis|locker|consigne|"
    r"pick-?up (?:point|location|shop)|collection (?:point|location)|parcel ?shop|parcel locker|access point|"
    r"abhol(?:ort|station|stelle|punkt|filiale)|paket-?shop|packstation|"
    r"(?:punto|oficina) de recogida|punto pack|punto di (?:ritiro|consegna)|"
    r"(?:afhaal|ophaal)(?:punt|locatie)|pakketpunt|ponto de (?:recolha|levantamento|retirada)|punkt odbioru|paczkomat|"
    r"utl[äa]mningsst[äa]lle|udleveringssted|hentested)"
)
_POINT_TITLE = re.compile(rf"^(?:[^\W\d]+(?:'\s?|\s)){{0,3}}{_POINT} ?®? ?:?$", _F)
_POINT_SENTENCE = re.compile(
    rf"\b(?:dans|au|[àa]) (?:votre |ton |le )?{_POINT} ?®? ([^\n]{{2,120}}? \d{{5}} [^\W\d][^.,;!?\n]{{1,40}})", _F
)
# The line with the city ends an address: a postcode is what tells it from any other text.
_CITY = re.compile(
    r"(?:^|[ ,])(?:[A-Z]{1,2}-)?(?:\d{4,5}|\d{4} ?[A-Z]{2}|\d{2}-\d{3}|\d{4}-\d{3}|\d{3} \d{2}) [^\W\d][^\d:]{1,50}$|"
    r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}$|\b[A-Z]{2},? \d{5}(?:-\d{4})?$"
)


def _pickup(mail: Mail) -> str:
    """Where the parcel waits. Only with a whole address: the words around it say too many other things."""
    lines = mail.text.split("\n")
    for index, title in enumerate(lines):
        if len(title) > 60 or not _POINT_TITLE.match(title.strip()):
            continue
        block: list[str] = []
        for line in lines[index + 1:index + 6]:
            if len(line) > 90 or line.endswith((":", "?", "!")) or "@" in line or "://" in line:
                break
            block.append(line.strip(" ,"))
            if _CITY.search(block[-1]):
                return ", ".join(b for b in block if b)[:200]
    if found := _POINT_SENTENCE.search(mail.text):
        return found[1].replace(" - ", ", ", 1).lstrip(" -:,").strip()[:200]
    return ""


def _without(text: str, article: str) -> str:
    """Its seller can write anything there: "Fast delivery", "Back to the Future"."""
    return text.replace(article, " ") if article else text


def worth_opening(mail: Mail) -> bool:
    """From sender and subject only: can this mail be about a parcel?"""
    article = _article(mail)
    subject = _without(mail.subject, article)
    if _REPOSITORY.match(subject):
        return False
    if _CANCELLED_SUBJECT.search(subject) and not carrier_of(mail.sender):
        return True
    if _IGNORE_SUBJECT.search(subject):
        return False
    if article or carrier_of(mail.sender) or SUBJECT_WORDS.search(subject):
        return True
    # Only the name of the article in the subject, but sent from shipment-tracking@amazon.de.
    return bool(known_shop(mail.sender) and _ABOUT_SHIPPING.search(mail.sender.rsplit("@", 1)[0]))


def why_ignored(mail: Mail) -> str:
    """Why `read_mail` makes nothing of this mail, for the list of the ignored mails."""
    if mail.unread:
        return mail.unread
    article = _article(mail)
    subject = _without(mail.subject, article)
    if not worth_opening(mail):
        return "subject_excluded" if _REPOSITORY.match(subject) or _IGNORE_SUBJECT.search(subject) else "subject_unknown"
    if not article and not carrier_of(mail.sender) and (_MEALS.search(mail.sender) or _collected(mail)):
        return "groceries_or_meal"
    return "no_shipment"


def _stage(mail: Mail) -> str | None:
    """The subject first, as it says the essential. Then the start of the text."""
    article = _article(mail)
    subject = _without(mail.subject, article)
    ordered = _ORDERED.search(subject) and not _MOVES.search(subject)
    subject = re.sub(r"^\W+", "", subject)  # an emoji
    if _SENDING.search(subject) and not carrier_of(mail.sender):
        whole = f"{mail.subject}\n{mail.text}"
        # Without anything to follow, the text may say that a message "was sent".
        return SHIPPED if known_shop(mail.sender) or _orders(whole) or _labelled(_CALL.sub(" ", mail.text)) or _linked(mail) else None
    for text in (subject,) if ordered else (subject, _without(mail.text[:1500], article)):
        words = _NOT_YET.sub(" ", _THIS_MAIL.sub(" ", _STEPS.sub(" ", text)))
        for stage, pattern in _STAGES:
            if pattern.search(words):
                return stage
        if text is subject and (known_shop(mail.sender) or carrier_of(mail.sender)) and _MOVING.search(text):
            return SHIPPED
    if not ordered and not carrier_of(mail.sender) and not _LABEL_TO_PRINT.search(f"{mail.subject}\n{mail.text}"):
        # It gives a tracking number without a word that we know: the parcel exists.
        if known_shop(mail.sender) and _subject_number(mail):
            return SHIPPED
        # From any other shop, only if the mail is there to follow the parcel.
        if (known_shop(mail.sender) or _FOLLOW.search(_NOT_YET.sub(" ", subject))) and _labelled(_CALL.sub(" ", mail.text)):
            return SHIPPED
        if _linked(mail):
            return SHIPPED
    return None


def _collected(mail: Mail) -> bool:
    """Groceries that wait at the shop: nothing is sent."""
    text = f"{mail.subject}\n{mail.text}"
    if _SENT_TOO.search(text):
        return False
    drive = _DRIVE_SUBJECT.search(mail.subject) or (_DRIVE.search(mail.text) and _DRIVE_SLOT.search(text))
    return bool(drive or (_COLLECTED.search(text) and _GROCERIES.search(text)))


def _order_stage(mail: Mail, stage: str | None, orders: list[str]) -> str | None:
    """The stage in the mail of a shop, which can also be about an order that has not left: confirmed, or cancelled.

    Such an order counts only with what the next mails can be linked to, or it would stay beside its own parcel.
    """
    article = _article(mail)
    linked = bool(orders or article)
    subject, text = _without(mail.subject, article), _without(mail.text[:600], article)
    if _CANCELLED_SUBJECT.search(subject) or (stage is None and _CANCELLED_TEXT.search(text)):
        return CANCELLED if linked else None
    if stage:
        return stage
    if not linked or _ORDER_TO_SEND.search(subject) or _DOWNLOAD.search(f"{subject} {mail.text}"):
        return None
    if _HANDED_SOON.search(subject) and _labelled(_CALL.sub(" ", mail.text)) and not _LABEL_TO_PRINT.search(f"{mail.subject}\n{mail.text}"):
        return ORDERED
    # "Order: 123" starts the subject of a confirmation, but the text of any mail.
    if not _ORDERED.search(subject) and not _ORDERED.search(f"x {text}"):
        return None
    # A ticket or a subscription is not delivered.
    return ORDERED if article or known_shop(mail.sender) or _TO_DELIVER.search(mail.text) else None


def _subject_number(mail: Mail) -> str:
    """The number of the parcel, when the subject of a shop is about it."""
    found = _SUBJECT_NUMBER.search(mail.subject)
    return found[1].upper() if found and _has_digits(found[1], 6) else ""


def _orders_in_links(mail: Mail) -> list[str]:
    """The order, if the links to the tracking all give the same one. A parcel can hold several."""
    found = {o for url, _ in mail.links for ids in _ORDERS_IN_LINK.findall(unquote(url)) for o in ids.split(",") if o}
    return list(found) if len(found) == 1 else []


def _orders(text: str, brand: str = "") -> list[str]:
    """Order numbers, the first one being the most likely. `brand`: the shop's name, sometimes glued to the number."""
    found = _AMAZON_ORDER.findall(text)
    for value in _ORDER.findall(text):
        value = _NEXT_CELL.sub("", value).strip("-_/")
        if brand and value.lower().startswith(brand) and value[len(brand):].isdigit():
            value = value[len(brand):]
        # Few digits: only a code in capitals, or any word would do.
        enough = _has_digits(value) or (_has_digits(value, 1) and re.fullmatch(r"[A-Z0-9]{8,20}", value))
        if enough and 5 <= len(value) <= 40 and not _DATE.fullmatch(value):
            found.append(value)
    return list(dict.fromkeys(o.upper() for o in found))


def _has_digits(value: str, least: int = 4) -> bool:
    return sum(c.isdigit() for c in value) >= least


def _labelled(text: str) -> list[str]:
    """Numbers written after "tracking number", including in groups separated by spaces."""
    found: list[str] = []
    for label in _LABEL.finditer(text):
        after = _AFTER_LABEL.match(text, label.end())
        if not after:
            continue
        groups: list[str] = []
        for group in after[1].split():
            ended = group.endswith(".")
            group = group.strip(".-")
            if not group or not re.fullmatch(r"[A-Z0-9.\-]+", group) or (len(group) > 1 and group.isalpha() and groups):
                break
            groups.append(re.sub(r"[.\-]", "", group))
            if ended:
                break
        joined = "".join(groups)
        for value in (joined, groups[0] if groups else ""):
            if 7 <= len(value) <= 35 and _has_digits(value) and not _PHONE.match(value):
                found.append(value)
    return list(dict.fromkeys(found))


def _linked(mail: Mail) -> list[str]:
    """Numbers to click on, right after "you can follow your shipment here"."""
    labels = [re.sub(r"[ .-]", "", label) for url, label in mail.links if url.startswith("http") and len(label) <= 45]
    found = []
    for value in dict.fromkeys(labels + _TEXT_OF_LINK.findall(mail.text)):
        if not re.fullmatch(r"[A-Z0-9]{8,35}", value) or not _has_digits(value, 6) or _PHONE.match(value):
            continue
        shown = re.search(r"(?<![\w-])" + "[ .-]?".join(value) + r"(?![\w-])", mail.text)
        if shown and _FOLLOW.search(_NOT_YET.sub(" ", mail.text[max(0, shown.start() - 200) : shown.start()])):
            found.append(value)
    # The number of the order, of the customer or of an article can be a link too.
    whole = f"{mail.subject}\n{mail.text}"
    others = {re.sub(r"[-_/]", "", o) for o in _orders(whole, brand_of(mail.sender))}
    others |= {n.upper() for n in _CUSTOMER.findall(whole) + _ITEM.findall(whole)}
    return [value for value in found if value not in others]


def _near(day: int, month: int, year: int | None, sent: date) -> date | None:
    """This day, if it can be the delivery of a mail written on `sent`."""
    number = sent.year if year is None else year + (2000 if year < 100 else 0)
    try:
        result = date(number, month, day)
        if year is None and result < sent - timedelta(days=60):
            result = date(number + 1, month, day)
    except ValueError:
        return None
    return result if -2 <= (result - sent).days <= 90 else None


def _in_digits(zone: str, sent: date, month_first: bool | None) -> tuple[int, date | None] | None:
    """The first day written with digits only. None for the day if it can be read in two ways."""
    if m := _ISO.search(zone):
        return m.start(), _near(int(m[3]), int(m[2]), int(m[1]), sent)
    if m := _DOTS.search(zone):
        return m.start(), _near(int(m[1]), int(m[2]), int(m[3]) if m[3] else None, sent)
    if not (m := _NUMERIC.search(zone)):
        return None
    first, second = int(m[1] or m[5] or m[7]), int(m[3] or m[6] or m[8])
    year = int(m[4]) if m[4] else None
    read = {
        _near(second, first, year, sent) if month else _near(first, second, year, sent)
        for month in ((True, False) if month_first is None else (month_first,))
    } - {None}
    return m.start(), read.pop() if len(read) == 1 else None


# "Between 12:05 and 14:05", "entre 12h05 et 14h05", "von 12 bis 14 Uhr", "2 - 4 pm", in every language of the mails.
_HOUR = r"(\d{1,2})(?: ?([:h.]) ?(\d{2})(?!\d)| ?(h)\b)? ?([ap]\.? ?m\b\.?)?"
_WINDOW = re.compile(
    rf"(?<![\d.:/-])(kl\.? ?)?{_HOUR}(?: ?uhr| uur)? ?(?:-|–|—|\b(?:à|a|et|to|and|until|till?|bis|und|y|al?|hasta|e|alle|tot|en|às|do|i|och|og)\b)"
    rf" ?(?:(?:las?|les?|l'|as|às|kl\.?) ?)?{_HOUR}( ?uhr| uur| ?hrs?\b)?(?! ?[\d€$£%/]|[.:]\d)", _F
)
# The hours after these words are those of a shop, a pickup point or a phone line.
_OPENING = re.compile(
    r"\b(?:ouvert|horaires? d|open|opening|ge[öo]ffnet|[öo]ffnungszeit|abiert|apertura|apert[oi]|aberto|hor[áa]rio|godziny|otwart|[öo]ppet|[åa]b(?:en|ningst)|"
    r"t[ée]l[ée]?|phone|appel|call|anruf|contact|kontakt|service client|customer|kundenservice|support)", _F
)
_SENTENCE_END = re.compile(rf"[!?]|(?<=[^\W\d]{{4}})\.(?=\s)|(?<=\d)\.(?= [A-ZÀ-Ý])(?! (?i:{_M})\b)")


def _hour(value: tuple[str | None, ...], other: tuple[str | None, ...]) -> time | None:
    hour, minute, half = int(value[0] or 0), int(value[2] or 0), (value[4] or other[4] or "").lower()
    if half and not 1 <= hour <= 12:
        return None
    if half:
        hour = hour % 12 + (12 if half.startswith("p") else 0)
    return time(hour, minute) if hour < 24 and minute < 60 else None


def _window(zone: str) -> tuple[time, time] | None:
    """The hours that a sentence gives. Two bare numbers are days, or anything else."""
    for found in _WINDOW.finditer(zone):
        before = zone[: found.start()]
        if _SENTENCE_END.search(before) or _OPENING.search(before):
            return None
        first, last = found.groups()[1:6], found.groups()[6:11]
        dots = "." in (first[1], last[1])
        said = found[1] or found[12] or first[4] or last[4]
        if not said and (dots or not (first[1] or first[3] or last[1] or last[3])):
            continue
        start, end = _hour(first, last), _hour(last, first)
        if start and end and not first[4] and last[4] and start >= end:
            start = _hour((*first[:4], "am"), last)  # "10 - 2 pm"
        if start and end and start < end:
            return start, end
    return None


def hours_in(text: str, day: date, sent: date, country: str = "", known: bool = True) -> tuple[time, time] | None:
    """The hours of the delivery, in a sentence that announces it for this very day."""
    for start, end, told in _announced(text, sent, country, known):
        if told == day and (hours := _window(text[start : end + 90])):
            return hours
    return None


def expected_in(text: str, sent: date, country: str = "", known: bool = True) -> date | None:
    """The delivery day that a text written on `sent` announces."""
    return next((day for _, _, day in _announced(text, sent, country, known)), None)


def _announced(text: str, sent: date, country: str, known: bool) -> Iterator[tuple[int, int, date]]:
    """Each announce of a delivery: where its first words start and end, and its day.

    `country` tells how it writes 01/05. `known`: it is the one of the sender, not only the one of the reader.
    """
    american = country == "US"
    for cue in _ETA_CUE.finditer(text):
        zone = text[cue.start() : cue.end() + 60]
        # Canada writes both. A reader outside America can get the mail of an American shop.
        unsure = country in ("", "CA") or not (american or known) if cue[1] else american
        found: list[tuple[int, date | None]] = []
        if m := _IN_DAYS.search(zone):
            found.append((m.start(), sent + timedelta(days=int(m[4]) // 24 if m[4] else 2 if m[1] else 0 if m[2] else 1)))
        if day := written_day(zone):
            found.append((day[0], _near(*day[1:], sent)))
        if digits := _in_digits(zone, sent, None if unsure else american):
            found.append(digits)
        if not found and (m := _WEEKDAY.search(zone)):
            found.append((0, sent + timedelta(days=(_WEEKDAYS[m[1].lower()] - sent.weekday()) % 7)))
        if found and (result := min(found, key=lambda f: f[0])[1]):
            yield cue.start(), cue.end(), result


# Where Amazon follows a parcel, and where it sells an article, also behind a link that counts clicks.
_AMAZON_TRACKING = re.compile(r"/progress-tracker/[^#]*[?&]shipmentId=\w", re.I)
_AMAZON_ARTICLE = re.compile(r"\bamazon\.[a-z.]{2,6}/(?:[^?#]*/)?(?:dp|gp/product|gp/aw/d)/\w", re.I)


def _speaks_of_tracking(url: str, label: str, contents: str) -> bool:
    """Whether the words of a link offer to follow the parcel. The name of an article can hold them too: "GPS Tracker"."""
    if not _TRACK_TEXT.search(label) or _AMAZON_ARTICLE.search(unquote(url)):
        return False
    label, first = (text.casefold().rstrip(".… ") for text in (label, contents))
    return not (first and label.startswith(first)) and not (len(label) >= 10 and label in first)


def _amazon_page(mail: Mail) -> str:
    """The link to Amazon's own page of the parcel, whatever its words say."""
    for url, _ in mail.links:
        try:
            if url.startswith("https://") and len(url) <= 2000 and urlsplit(url).hostname and _AMAZON_TRACKING.search(unquote(url)):
                return url
        except ValueError:
            continue  # not an address
    return ""


def _is_carrier_link(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return bool(host and carrier_at(host))


def _shop_links(mail: Mail) -> list[tuple[str, str]]:
    """The links that are not a carrier's, the shared tracking pages first, then those that speak of tracking."""
    found: dict[str, str] = {}
    contents = _contents(mail)
    for url, label in mail.links:
        try:
            if url.startswith(("https://", "http://")) and len(url) <= 2000 and not _is_carrier_link(url):
                found[url] = found.get(url) or label[:200]
        except ValueError:
            continue
    return sorted(
        found.items(), key=lambda link: 0 if is_shared_page(link[0]) else 1 if _speaks_of_tracking(*link, contents) else 2
    )[:60]


def is_shared_page(url: str) -> bool:
    return bool(_SHARED_PAGE.search((urlsplit(url).hostname or "").lower()))


def _order_url(mail: Mail, order: str) -> str:
    """The page of the order at the shop, if the mail leads to it."""
    named = ""
    for url, label in mail.links:
        if not url.startswith("https://") or len(url) > 2000 or _NOT_THE_ORDER.search(label):
            continue
        address = unquote(url)
        address = address[max(address.rfind("https://"), 0):]  # behind a link that counts clicks
        path = address.split("?", 1)[0]
        if _NOT_THE_ORDER.search(path):
            continue
        if order and (label.strip("#").upper() == order or (order in address.upper() and _ORDER_PATH.search(path))):
            return url
        if not named and _ORDER_TEXT.match(label):
            named = url
    if not named and _AMAZON_ORDER.fullmatch(order) and known_shop(mail.sender) == "Amazon":
        # Amazon's mails only link to the tracking. This is where its site shows an order.
        domain = mail.sender.rsplit("@", 1)[-1]
        if (start := domain.find("amazon.")) >= 0:
            return f"https://www.{domain[start:]}/your-orders/order-details?orderID={order}"
    return named


def _candidates(mail: Mail, whole: str, orders: list[str], from_carrier: bool) -> tuple[list[Candidate], str]:
    """What may be a tracking number, the surest first, and the link that the mail gives to follow the parcel."""
    numbers = _CALL.sub(" ", whole)
    compact_orders = {re.sub(r"[-_/]", "", o) for o in orders}
    other_numbers = compact_orders | {n.upper() for n in _CUSTOMER.findall(whole) + _ITEM.findall(whole)}
    linked = [] if from_carrier else _linked(mail)
    candidates = [Candidate(v.strip(), LINK if v.startswith("http") else SCHEMA) for v in mail.schema[:6]]
    track_url, contents = _amazon_page(mail) if known_shop(mail.sender) == "Amazon" else "", _contents(mail)
    for url, label in mail.links:
        if not url.startswith("http") or len(url) > 2000:
            continue
        try:
            carrier_link = _is_carrier_link(url)
        except ValueError:
            continue
        tracks = _speaks_of_tracking(url, label, contents) or re.sub(r"[ .-]", "", label) in linked
        if tracks and not track_url:
            track_url = url
        if carrier_link and (tracks or _TRACK_PATH.search(url)):
            candidates.append(Candidate(url, LINK))
    if not from_carrier and (number := _subject_number(mail)) and number not in other_numbers:
        candidates.append(Candidate(number, LABEL))
    candidates += [Candidate(v, LABEL) for v in _labelled(numbers) if v not in compact_orders]
    candidates += [Candidate(v, LABEL) for v in linked]
    if from_carrier:
        grouped = (m.replace(" ", "") for m in _IN_GROUPS.findall(numbers))
        candidates += [Candidate(v, PATTERN) for v in grouped if 10 <= len(v) <= 30 and not _PHONE.match(v)]
    known = {c.text for c in candidates}
    for value in _TOKEN.findall(numbers):
        if value not in known and value not in other_numbers and _has_digits(value, 6) and not _PHONE.match(value):
            candidates.append(Candidate(value, PATTERN))
            known.add(value)
    return list(dict.fromkeys(candidates))[:24], track_url


def _carrier_told(mail: Mail, whole: str, theirs: str, country: str) -> tuple[str | None, tuple[str, ...], str]:
    """The carrier that a shop names, those of the same brand, and the name as it is written."""
    via = _VIA.match(mail.display)
    about = via[1] if via else _ABOUT_RETURNS.sub("", _without(whole, _article(mail)))
    if known_shop(mail.sender) == "Vinted" and "vinted go" in mail.display.lower():
        about = mail.display  # its carrier, which writes from the same address
    # From abroad, the parcel can be with the company of either country.
    carrier, family = settle(_named(about), "" if theirs and country and theirs != country else theirs or country)
    return carrier, family, name[0] if family and (name := _CARRIER_NAMES.search(about)) else ""


def _sender_in(whole: str) -> str:
    """The shop that the mail of a carrier names."""
    senders = (by[1].strip() for pattern in (_SENT_BY, _SENDER) for by in pattern.finditer(whole))
    return listed_name(next((s for s in senders if not _CARRIER_NAMES.fullmatch(s) and not _has_digits(s)), ""))


def read_mail(mail: Mail, country: str = "") -> Reading | None:
    """Read a mail. Returns None if it is not about a parcel on its way to us.

    `country` is where the parcels arrive. DPD, for example, is another company in each country.
    """
    if not worth_opening(mail):
        return None
    whole = f"{mail.subject}\n{mail.text}"
    sender_carrier = carrier_of(mail.sender)
    stage = _stage(mail)
    orders = _orders(whole, brand_of(mail.sender)) or ([] if sender_carrier else _orders_in_links(mail))
    if not sender_carrier:
        if not _article(mail) and (_MEALS.search(mail.sender) or _collected(mail)):
            return None  # not even a new day for an order
        stage = _order_stage(mail, stage, orders)
        if stage is None and not orders:
            return None

    theirs = country_of(domain_of(mail.sender))
    if sender_carrier:
        carrier, family = settle({sender_carrier}, theirs or country)
        text, shop = _FAMILY_NAMES.get(sender_carrier, ""), _sender_in(whole)
    else:
        carrier, family, text = _carrier_told(mail, whole, theirs, country)
        shop = shop_name(mail.sender, _VIA.sub("", mail.display))
    sent = mail.when.date() if mail.when else date.today()
    expected = expected_in(whole[:6000], sent, theirs or country, bool(theirs)) if mail.dated else None
    hours = hours_in(whole[:6000], expected, sent, theirs or country, bool(theirs)) if expected else None
    if stage is None and not sender_carrier and not expected:
        return None  # otherwise, a new day for an order that we may know
    candidates, track_url = _candidates(mail, whole, orders, bool(sender_carrier))
    return Reading(
        stage=stage,
        carrier=carrier,
        family=family,
        carrier_text="" if carrier else text,
        from_carrier=bool(sender_carrier),
        shop=shop,
        order=orders[0] if orders else "",
        expected=expected,
        hours=hours,
        candidates=[] if stage in (ORDERED, CANCELLED) or (stage is None and not sender_carrier) else candidates,
        track_url=track_url,
        order_url="" if sender_carrier else _order_url(mail, orders[0] if orders else ""),
        shop_links=_shop_links(mail) if not sender_carrier and stage in (SHIPPED, OUT, READY) else [],
        article=_article(mail),
        contents=_contents(mail),
        pickup=_pickup(mail) if stage == READY else "",
        photo=photo_in(mail.sender, mail.attached, mail.pictures) if stage == DELIVERED else "",
    )


__all__ = ["Candidate", "Mail", "Reading", "is_shared_page", "known_shop", "open_mail", "read_mail", "why_ignored", "worth_opening"]
