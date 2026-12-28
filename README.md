# Parcel Butler

All your parcels in Home Assistant, tracked from your own home, with no account and no server in between.

- **Your mailboxes** are read by your Home Assistant, read-only. Tracking numbers are found and added for you.
- **A parcel shipped without a number in the mail** shows up under "To complete": paste the number or link in the card.
- **Carriers** are queried directly from your home by the Parcel Engine app.

> Early version. Mail recognition was built on hand-written samples in French, English, German, Spanish and Italian. If a mail is missed or misread, please open an issue, without any personal data.

## Install

You need Home Assistant 2026.12 or newer, with apps (Home Assistant OS), on amd64 or aarch64.

1. In the app store, add this repository, install **Parcel Engine** (about 2 GB) and start it.
2. In the Marketplace or HACS, add this repository as a custom integration repository, install **Parcel Butler** and restart Home Assistant.
3. Settings, Devices & services, Add integration: **Parcel Butler**. The engine address is already filled in.
4. On the integration page, use **Add a mailbox**, once per mailbox.
5. Add the **Parcel Butler** card to your dashboard. If it is not listed, reload the page.

Without apps, run `ghcr.io/plhery/universal-parcel-scraper:0.1841.6` with Docker on your local network and enter its address in step 3. Do not expose it to the Internet.

## Mail providers

| Provider | Sign-in |
| --- | --- |
| Gmail, iCloud, Yahoo, AOL, Fastmail | app password |
| Orange, Free, SFR, Bouygues, La Poste, OVHcloud, Infomaniak | password; some require turning IMAP on |
| GMX, mail.com, WEB.DE, T-Online, Libero, Zoho, Yandex, Mail.ru, QQ | password or app password, depending on the provider |
| Outlook, Hotmail, Live, Microsoft 365 | Microsoft sign-in, see below |
| Any other IMAP provider | "Other" |

Proton Mail and Tuta have no direct IMAP access: redirect your delivery mails to another mailbox.

### Outlook, Hotmail and Live

Microsoft no longer accepts passwords over IMAP. There are two ways:

**The easy one**: create an Outlook rule that **redirects** delivery mails to another mailbox read here. Do not use "forward", which replaces the original sender.

**Signing in directly** needs your own app registration. Since June 2024 Microsoft requires a directory for that, which a personal account gets by opening an Azure account (a payment card may be asked for).

1. On https://entra.microsoft.com, go to App registrations, New registration. Account types: any directory and personal accounts.
2. Authentication, Advanced settings: set "Allow public client flows" to Yes.
3. Copy the "Application (client) ID" into Parcel Butler, then enter the code it shows on Microsoft's page.
4. If the mailbox then refuses access, turn IMAP on in the Outlook.com settings, under Mail, Forwarding and IMAP.

## Shops and carriers

Mails from any shop are read when they announce a shipment. These are recognized by name: Amazon, Leboncoin, E.Leclerc, Vinted, Lidl, Carrefour, Cdiscount, Temu, Fnac, Darty, SHEIN, AliExpress, eBay, Boulanger, Leroy Merlin, Decathlon, Zalando, Rakuten, Veepee, Showroomprivé, La Redoute, Back Market, ManoMano, Castorama, IKEA, Conforama, BUT, Maisons du Monde, Auchan, Intermarché, Action, Cultura, Micromania, LDLC, Materiel.net, TopAchat, Rue du Commerce, Sephora, Nocibé, Yves Rocher, Kiabi, Spartoo, Sarenza, Oscaro, Truffaut, Etsy, Walmart, Target, Best Buy, Costco, The Home Depot, Wayfair, Mercado Libre, Shopee, Lazada, Flipkart, Alibaba, Banggood, Otto, MediaMarkt, bol, Coolblue, Allegro, ASOS, H&M, Zara, Uniqlo, Nike, adidas, Zooplus, Apple, Samsung, Google Store, Dell, HP, Lenovo.

The engine's catalog lists more than 5,500 carriers, including La Poste and Colissimo, Chronopost, Mondial Relay, Colis Privé, DPD, GLS, DHL, UPS, FedEx, USPS, Royal Mail, Evri, bpost, Correos, InPost, YunExpress, 4PX and SF Express. Being listed does not mean it works yet: see [the limits of this beta](CHANGELOG.md). In particular, Mondial Relay and DPD France do not work for now, because their sites only answer a browser service that the app does not include. A carrier can change its site or block requests for a while: the card says so and Parcel Butler tries again.

**Parcels without a number**, as is common with Amazon, still move forward from the mails themselves: shipped, out for delivery, delivered.

## Automations

The "Parcel" event entity changes at every step: `added`, `number_missing`, `status_changed`, `out_for_delivery`, `ready_for_pickup`, `delivered`, `problem`. The same data is fired as a `parcel_butler_event` event.

```yaml
triggers:
  - trigger: event
    event_type: parcel_butler_event
    event_data:
      type: number_missing
actions:
  - action: notify.notify
    data:
      title: "{{ trigger.event.data.title }}"
      message: Shipped, but the tracking number is missing
```

Actions: `parcel_butler.add_parcel`, `update_parcel`, `remove_parcel`, `mark_delivered`, `refresh`, `get_parcels`.

## Your data

Home Assistant stores passwords and tokens in its configuration, as for any integration: protect your backups. For mails that announce a parcel, only the subject, date, shop, order number and tracking details are kept. The tracking number, and the postcode if you give it, are only sent to the tracking sites the engine queries.

## Licenses

Parcel Butler is released under the [MIT license](LICENSE). The engine, [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), is a separate project under PolyForm Noncommercial 1.0.0: personal use is allowed, commercial use is not.
