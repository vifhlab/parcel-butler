// Parcel Butler card. Anything from a mail or a carrier is set with textContent, never as HTML.

const TEXT = {
  fr: {
    title: "Mes colis", add: "Ajouter un colis", number: "Numéro ou lien de suivi", name: "Nom (facultatif)",
    ok: "Ajouter", edit: "Modifier", cancel: "Annuler", givenName: "Nom", carrier: "Transporteur", save: "Valider", none: "Aucun colis en cours", start: "Ajouter une boîte mail pour que les colis arrivent ici tout seuls. Le bouton + permet aussi d'en ajouter un à la main.", rereading: "Relecture des mails en cours. Elle peut prendre quelques minutes.", addMailbox: "Ajouter une boîte mail", missing: "Intégration Parcel Butler introuvable",
    complete: "À compléter", active: "En cours", delivered: "Livrés récemment", today: "aujourd'hui", yesterday: "hier", tomorrow: "demain", expected: "Prévu",
    openMail: "Ouvrir le mail", openOrder: "Voir la commande",
    open: "Suivre sur le site", done: "Marquer livré", remove: "Enlever de la liste", sure: "Confirmer ?", refresh: "Actualiser",
    pickup: "Point de retrait", until: "Dernier jour",
    order: "Commande", tracking: "Numéro de suivi", mail: "Mail", noEvents: "Pas encore de détail du transporteur", collected: "Retiré",
    by: "Livré par", charges: "Taxes et frais", toPay: "à payer", paid: "payé", pay: "Payer les taxes",
    hours: "Horaires", closed: "fermé", note: "Précision",
    signature: "Signature demandée à la livraison", returning: "Retour à l'expéditeur en cours",
    stops: ["Prochain arrêt du livreur", "1 arrêt avant la livraison", "{n} arrêts avant la livraison"], photo: "Photo de la livraison",
    action: {
      duties: "Taxes ou frais à payer pour recevoir le colis",
      tax_id: "Le transporteur demande un numéro fiscal",
      documents: "Le transporteur demande des documents",
      address: "Le transporteur signale un problème d'adresse",
      appointment: "Rendez-vous de livraison à prendre",
    },
    needs: {
      number: "Expédié, mais le mail ne donne pas de numéro", carrier: "Quel transporteur ?",
      postcode: "Le transporteur demande le code postal", phoneDigits: "Le transporteur demande la fin du numéro de téléphone",
      houseNumber: "Le transporteur demande le numéro de rue", trackingUrl: "Coller le lien de suivi",
      trackingUrlAdmin: "Un administrateur doit coller le lien de suivi",
    },
    hint: {
      number: "Numéro ou lien de suivi", carrier: "Nom du transporteur", postcode: "Code postal",
      phoneDigits: "Derniers chiffres", houseNumber: "Numéro de rue", trackingUrl: "https://…",
    },
    apps: {
      engine: "L'application Parcel Engine n'est pas installée : aucun colis ne peut être suivi.",
      browser: "Des colis attendent l'application Parcel Browser, qui n'est pas installée : leur transporteur l'exige.",
      install: "Installer",
    },
    errors: {
      browser_needed: "Ce transporteur demande l'application Parcel Browser, qui n'est pas installée",
      not_found: "Pas encore connu du transporteur", carrier_unavailable: "Transporteur injoignable, nouvel essai prévu",
      invalid_number: "Numéro refusé par ce transporteur",
    },
    stage: {
      pending: "En attente", ordered: "Commandé", registered: "Annoncé", shipped: "Expédié", accepted: "Pris en charge",
      in_transit: "En route", customs: "En douane", exception: "Incident", failed_attempt: "Passage manqué",
      out_for_delivery: "En livraison", ready_for_pickup: "À retirer", delivered: "Livré", returned: "Renvoyé",
    },
    form: { title: "Titre", show_delivered: "Montrer les colis livrés", show_add: "Montrer le bouton d'ajout" },
  },
  en: {
    title: "My parcels", add: "Add a parcel", number: "Tracking number or link", name: "Name (optional)",
    ok: "Add", edit: "Edit", cancel: "Cancel", givenName: "Name", carrier: "Carrier", save: "Save", none: "No parcel on its way", start: "Add a mailbox, and your parcels will show here by themselves. You can also add one by hand with the + button.", rereading: "Reading mails again. This can take a few minutes.", addMailbox: "Add a mailbox", missing: "Parcel Butler integration not found",
    complete: "To complete", active: "In progress", delivered: "Recently delivered", today: "today", yesterday: "yesterday", tomorrow: "tomorrow", expected: "Expected",
    openMail: "Open the mail", openOrder: "View the order",
    open: "Track on website", done: "Mark delivered", remove: "Remove", sure: "Confirm?", refresh: "Refresh",
    pickup: "Pickup point", until: "Last day",
    order: "Order", tracking: "Tracking number", mail: "Mail", noEvents: "No details from the carrier yet", collected: "Collected",
    by: "Delivered by", charges: "Duties and fees", toPay: "to pay", paid: "paid", pay: "Pay the duties",
    hours: "Opening hours", closed: "closed", note: "Details",
    signature: "Signature required on delivery", returning: "On its way back to the sender",
    stops: ["You are the next stop", "1 stop before you", "{n} stops before you"], photo: "Photo of the delivery",
    action: {
      duties: "Duties or fees to pay to get the parcel",
      tax_id: "The carrier asks for your tax number",
      documents: "The carrier asks for documents",
      address: "The carrier reports a problem with the address",
      appointment: "Delivery appointment to book",
    },
    needs: {
      number: "Shipped, but the mail has no tracking number", carrier: "Which carrier?",
      postcode: "The carrier asks for your postcode", phoneDigits: "The carrier asks for the end of your phone number",
      houseNumber: "The carrier asks for your house number", trackingUrl: "Paste the tracking link",
      trackingUrlAdmin: "An administrator has to paste the tracking link",
    },
    hint: {
      number: "Tracking number or link", carrier: "Carrier name", postcode: "Postcode",
      phoneDigits: "Last digits", houseNumber: "House number", trackingUrl: "https://…",
    },
    apps: {
      engine: "The Parcel Engine app is not installed: no parcel can be tracked.",
      browser: "Some parcels wait for the Parcel Browser app, which is not installed: their carrier requires it.",
      install: "Install",
    },
    errors: {
      browser_needed: "This carrier requires the Parcel Browser app, which is not installed",
      not_found: "Not known by the carrier yet", carrier_unavailable: "Carrier unreachable, will retry",
      invalid_number: "Number refused by this carrier",
    },
    stage: {
      pending: "Pending", ordered: "Ordered", registered: "Announced", shipped: "Shipped", accepted: "Accepted",
      in_transit: "On its way", customs: "In customs", exception: "Problem", failed_attempt: "Delivery missed",
      out_for_delivery: "Out for delivery", ready_for_pickup: "Ready for pickup", delivered: "Delivered", returned: "Returned",
    },
    form: { title: "Title", show_delivered: "Show delivered parcels", show_add: "Show the add button" },
  },
  de: {
    title: "Meine Pakete", add: "Paket hinzufügen", number: "Sendungsnummer oder Link", name: "Name (optional)",
    ok: "Hinzufügen", edit: "Bearbeiten", cancel: "Abbrechen", givenName: "Name", carrier: "Paketdienst", save: "Speichern", none: "Kein Paket unterwegs", start: "Ein Postfach hinzufügen, dann erscheinen die Pakete hier von selbst. Mit der Schaltfläche + lässt sich auch eines von Hand hinzufügen.", rereading: "Die E-Mails werden erneut gelesen. Das kann einige Minuten dauern.", addMailbox: "Postfach hinzufügen", missing: "Integration Parcel Butler nicht gefunden",
    complete: "Zu ergänzen", active: "Unterwegs", delivered: "Kürzlich zugestellt", today: "heute", yesterday: "gestern", tomorrow: "morgen", expected: "Erwartet",
    openMail: "E-Mail öffnen", openOrder: "Bestellung ansehen",
    open: "Auf der Website verfolgen", done: "Als zugestellt markieren", remove: "Entfernen", sure: "Bestätigen?", refresh: "Aktualisieren",
    pickup: "Abholort", until: "Letzter Tag",
    order: "Bestellung", tracking: "Sendungsnummer", mail: "E-Mail", noEvents: "Noch keine Angaben vom Paketdienst", collected: "Abgeholt",
    by: "Zugestellt durch", charges: "Zoll und Gebühren", toPay: "zu zahlen", paid: "bezahlt", pay: "Zoll bezahlen",
    hours: "Öffnungszeiten", closed: "geschlossen", note: "Hinweis",
    signature: "Unterschrift bei Zustellung nötig", returning: "Auf dem Rückweg zum Absender",
    stops: ["Nächster Stopp des Zustellers", "Noch 1 Stopp bis zur Zustellung", "Noch {n} Stopps bis zur Zustellung"], photo: "Foto der Zustellung",
    action: {
      duties: "Zoll oder Gebühren zu zahlen, um das Paket zu erhalten",
      tax_id: "Der Paketdienst fragt nach der Steuernummer",
      documents: "Der Paketdienst fragt nach Unterlagen",
      address: "Der Paketdienst meldet ein Problem mit der Adresse",
      appointment: "Zustelltermin zu vereinbaren",
    },
    needs: {
      number: "Versandt, aber die E-Mail enthält keine Sendungsnummer", carrier: "Welcher Paketdienst?",
      postcode: "Der Paketdienst fragt nach der Postleitzahl", phoneDigits: "Der Paketdienst fragt nach dem Ende der Telefonnummer",
      houseNumber: "Der Paketdienst fragt nach der Hausnummer", trackingUrl: "Tracking-Link einfügen",
      trackingUrlAdmin: "Ein Administrator muss den Tracking-Link einfügen",
    },
    hint: {
      number: "Sendungsnummer oder Link", carrier: "Name des Paketdienstes", postcode: "Postleitzahl",
      phoneDigits: "Letzte Ziffern", houseNumber: "Hausnummer", trackingUrl: "https://…",
    },
    apps: {
      engine: "Die App Parcel Engine ist nicht installiert: Kein Paket kann verfolgt werden.",
      browser: "Einige Pakete warten auf die App Parcel Browser, die nicht installiert ist: Ihr Paketdienst verlangt sie.",
      install: "Installieren",
    },
    errors: {
      browser_needed: "Dieser Paketdienst verlangt die App Parcel Browser, die nicht installiert ist",
      not_found: "Dem Paketdienst noch nicht bekannt", carrier_unavailable: "Paketdienst nicht erreichbar, neuer Versuch folgt",
      invalid_number: "Nummer von diesem Paketdienst abgelehnt",
    },
    stage: {
      pending: "Ausstehend", ordered: "Bestellt", registered: "Angekündigt", shipped: "Versandt", accepted: "Angenommen",
      in_transit: "Unterwegs", customs: "Beim Zoll", exception: "Problem", failed_attempt: "Zustellung verpasst",
      out_for_delivery: "In Zustellung", ready_for_pickup: "Abholbereit", delivered: "Zugestellt", returned: "Zurückgesandt",
    },
    form: { title: "Titel", show_delivered: "Zugestellte Pakete anzeigen", show_add: "Schaltfläche zum Hinzufügen anzeigen" },
  },
  es: {
    title: "Mis paquetes", add: "Añadir un paquete", number: "Número o enlace de seguimiento", name: "Nombre (opcional)",
    ok: "Añadir", edit: "Modificar", cancel: "Cancelar", givenName: "Nombre", carrier: "Transportista", save: "Guardar", none: "Ningún paquete en camino", start: "Añadir un buzón para que los paquetes aparezcan aquí solos. El botón + permite también añadir uno a mano.", rereading: "Relectura de los correos en curso. Puede tardar unos minutos.", addMailbox: "Añadir un buzón", missing: "No se encuentra la integración Parcel Butler",
    complete: "Por completar", active: "En curso", delivered: "Entregados recientemente", today: "hoy", yesterday: "ayer", tomorrow: "mañana", expected: "Previsto",
    openMail: "Abrir el correo", openOrder: "Ver el pedido",
    open: "Seguir en la web", done: "Marcar como entregado", remove: "Quitar", sure: "¿Confirmar?", refresh: "Actualizar",
    pickup: "Punto de recogida", until: "Último día",
    order: "Pedido", tracking: "Número de seguimiento", mail: "Correo", noEvents: "El transportista aún no da detalles", collected: "Recogido",
    by: "Entregado por", charges: "Impuestos y gastos", toPay: "por pagar", paid: "pagado", pay: "Pagar los impuestos",
    hours: "Horario", closed: "cerrado", note: "Detalle",
    signature: "Se pide una firma en la entrega", returning: "En camino de vuelta al remitente",
    stops: ["Próxima parada del repartidor", "1 parada antes de la entrega", "{n} paradas antes de la entrega"], photo: "Foto de la entrega",
    action: {
      duties: "Impuestos o gastos por pagar para recibir el paquete",
      tax_id: "El transportista pide un número fiscal",
      documents: "El transportista pide documentos",
      address: "El transportista indica un problema con la dirección",
      appointment: "Hay que concertar la entrega",
    },
    needs: {
      number: "Enviado, pero el correo no indica ningún número", carrier: "¿Qué transportista?",
      postcode: "El transportista pide el código postal", phoneDigits: "El transportista pide el final del número de teléfono",
      houseNumber: "El transportista pide el número de la calle", trackingUrl: "Pegar el enlace de seguimiento",
      trackingUrlAdmin: "Un administrador debe pegar el enlace de seguimiento",
    },
    hint: {
      number: "Número o enlace de seguimiento", carrier: "Nombre del transportista", postcode: "Código postal",
      phoneDigits: "Últimas cifras", houseNumber: "Número de la calle", trackingUrl: "https://…",
    },
    apps: {
      engine: "La aplicación Parcel Engine no está instalada: no se puede seguir ningún paquete.",
      browser: "Algunos paquetes esperan la aplicación Parcel Browser, que no está instalada: su transportista la exige.",
      install: "Instalar",
    },
    errors: {
      browser_needed: "Este transportista exige la aplicación Parcel Browser, que no está instalada",
      not_found: "El transportista aún no lo conoce", carrier_unavailable: "Transportista no disponible, se volverá a intentar",
      invalid_number: "Número rechazado por este transportista",
    },
    stage: {
      pending: "Pendiente", ordered: "Pedido", registered: "Anunciado", shipped: "Enviado", accepted: "Admitido",
      in_transit: "En camino", customs: "En aduanas", exception: "Incidencia", failed_attempt: "Entrega fallida",
      out_for_delivery: "En reparto", ready_for_pickup: "Listo para recoger", delivered: "Entregado", returned: "Devuelto",
    },
    form: { title: "Título", show_delivered: "Mostrar los paquetes entregados", show_add: "Mostrar el botón de añadir" },
  },
  it: {
    title: "I miei pacchi", add: "Aggiungi un pacco", number: "Numero o link di tracciamento", name: "Nome (facoltativo)",
    ok: "Aggiungi", edit: "Modifica", cancel: "Annulla", givenName: "Nome", carrier: "Corriere", save: "Salva", none: "Nessun pacco in arrivo", start: "Aggiungere una casella per far comparire qui i pacchi da soli. Il pulsante + permette anche di aggiungerne uno a mano.", rereading: "Rilettura delle email in corso. Può richiedere qualche minuto.", addMailbox: "Aggiungi una casella", missing: "Integrazione Parcel Butler non trovata",
    complete: "Da completare", active: "In corso", delivered: "Consegnati di recente", today: "oggi", yesterday: "ieri", tomorrow: "domani", expected: "Previsto",
    openMail: "Apri l'email", openOrder: "Vedi l'ordine",
    open: "Traccia sul sito", done: "Segna come consegnato", remove: "Rimuovi", sure: "Confermi?", refresh: "Aggiorna",
    pickup: "Punto di ritiro", until: "Ultimo giorno",
    order: "Ordine", tracking: "Numero di tracciamento", mail: "Email", noEvents: "Ancora nessun dettaglio dal corriere", collected: "Ritirato",
    by: "Consegnato da", charges: "Dazi e spese", toPay: "da pagare", paid: "pagato", pay: "Paga i dazi",
    hours: "Orari", closed: "chiuso", note: "Dettaglio",
    signature: "Firma richiesta alla consegna", returning: "In viaggio di ritorno al mittente",
    stops: ["Prossima fermata del corriere", "1 fermata prima della consegna", "{n} fermate prima della consegna"], photo: "Foto della consegna",
    action: {
      duties: "Dazi o spese da pagare per ricevere il pacco",
      tax_id: "Il corriere chiede un codice fiscale",
      documents: "Il corriere chiede dei documenti",
      address: "Il corriere segnala un problema con l'indirizzo",
      appointment: "Consegna da concordare",
    },
    needs: {
      number: "Spedito, ma l'email non indica il numero", carrier: "Quale corriere?",
      postcode: "Il corriere chiede il codice postale", phoneDigits: "Il corriere chiede le ultime cifre del numero di telefono",
      houseNumber: "Il corriere chiede il numero civico", trackingUrl: "Incollare il link di tracciamento",
      trackingUrlAdmin: "Un amministratore deve incollare il link di tracciamento",
    },
    hint: {
      number: "Numero o link di tracciamento", carrier: "Nome del corriere", postcode: "Codice postale",
      phoneDigits: "Ultime cifre", houseNumber: "Numero civico", trackingUrl: "https://…",
    },
    apps: {
      engine: "L'app Parcel Engine non è installata: nessun pacco può essere seguito.",
      browser: "Alcuni pacchi aspettano l'app Parcel Browser, che non è installata: il loro corriere la richiede.",
      install: "Installa",
    },
    errors: {
      browser_needed: "Questo corriere richiede l'app Parcel Browser, che non è installata",
      not_found: "Non ancora noto al corriere", carrier_unavailable: "Corriere non raggiungibile, nuovo tentativo previsto",
      invalid_number: "Numero rifiutato da questo corriere",
    },
    stage: {
      pending: "In attesa", ordered: "Ordinato", registered: "Annunciato", shipped: "Spedito", accepted: "Preso in carico",
      in_transit: "In viaggio", customs: "In dogana", exception: "Problema", failed_attempt: "Consegna mancata",
      out_for_delivery: "In consegna", ready_for_pickup: "Pronto per il ritiro", delivered: "Consegnato", returned: "Restituito",
    },
    form: { title: "Titolo", show_delivered: "Mostra i pacchi consegnati", show_add: "Mostra il pulsante per aggiungere" },
  },
};

const SENSORS = ["in_progress", "delivered", "problems"];

const ICONS = {
  ordered: "mdi:cart-check", pending: "mdi:package-variant-closed", registered: "mdi:package-variant-closed", shipped: "mdi:package-variant-closed",
  accepted: "mdi:package-variant-closed", in_transit: "mdi:truck", customs: "mdi:passport", exception: "mdi:alert",
  failed_attempt: "mdi:home-alert", out_for_delivery: "mdi:truck-delivery", ready_for_pickup: "mdi:store-marker",
  delivered: "mdi:package-variant-closed-check", returned: "mdi:keyboard-return",
};
const STEP = {
  registered: 1, shipped: 1, accepted: 1, in_transit: 2, customs: 2, exception: 2, failed_attempt: 3, out_for_delivery: 3,
  ready_for_pickup: 3, delivered: 4, returned: 4,
};
const BAD = new Set(["exception", "failed_attempt", "returned"]);
// How much the stage stands out: filled when there is something to do or to expect today, tinted otherwise.
const TONE = {
  in_transit: "moving", customs: "moving", out_for_delivery: "now", ready_for_pickup: "now", delivered: "done",
  exception: "alert", failed_attempt: "alert", returned: "alert",
};
const FIELD = {
  number: "number", carrier: "carrier", postcode: "postcode", phoneDigits: "phone_digits", houseNumber: "house_number",
  trackingUrl: "tracking_url",
};

const CSS = `
  ha-card:not(:defined) { display: block; border-radius: 12px; border: 1px solid var(--divider-color);
                          background: var(--ha-card-background, var(--card-background-color)); color: var(--primary-text-color); }
  .head { display: flex; align-items: center; padding: 16px 8px 4px 16px; }
  .head h2 { flex: 1; margin: 0; font-size: var(--ha-card-header-font-size, 22px); font-weight: 400; }
  button { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; }
  button:focus-visible, input:focus-visible, a:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .icon { width: 44px; height: 44px; border-radius: 50%; color: var(--secondary-text-color); }
  .icon:disabled ha-icon { animation: turn 1s linear infinite; }
  @keyframes turn { to { transform: rotate(360deg); } }
  /* A little of the color of the text, to be readable on a dark card and on a light one. */
  .body { --wrong: color-mix(in srgb, var(--error-color) 80%, var(--primary-text-color)); padding: 0 16px 16px; }
  h3 { margin: 16px 0 4px; font-size: 14px; font-weight: 500; color: var(--secondary-text-color); }
  .parcel { --accent: var(--primary-color); margin-top: 8px; border: 1px solid var(--divider-color); border-radius: 12px; overflow: hidden; }
  .parcel.bad { --accent: var(--error-color); }
  .parcel.open { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); margin: 12px 0; }
  .row { display: grid; grid-template-columns: 24px minmax(0, 1fr) auto 20px; column-gap: 12px; align-items: start; width: 100%;
         padding: 12px; text-align: start; }
  .row:focus-visible { outline-offset: -3px; border-radius: 12px; }
  .open .row { background: color-mix(in srgb, var(--accent) 10%, transparent); }
  .row ha-icon { color: var(--state-icon-color, var(--primary-color)); }
  .bad .row ha-icon { color: var(--error-color); }
  /* The icons, the name and the stage are centered on one line, whatever the number of lines below. */
  .row > ha-icon { margin-top: 1px; }
  .row .chevron { --mdc-icon-size: 20px; margin-top: 3px; color: var(--secondary-text-color); transition: transform .15s; }
  .bad .row .chevron { color: var(--secondary-text-color); }
  .open .chevron { transform: rotate(180deg); }
  @media (prefers-reduced-motion: reduce) { .row .chevron { transition: none; } .icon:disabled ha-icon { animation: none; opacity: .5; } }
  .name { font-weight: 500; line-height: 20px; margin: 3px 0; }
  .name, .what { overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
  .open .name, .open .what { -webkit-line-clamp: none; }
  .sub { color: var(--secondary-text-color); font-size: 13px; overflow-wrap: anywhere; }
  .sub.what { color: inherit; }
  .sub.near { color: inherit; font-weight: 600; }
  .photo { display: block; max-width: 100%; max-height: 320px; margin: 0 0 12px; border-radius: 8px; }
  .sub.asked { color: var(--wrong); font-weight: 500; }
  .stage { --tone: var(--secondary-text-color); box-sizing: border-box; max-width: 140px; padding: 3px 10px; border-radius: 13px;
           background: color-mix(in srgb, var(--tone) 28%, transparent); font-weight: 600; font-size: 13px; line-height: 20px; text-align: center; }
  .stage.moving { --tone: var(--primary-color); }
  .stage.done { --tone: var(--success-color, #43a047); }
  .stage.now { background: var(--primary-color); color: var(--text-primary-color); }
  /* Some themes keep white text on a light primary color: take black there. */
  @supports (color: oklch(from red l c h)) {
    .stage.now { color: oklch(from var(--primary-color) clamp(0, (0.65 - l) * 1000, 1) 0 0); }
  }
  .stage.alert { background: color-mix(in srgb, var(--error-color) 85%, black); color: white; }
  .news { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 12px; }
  .news > :nth-child(2) { margin-inline-start: auto; text-align: end; }
  .news > .sub:empty { display: none; }
  .where { display: flex; gap: 4px; margin-bottom: 2px; font-size: 14px; overflow-wrap: anywhere; }
  .row .where ha-icon { --mdc-icon-size: 18px; flex: none; color: inherit; }
  .day { display: inline-flex; align-items: center; gap: 4px; font-size: 14px; }
  .day b { font-weight: 600; }
  .row .day ha-icon { --mdc-icon-size: 18px; color: inherit; }
  .under { grid-column: 2 / -1; }
  .bar { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; margin: 8px 0 4px; }
  .bar i { height: 4px; border-radius: 2px; background: var(--divider-color); }
  .bar i.on { background: var(--accent); }
  .ask { padding: 0 12px 12px 48px; }
  .open .ask { padding-top: 4px; }
  .more { padding: 12px; border-top: 1px solid var(--divider-color); }
  dl { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 12px; margin: 0 0 12px; font-size: 13px; }
  dt { color: var(--secondary-text-color); }
  dd { margin: 0; overflow-wrap: anywhere; white-space: pre-line; }
  ol { list-style: none; margin: 0 0 12px; padding: 0; }
  li { position: relative; padding: 0 0 10px 20px; font-size: 13px; }
  li::before { content: ""; position: absolute; left: 3px; top: 5px; width: 8px; height: 8px; border-radius: 50%; background: var(--divider-color); }
  li:first-child::before { background: var(--accent); }
  li:not(:last-child)::after { content: ""; position: absolute; left: 6px; top: 16px; bottom: -3px; width: 2px; background: var(--divider-color); }
  li:last-child { padding-bottom: 0; }
  li span { display: block; color: var(--secondary-text-color); font-size: 12px; }
  .edit { padding: 12px; margin: 12px 0 0; border: 1px solid var(--divider-color); border-radius: 8px; }
  .edit label { flex: 1 1 100%; display: grid; gap: 4px; font-size: 13px; color: var(--secondary-text-color); }
  .actions, form, .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; align-items: center; }
  .add input:first-child { flex-basis: 260px; }
  .btn { min-height: 40px; box-sizing: border-box; padding: 0 14px; border-radius: 20px; color: var(--primary-color);
         border: 1px solid var(--divider-color); display: inline-flex; align-items: center; text-decoration: none; font-size: 14px; }
  .btn.main-btn { background: var(--primary-color); color: var(--text-primary-color); border-color: transparent; }
  .manage { margin: 8px -10px 0; gap: 0 4px; }
  .manage .btn { padding: 0 10px; gap: 6px; border-color: transparent; color: var(--secondary-text-color); }
  .manage ha-icon { --mdc-icon-size: 18px; }
  .btn.warn, .manage .btn.warn { color: var(--wrong); }
  .btn:disabled { opacity: .5; }
  input { font: inherit; font-size: 16px; min-height: 40px; box-sizing: border-box; flex: 1 1 160px; min-width: 0; padding: 0 12px;
          border-radius: 8px; border: 1px solid var(--divider-color); color: var(--primary-text-color);
          background: var(--input-fill-color, var(--secondary-background-color)); }
  .error { flex: 1 1 100%; color: var(--wrong); font-size: 13px; }
  .empty { padding: 16px 0 8px; color: var(--secondary-text-color); }
  .start { margin: 0 0 12px; }
  .reading { display: flex; align-items: center; gap: 12px; margin: 8px 0; color: var(--secondary-text-color); }
  .reading ha-icon { flex: none; animation: turn 2s linear infinite; }
  @keyframes turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .reading ha-icon { animation: none; } }
  .missing { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 8px 0; padding: 12px; border: 1px solid var(--error-color); border-radius: 12px; }
  .missing ha-icon { flex: none; color: var(--error-color); }
  .missing span { flex: 1 1 200px; }
  /* The room that the card itself has, whatever the screen: half a column of a dashboard, a phone, a whole page. */
  ha-card { container-type: inline-size; }
  @container (max-width: 330px) {
    /* The stage under the name, which needs the whole line. */
    .row { grid-template-columns: 24px minmax(0, 1fr) 20px; }
    .stage { grid-area: 2 / 2; justify-self: start; max-width: 100%; margin-bottom: 4px; }
    .chevron { grid-area: 1 / 3; }
    .news { justify-content: flex-start; }
    .news > :nth-child(2) { margin-inline-start: 0; text-align: start; }
    .day { align-items: flex-start; }
  }
  @container (max-width: 260px) {
    .head { padding-inline-start: 12px; }
    .head h2 { font-size: 18px; }
    .body { padding: 0 8px 8px; }
    .row { padding: 8px; column-gap: 8px; }
    .name { -webkit-line-clamp: 3; }
    .stage { grid-column: 1 / -1; }
    .under { grid-column: 1 / -1; }
    .open .ask, .ask, .more, .edit { padding: 8px; }
    .manage { margin-inline: 0; }
    dl { grid-template-columns: minmax(0, 1fr); gap: 0; }
    dd { margin-bottom: 6px; }
  }
  @container (min-width: 860px) {
    .list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 12px; align-items: start; }
    .list > :not(.parcel) { grid-column: 1 / -1; justify-self: start; }
    .parcel.open { margin: 8px 0 0; }
  }
  @media (pointer: coarse) { .btn, input { min-height: 44px; } }
  [hidden] { display: none !important; }
`;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "text") node.textContent = value;
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.filter(Boolean));
  return node;
}

class ParcelButlerCard extends HTMLElement {
  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    const text = TEXT[(document.documentElement.lang || "en").slice(0, 2)] || TEXT.en;
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "show_delivered", default: true, selector: { boolean: {} } },
        { name: "show_add", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) => text.form[field.name],
    };
  }

  setConfig(config) {
    this._config = { show_delivered: true, show_add: true, ...config };
    this._shown = null;
    if (this._hass) this._update();
  }

  getCardSize() {
    return 4;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  set hass(hass) {
    // Home Assistant gives this at every change of any entity: only ours matter.
    const before = this._hass, day = new Date().toDateString();
    const newDay = day !== this._today;
    this._hass = hass;
    this._today = day;
    if (before && !newDay && !this._concerned(before)) return;
    this._t = TEXT[(hass.locale?.language || hass.language || "en").slice(0, 2)] || TEXT.en;
    this._update();
  }

  /** Did anything that the card shows change since? */
  _concerned(before) {
    const { entities, states, user, locale, language } = this._hass;
    return entities !== before.entities || user !== before.user || locale !== before.locale || language !== before.language
      || SENSORS.some((key) => states[this._ids[key]] !== before.states[this._ids[key]]);
  }

  /** Our sensors by key, looked for again only when the entities change. */
  _sensor(key) {
    const { entities, states } = this._hass;
    if (this._idsOf !== entities) {
      this._idsOf = entities;
      const ours = Object.keys(entities).filter((e) => entities[e].platform === "parcel_butler");
      this._ids = Object.fromEntries(SENSORS.map((name) => [name, ours.find((e) => entities[e].translation_key === name)]));
    }
    return this._ids[key] && states[this._ids[key]];
  }

  /** Is there a mailbox or an account to find the parcels? */
  _sources() {
    return Object.values(this._hass.entities).some((e) => e.platform === "parcel_butler"
      && ["mailbox", "reread", "shop", "read_account"].includes(e.translation_key));
  }

  _update() {
    const told = SENSORS.map((key) => this._sensor(key)?.attributes.parcels);
    this._askLinks(JSON.stringify(told));
    const lists = told.map((list) => list?.map((p) => ({ ...p, ...this._links?.[p.id] })));
    const { missing_apps: missing = [], rereading } = this._sensor("in_progress")?.attributes || {};
    const now = JSON.stringify([lists, missing, this._hass.user?.is_admin, this._sources(), this._hass.locale?.language, new Date().toDateString()]);
    if (this._built !== this._t) this._build(); // the first time, or in another language
    this._reading.hidden = !rereading;
    if (now === this._shown) return;
    // Never wipe what is being typed: the list updates afterwards.
    const active = this.shadowRoot.activeElement;
    if (this._shown && active?.tagName === "INPUT" && this._list.contains(active) && (active.value || this._edit?.form.contains(active))) {
      active.addEventListener("blur", () => setTimeout(() => this._update(), 300), { once: true });
      return;
    }
    this._shown = now;
    this._warn(missing);
    this._fill(...lists);
  }

  /** What the mails give, such as the link to the order: not in the states, so asked again when the parcels change. */
  _askLinks(about) {
    if (about === this._linksOf) return;
    this._linksOf = about;
    this._hass.callWS({ type: "parcel_butler/links" }).then((links) => {
      this._links = links;
      this._update();
    }).catch(() => setTimeout(() => {
      this._linksOf = undefined;
      if (this.isConnected) this._update();
    }, 30000));
  }

  _build() {
    const t = this._built = this._t;
    if (this.shadowRoot) this.shadowRoot.replaceChildren();
    else this.attachShadow({ mode: "open" });
    this._list = el("div", { class: "list" });
    this._missing = el("div");
    this._reading = el("div", { class: "reading", role: "status", hidden: true }, el("ha-icon", { icon: "mdi:sync" }), el("span", { text: t.rereading }));
    this._edit = null;
    this._carriers = el("datalist", { id: "carriers" });
    this._error = el("div", { class: "error", role: "alert", hidden: true });
    const number = el("input", { placeholder: t.number, "aria-label": t.number, autocomplete: "off", required: true });
    const name = el("input", { placeholder: t.name, "aria-label": t.name, autocomplete: "off" });
    const form = el(
      "form",
      {
        class: "add", hidden: true,
        onsubmit: async (event) => {
          event.preventDefault();
          const data = { number: number.value, ...(name.value.trim() && { name: name.value }) };
          if (await this._call("add_parcel", data, form)) {
            form.reset();
            form.hidden = true;
            this._add.setAttribute("aria-expanded", "false");
          }
        },
      },
      number,
      name,
      el("button", { class: "btn main-btn", type: "submit", text: t.ok }),
    );
    this._title = el("h2");
    const button = (icon, label, action) =>
      el("button", { class: "icon", type: "button", title: label, "aria-label": label, onclick: action }, el("ha-icon", { icon }));
    this._add = button("mdi:plus", t.add, () => {
      form.hidden = !form.hidden;
      this._add.setAttribute("aria-expanded", String(!form.hidden));
      if (!form.hidden) number.focus();
    });
    this._add.setAttribute("aria-expanded", "false");
    const refresh = button("mdi:refresh", t.refresh, () => this._call("refresh", {}, refresh));
    this.shadowRoot.append(
      el("style", { text: CSS }),
      el(
        "ha-card", {},
        el("div", { class: "head" }, this._title, this._add, refresh),
        el("div", { class: "body" }, this._missing, this._reading, form, this._error, this._list, this._carriers),
      ),
    );
  }

  async _call(service, data, busy) {
    const buttons = busy.matches("button") ? [busy] : [...busy.querySelectorAll("button")];
    buttons.forEach((b) => (b.disabled = true));
    this._error.hidden = true;
    // Beside what was pressed: at the top of a long list, nobody would see it.
    const place = busy.closest("form, .chips, .actions");
    if (place) place.append(this._error);
    else this._list.before(this._error);
    try {
      await this._hass.callService("parcel_butler", service, data, undefined, false);
      return true;
    } catch (err) {
      this._error.textContent = await this._message(err);
      this._error.hidden = false;
      return false;
    } finally {
      buttons.forEach((b) => (b.disabled = false));
    }
  }

  /** The error message in the user's language. */
  async _message(err) {
    if (err.translation_key) {
      const localize = await this._hass.loadBackendTranslation?.("exceptions", err.translation_domain);
      const text = localize?.(
        `component.${err.translation_domain}.exceptions.${err.translation_key}.message`, err.translation_placeholders,
      );
      if (text) return text;
    }
    return err.message || String(err);
  }

  _fill(active, delivered, problems) {
    const t = this._t;
    this._open ||= new Set();
    this._title.textContent = this._config.title || t.title;
    this._add.hidden = !this._config.show_add;
    if (!active) {
      this._list.replaceChildren(el("div", { class: "empty", text: t.missing }));
      return;
    }
    const todo = active.filter((p) => p.needs);
    // A returned parcel is no longer in progress, nor delivered: it must not vanish for all that.
    const rest = [...active.filter((p) => !p.needs), ...(problems || []).filter((p) => p.stage === "returned")];
    const done = this._config.show_delivered ? delivered || [] : [];
    const section = (title, parcels) =>
      parcels.length ? [title && el("h3", { text: title }), ...parcels.map((p) => this._parcel(p))] : [];
    this._list.replaceChildren(
      ...[
        ...section(t.complete, todo),
        ...section(todo.length ? t.active : "", rest),
        !todo.length && !rest.length && el("div", { class: "empty", text: t.none }),
        ...(!todo.length && !rest.length && !this._sources() ? this._start() : []),
        ...section(t.delivered, done),
      ].filter(Boolean),
    );
  }

  /** The apps that are needed and not installed. Only an administrator can install them. */
  _warn(missing) {
    const t = this._t.apps;
    this._missing.replaceChildren(...missing.map(({ app, url }) => el(
      "div", { class: "missing", role: "alert" },
      el("ha-icon", { icon: "mdi:alert-outline" }),
      el("span", { text: t[app] }),
      this._hass.user?.is_admin && el("a", { class: "btn main-btn", href: url, target: "_blank", rel: "noreferrer", text: t.install }),
    )));
  }

  /** Just installed: nothing comes by itself yet. Only an administrator can add a mailbox. */
  _start() {
    const t = this._t;
    if (!this._hass.user?.is_admin) return [];
    return [
      el("p", { class: "start", text: t.start }),
      el("a", { class: "btn main-btn", href: "/config/integrations/integration/parcel_butler", text: t.addMailbox }),
    ];
  }

  _day(value) {
    if (!value) return "";
    const plain = /^\d{4}-\d{2}-\d{2}/.test(value) && (value.length === 10 || !/(Z|[+-]\d{2}:?\d{2})$/.test(value));
    const date = plain ? new Date(`${value.slice(0, 10)}T12:00:00`) : new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    const days = Math.round((new Date(date).setHours(12, 0, 0, 0) - new Date().setHours(12, 0, 0, 0)) / 864e5);
    if (days === 0) return this._t.today;
    if (days === 1) return this._t.tomorrow;
    if (days === -1) return this._t.yesterday;
    return date.toLocaleDateString(this._hass.locale?.language, { weekday: "short", day: "numeric", month: "short" });
  }

  /** The expected day, with the hours or the days of its window when they are known. */
  _expected(p) {
    const from = p.expected_from, until = p.expected_until;
    const hour = (value) => new Date(value).toLocaleTimeString(this._hass.locale?.language, { hour: "2-digit", minute: "2-digit" });
    if (!from) return this._day(p.expected);
    // Midnight is a day without an hour.
    if (!until) return from.length === 10 || from.slice(11, 16) === "00:00" ? this._day(p.expected) : `${this._day(from)}, ${hour(from)}`;
    const first = this._day(from), last = this._day(until);
    if (first !== last) return `${first} - ${last}`;
    if (from.length === 10 || until.length === 10) return last;
    return `${last}, ${hour(from)} - ${hour(until)}`;
  }

  _charges(charges) {
    if (!charges) return "";
    let amount = `${charges.amount} ${charges.currency}`;
    try {
      amount = charges.amount.toLocaleString(this._hass.locale?.language, { style: "currency", currency: charges.currency });
    } catch {
      // Not a currency that the browser knows.
    }
    return [amount, charges.paid === true ? this._t.paid : charges.paid === false && this._t.toPay].filter(Boolean).join(", ");
  }

  _time(value) {
    const date = new Date(value);
    if (!value || Number.isNaN(date.getTime())) return value || "";
    const time = String(value).length > 10 ? { hour: "2-digit", minute: "2-digit" } : {};
    return date.toLocaleString(this._hass.locale?.language, { weekday: "short", day: "numeric", month: "short", ...time });
  }

  _parcel(p) {
    const t = this._t;
    const final = p.stage === "delivered" || p.stage === "returned";
    const when = final ? this._day(p.delivered || p.updated) : p.stage === "ready_for_pickup" ? "" : this._expected(p);
    const last = p.stage === "ready_for_pickup" && p.pickup_until ? this._day(p.pickup_until) : "";
    const needs = final ? "" : p.needs;
    // What was bought says more than the shop, but not more than the name given by the user.
    const named = p.title && ![p.shop, p.number, p.carrier_name, "Parcel Butler"].includes(p.title);
    const name = (!named && p.contents) || p.title || p.number;
    const what = p.contents !== name && p.contents;
    const mail = !p.contents && (needs === "number" || p.stage === "ordered") && p.subject !== name && p.subject;
    const number = !named && !p.contents && p.number; // nothing else tells two parcels of a shop apart
    const sub = mail || [...new Set([p.shop, p.carrier_name, p.delivery_carrier_name, number])].filter((text) => text && text !== name).join(", ");
    const theirs = this._forAdmin(p) && "trackingUrlAdmin";
    const ask = [p.error === "invalid_number" && t.errors.invalid_number, t.needs[needs && (theirs || needs)] || needs].filter(Boolean).join(". ");
    const latest = needs ? ask : (!final && !(p.error === "not_found" && p.status) && t.errors[p.error]) || p.status;
    const asked = !final && [t.action[p.action], p.returning && t.returning].filter(Boolean).join(". ");
    const near = !final && p.stops != null && t.stops[Math.min(p.stops, 2)].replace("{n}", p.stops);
    const day = last || when;
    const date = day && (final
      ? el("div", { class: "sub", text: day })
      : el("div", { class: "day" }, el("ha-icon", { icon: last ? "mdi:calendar-alert" : "mdi:calendar" }),
          el("span", { text: `${last ? t.until : t.expected} ` }, el("b", { text: day }))));
    const beside = final && !latest && day ? sub : ""; // no line of its own for the day
    const more = el("div", { class: "more", id: `d-${p.id}`, hidden: !this._open.has(p.id) });
    const box = el("div", { class: BAD.has(p.stage) ? "parcel bad" : "parcel" });
    const toggle = (open) => {
      more.hidden = !open;
      box.classList.toggle("open", open);
      row.setAttribute("aria-expanded", String(open));
      this._open[open ? "add" : "delete"](p.id);
      if (open && p.photo) this._photo(p.id, more.querySelector(".photo"));
    };
    const row = el(
      "button",
      { class: "row", type: "button", "aria-controls": more.id, onclick: () => {
        toggle(more.hidden);
        if (more.hidden) return;
        this._linksOf = undefined; // a mail may have moved since
        this._update();
      } },
      el("ha-icon", { icon: needs ? "mdi:package-variant-closed-plus" : ICONS[p.stage] || ICONS.pending }),
      el("div", { class: "name", text: name }),
      el("div", { class: `stage ${TONE[p.stage] || ""}`, text: (p.collected && t.collected) || t.stage[p.stage] || p.stage }),
      el("ha-icon", { class: "chevron", icon: "mdi:chevron-down" }),
      el(
        "div", { class: "under" },
        what && el("div", { class: "sub what", text: what }),
        sub && !beside && el("div", { class: "sub", text: sub }),
        !final && STEP[p.stage] && el("div", { class: "bar", "aria-hidden": "true" }, ...[1, 2, 3, 4].map((i) => el("i", { class: i <= STEP[p.stage] ? "on" : "" }))),
        asked && el("div", { class: "sub asked", text: asked }),
        near && el("div", { class: "sub near", text: near }),
        p.stage === "ready_for_pickup" && p.pickup_point
          && el("div", { class: "where" }, el("ha-icon", { icon: "mdi:map-marker" }), el("span", { text: p.pickup_point })),
        (latest || day) && el("div", { class: "news" }, el("div", { class: "sub", text: latest || beside }), date),
      ),
    );
    more.append(...this._details(p, final));
    box.append(row, ...(needs && !theirs ? [this._ask(p)] : []), more);
    toggle(this._open.has(p.id));
    return box;
  }

  /** The photo of the delivery, only asked for when the parcel is open: Home Assistant wants to know who asks. */
  async _photo(id, image) {
    this._photos ||= new Map();
    if (!image || image.src) return;
    if (!this._photos.has(id)) {
      this._photos.set(id, this._hass.fetchWithAuth(`/api/parcel_butler/photo/${encodeURIComponent(id)}`)
        .then(async (answer) => (answer.ok ? URL.createObjectURL(await answer.blob()) : "")).catch(() => ""));
    }
    const url = await this._photos.get(id);
    if (url) image.src = url;
    else this._photos.delete(id);
    image.hidden = !url;
  }

  /** The carriers of the engine, suggested while typing: asked once, when a field needs them. */
  _suggest(wanted) {
    if (!wanted) return {};
    this._asked ||= this._hass.callWS({ type: "parcel_butler/carriers" }).then((carriers) => {
      this._known = new Map(carriers.map((c) => [c.name.toLowerCase(), c.id]));
      this._carriers.replaceChildren(...carriers.map((c) => el("option", { value: c.name })));
      if (!carriers.length) this._asked = null; // the engine is starting
    }).catch(() => (this._asked = null));
    return { list: "carriers" };
  }

  _carrierId(name) {
    return this._known?.get(name.trim().toLowerCase()) || name.trim();
  }

  /** Its name, its carrier and its number. The form outlives the refreshes of the list. */
  _editor(p) {
    const t = this._t;
    const field = (label, value, more = {}) => {
      const input = el("input", { autocomplete: "off", value, ...more });
      return [input, el("label", { text: label }, input)];
    };
    const [name, nameRow] = field(t.givenName, p.name || "", { placeholder: p.contents || (p.name ? p.shop || p.number : p.title) || "" });
    const [carrier, carrierRow] = field(t.carrier, p.carrier_name || "", this._suggest(true));
    const [number, numberRow] = field(t.tracking, p.number || "");
    const close = () => {
      this._edit = this._shown = null;
      this._update();
    };
    const form = el(
      "form",
      {
        class: "edit",
        onsubmit: async (event) => {
          event.preventDefault();
          const data = {};
          if (name.value.trim() !== (p.name || "")) data.name = name.value.trim();
          // Left empty, they stay as they are.
          if (carrier.value.trim() && carrier.value.trim() !== p.carrier_name) data.carrier = this._carrierId(carrier.value);
          if (number.value.trim() && number.value.trim() !== p.number) data.number = number.value.trim();
          if (!Object.keys(data).length || (await this._call("update_parcel", { parcel: p.id, ...data }, form))) close();
        },
      },
      nameRow, carrierRow, numberRow,
      el("button", { class: "btn main-btn", type: "submit", text: t.save }),
      el("button", { class: "btn", type: "button", text: t.cancel, onclick: close }),
    );
    this._edit = { id: p.id, form, close };
    return [form, name];
  }

  /** The engine opens this address: Home Assistant only takes it from an administrator. */
  _forAdmin(p) {
    return p.needs === "trackingUrl" && !this._hass.user?.is_admin;
  }

  /** What is missing to track this parcel. */
  _ask(p) {
    const t = this._t;
    const hint = t.hint[p.needs] || p.needs;
    const input = el("input", { placeholder: hint, "aria-label": hint, autocomplete: "off", required: true, ...this._suggest(p.needs === "carrier") });
    const send = (value, busy) => {
      input.blur();
      if (p.needs === "carrier") value = this._carrierId(value);
      return this._call("update_parcel", { parcel: p.id, [FIELD[p.needs]]: value }, busy);
    };
    const form = el(
      "form",
      {
        onsubmit: (event) => {
          event.preventDefault();
          send(input.value, form);
        },
      },
      input,
      el("button", { class: "btn main-btn", type: "submit", text: t.save }),
    );
    const chips = p.needs === "carrier" && p.choices?.length
      ? el("div", { class: "chips" }, ...p.choices.slice(0, 8).map((c) => {
          const chip = el("button", { class: "btn", type: "button", text: c.name, onclick: () => send(c.id, chip) });
          return chip;
        }))
      : null;
    return el("div", { class: "ask" }, chips, form);
  }

  _details(p, final) {
    const t = this._t;
    const events = p.events || [];
    const facts = [
      [t.tracking, p.number],
      [t.by, p.delivery_number && [p.delivery_carrier_name, p.delivery_number].filter(Boolean).join(", ")],
      [t.charges, this._charges(p.charges)],
      [t.pickup, p.stage !== "ready_for_pickup" && p.pickup_point],
      [t.hours, (p.pickup_hours || []).map((d) => `${this._day(d.day)}${t === TEXT.fr ? "\u00a0" : ""}: ${d.hours.join(", ") || t.closed}`).join("\n")],
      [t.note, p.note !== p.status && p.note],
      ["", p.signature && t.signature],
      [t.order, p.order],
      [t.mail, p.subject],
    ].filter(([, value]) => value);
    // Neither can be undone: both are confirmed.
    const act = (icon, label, service, extra = "") => {
      let armed = false;
      const text = el("span", { text: label });
      const button = el("button", {
        class: `btn ${extra}`, type: "button",
        onclick: () => {
          if (!armed) {
            armed = true;
            text.textContent = t.sure;
            setTimeout(() => {
              armed = false;
              text.textContent = label;
            }, 4000);
            return;
          }
          this._call(service, { parcel: p.id }, button);
        },
      }, el("ha-icon", { icon }), text);
      return button;
    };
    const link = (label, href, extra = "") => href?.startsWith("https://")
      && el("a", { class: `btn ${extra}`, href, target: "_blank", rel: "noopener noreferrer", text: label });
    const links = [
      !final && link(t.pay, p.charges?.url, "main-btn"),
      link(t.open, p.url),
      mailLink(p) && el("a", { class: "btn", href: mailLink(p), target: "_blank", rel: "noopener noreferrer", text: t.openMail }),
      p.order_url !== p.url && link(t.openOrder, p.order_url),
    ].filter(Boolean);
    return [
      facts.length && el("dl", {}, ...facts.flatMap(([label, value]) => [el("dt", { text: label }), el("dd", { text: value })])),
      p.photo && el("img", { class: "photo", alt: t.photo, hidden: true }),
      events.length
        ? el("ol", {}, ...events.map((e) =>
            el("li", { text: e.text }, el("span", { text: [this._time(e.time), e.place].filter(Boolean).join(", ") }))))
        : p.number && !final && el("div", { class: "sub", text: t.noEvents }),
      links.length && el("div", { class: "actions" }, ...links),
      this._edit?.id === p.id && this._edit.form,
      // What changes the list, apart from what opens a page.
      el(
        "div", { class: "actions manage" },
        el("button", {
          class: "btn", type: "button",
          onclick: (event) => {
            if (this._edit?.id === p.id && this._edit.form.isConnected) {
              this._edit.close();
              return;
            }
            this._edit?.form.remove(); // one at a time
            const [form, first] = this._editor(p);
            event.currentTarget.parentNode.before(form);
            first.focus();
          },
        }, el("ha-icon", { icon: "mdi:pencil" }), el("span", { text: t.edit })),
        !final && act("mdi:check", t.done, "mark_delivered"),
        act("mdi:delete-outline", t.remove, "remove_parcel", "warn"),
      ),
    ].filter(Boolean);
  }
}

/**
 * The link that leads to the mail on this device, empty if there is none.
 * message: links open Apple's Mail app: only Apple devices know them.
 * On a phone, Gmail has its own addresses, and shows its inbox for the others. Tablets get one site or the other.
 */
const mailLink = ({ mail_url: url, mail_trashed: trashed }, agent = navigator.userAgent) => {
  if (url?.startsWith("message:")) return /Macintosh|iPhone|iPad/.test(agent) ? url : "";
  if (!url?.startsWith("https://")) return "";
  if (!url.startsWith("https://mail.google.com/") || !/Android|iPhone|iPad/.test(agent)) return url;
  const [, account, thread] = url.match(/\?authuser=([^#&]+)#all\/thread-f:(\d+)$/) || [];
  if (!thread || !/iPhone|Android.*Mobile/.test(agent)) return "";
  return `https://mail.google.com/mail/mu/mp/?authuser=${account}#cv/${trashed ? "Trash" : "Inbox"}/${BigInt(thread).toString(16)}`;
};

/** The page in the sidebar: the same card, full page. */
class ParcelButlerPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    if (!this._card) this._build();
    this._card.hass = hass;
    this._menu.title = hass.localize?.("ui.sidebar.sidebar_toggle") || "";
    this._menu.setAttribute("aria-label", this._menu.title || "Menu");
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.hidden = !narrow;
  }

  _build() {
    this.attachShadow({ mode: "open" });
    this._card = document.createElement("parcel-butler-card");
    this._card.setConfig({});
    this._menu = el(
      "button",
      {
        type: "button", hidden: !this._narrow,
        onclick: () => this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true })),
      },
      el("ha-icon", { icon: "mdi:menu" }),
    );
    this.shadowRoot.append(
      el("style", { text: `
        :host { display: block; min-height: 100%; box-sizing: border-box; background: var(--primary-background-color); }
        /* Always at hand, below the clock of a phone and beside its camera. The apps of Home Assistant tell them their own way. */
        header { position: sticky; top: 0; z-index: 4; display: flex; align-items: center; gap: 8px; box-sizing: border-box;
                 min-height: calc(var(--header-height, 56px) + var(--safe-area-inset-top, env(safe-area-inset-top, 0px)));
                 padding: var(--safe-area-inset-top, env(safe-area-inset-top, 0px)) calc(12px + var(--safe-area-inset-right, env(safe-area-inset-right, 0px))) 0
                          calc(12px + var(--safe-area-inset-left, env(safe-area-inset-left, 0px)));
                 background: var(--app-header-background-color); border-bottom: var(--app-header-border-bottom, none);
                 color: var(--app-header-text-color); font-size: 20px; }
        button { width: 44px; height: 44px; color: inherit; background: none; border: 0; cursor: pointer; }
        [hidden] { display: none; }
        main { box-sizing: border-box; max-width: 1200px; margin: 0 auto;
               padding: 16px calc(8px + var(--safe-area-inset-right, env(safe-area-inset-right, 0px)))
                        calc(16px + var(--safe-area-inset-bottom, env(safe-area-inset-bottom, 0px)))
                        calc(8px + var(--safe-area-inset-left, env(safe-area-inset-left, 0px))); }` }),
      el("header", {}, this._menu, el("div", { text: "Parcel Butler" })),
      el("main", {}, this._card),
    );
  }
}

if (!customElements.get("parcel-butler-card")) {
  customElements.define("parcel-butler-card", ParcelButlerCard);
  customElements.define("parcel-butler-panel", ParcelButlerPanel);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "parcel-butler-card", name: "Parcel Butler", preview: true,
    description: "All your parcels, and those missing a tracking number.",
  });
}
