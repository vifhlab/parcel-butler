# Parcel Butler

[![Tests](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml)
[![Validation](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/vifhlab)

**English** | [Français](README.fr.md)

All your parcels in Home Assistant, tracked from your own home, with no account to create and no server in between.

- **Your mailboxes** are read by your Home Assistant, read-only. Tracking numbers are found and added for you.
- **Your Amazon and Vinted Go accounts**, if you add them, give the numbers that the mails lack. See [Shop accounts](#shop-accounts) first.
- **A parcel shipped without a number in the mail** is kept aside until another mail gives it. If you prefer to see it, turn on "Show parcels without a tracking number" in the settings: it shows up under "To complete", where you paste the number or link.
- **Carriers** are queried directly from your home by an engine that the integration installs for you.

> Early version. Mail recognition was built on hand-written samples in French, English, German, Spanish and Italian. If a mail is missed or misread, please open an issue, without any personal data.

<!-- ha-marketplace:exclude-start -->
## Install

You need Home Assistant 2025.12 or newer. With Home Assistant OS, on amd64 or aarch64, the tracking engine is installed for you and takes about 2 GB. Elsewhere, see [Without apps](#without-apps).

### From the Marketplace (Home Assistant 2026.11 or newer)

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

This button opens the repository in the Marketplace of your Home Assistant. Install **Parcel Butler**, then restart Home Assistant. Until the first stable version, allow pre-release versions for this repository. Without the button:

1. Settings, Marketplace, ⋮ menu, Custom repositories.
2. Add `https://github.com/vifhlab/parcel-butler`, type "Integration".
3. Install "Parcel Butler" and restart Home Assistant.

### From HACS (Home Assistant 2025.12 to 2026.10)

[![Open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

Before 2026.11, the Marketplace is not part of Home Assistant: you need [HACS](https://www.hacs.xyz/). This button opens the repository there. Otherwise: HACS, ⋮ menu, Custom repositories, add the same address, type "Integration", then install "Parcel Butler" and restart Home Assistant.

Up to 2026.2, the integration has no icon.

### By hand

1. Download `parcel_butler.zip` from the [releases](https://github.com/vifhlab/parcel-butler/releases).
2. In the Home Assistant configuration, empty or create the folder `custom_components/parcel_butler` and extract the zip there: `manifest.json` must sit directly inside.
3. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Set up

[![Open your Home Assistant and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=parcel_butler)

1. Settings, Devices & services, Add integration: **Parcel Butler**. It installs and starts its engine, which can take several minutes the first time.
2. On the integration page, use **Add a mailbox**, once per mailbox.
3. Open **My parcels** in the sidebar. The page is there as soon as the integration is added: your parcels show up on it, and you add, complete and refresh them there. If it is missing, reload the page.

Home Assistant does not let an integration show a card on its own page in the settings, hence this page in the sidebar. To remove it from your sidebar, open your profile and edit the sidebar.

**To also see your parcels on a dashboard** (optional), add the card there: open the dashboard, select the pencil, then **Add card**, and search for **Parcel Butler**.

These settings can be changed later on the integration page:

| Setting | Default | What it does |
| --- | --- | --- |
| Your postcode | empty | Some carriers need it to show a parcel |
| Use a browser for carriers that require one | off | Installs the Parcel Browser app, for [these carriers](#carriers-that-require-a-browser) |
| Ask the Universal Postal Union as a last resort | on | Also sends it the number of a parcel that a carrier has no answer for. Useful for international post |
| Show parcels without a tracking number | off | Off, those known from a mail that does not give their number are kept aside: page, card, sensors, calendar and events leave them out. They show once a mail with the same order number gives it. Some shops, such as Amazon, rarely give it |
| Keep parcels whose delivery is not confirmed | off | Only for parcels without a tracking number, when they are shown. On, they stay until a mail confirms the delivery or you remove them, instead of leaving the list by themselves |
| Read mailboxes every | 10 min | |
| Keep delivered parcels for | 3 days | Counted from the day Parcel Butler learns it, when the carrier only answers later. Also how long a parcel without a number stays after its delivery day, as some shops never say it was delivered. One that is ready for pickup stays 15 days |
| When a mailbox is added or read again, look back | 14 days | |

Carriers are asked more or less often depending on the parcel, to avoid being blocked: every 15 minutes when it is out for delivery, 30 minutes on its delivery day, an hour in transit, 2 hours when it is ready for pickup or just announced, and 6 hours when it is still only announced after 3 days. The **Refresh** button asks at once.

Each mailbox has a **Read mails again** button. It goes back as far as the last setting says, completes or corrects the parcels already listed and adds those that were missed. Parcels you removed do not come back, except one that had no tracking number, if a later mail gives it.

What several mails say about the same parcel is combined, whichever comes first and whichever mailbox it is in: the shop, the order, the number, the delivery day. This is only done when they give the same tracking number or the same order number, for every shop and carrier. When in doubt, for example when an order comes in several parcels, nothing is changed: a shop that never gives an order number can then have several lines for the same parcel.

In the card, open a parcel to see its history. **Open the mail** leads to the latest mail that says where it is, with Gmail, Outlook, Fastmail and iCloud. For Gmail, it opens in the browser, on a computer or a phone. On a phone, a mail you have just moved to the trash, or back, leads to the inbox until the next reading of the mailbox. The button does not show on tablets, where it has not been tried. For Outlook, it opens in the browser too. If the mailbox was added before version 0.1.0-beta.9, reconfigure it to sign in again and allow the links. For iCloud, it only shows on an iPhone, iPad or Mac, and opens the Mail app, where the account must be set up. No link to a given mail is known for the other providers. **View the order** leads to the order at the shop, when its mail links to it. For Amazon, whose mails do not, the address is made from the order number. The shop may ask you to sign in.

The interface and the card follow the language of your Home Assistant: English, French, German, Spanish or Italian, and English for any other. The last three have not been reviewed by native speakers yet: corrections are welcome.

## The engine

Parcel Butler needs the **Parcel Engine** app, which queries the carriers. You do not have to look after it: the integration adds this repository to your app store, installs the app, starts it again if it was stopped when Home Assistant starts, and updates it when a new version of Parcel Butler needs it. When Home Assistant offers updates for both, update the integration first: once restarted, it updates the app itself. It also turns on the app's watchdog, so that Home Assistant starts the engine again if it crashes: you can turn it off on the app's page. The app stays visible in your app list. Deleting the integration removes the app and the repository.

### Carriers that require a browser

Some sites refuse anything but a real browser. For them, turn on "Use a browser for carriers that require one" in the settings. The integration then installs a second app, **Parcel Browser**, and removes it when you turn the setting off. Expect about 3.5 GB of disk, 200 to 400 MB of memory when idle and up to 1 GB while it reads a page. Its watchdog is turned on too.

| | Carriers |
| --- | --- |
| Require it | Mondial Relay, DPD France, and abroad Azul Cargo, Costco Logistics, FM Transportes, GlobalPost, Kolay Gelsin, Loggi, Mandaê, OCASA, Poșta Moldovei, Stallion Express, toyou, Trendyol Express, Western Bid, Zoom |
| Use it when their site refuses a request | DHL (Germany), UPS, Chronopost, DPD Portugal, and others |
| Need a browser adapted to them, which this app is not | FedEx, USPS, SF Express, DPD Greece, J&T Express in Brazil and Malaysia, and others |

This list comes from the documentation of the engine. With the app, Mondial Relay and DHL have answered so far, for one parcel each. DHL refuses the questions of the engine, so the browser opens its tracking page and Parcel Butler reads what it shows, without the expected delivery day. The others have not been tried: a site can still refuse it, or change. Getting past such a check may also go against the terms of use of a site: turning the browser on is your choice.

### Without apps

On Home Assistant Container, run `ghcr.io/plhery/universal-parcel-scraper:0.1941.0` with Docker on your local network, and enter its address when you add the integration. Updating it is then up to you. For the carriers that require a browser, also run `ghcr.io/germondai/trawl:2.0.1` and give its address to the engine, in `FLARESOLVERR_URL`. Set `SCRAPER_PROVIDERS` to an empty value if you do not want the Universal Postal Union to be asked. Do not expose the engine to the Internet.

## Mail providers

| Provider | Sign-in |
| --- | --- |
| Gmail | [app password](#gmail) |
| iCloud, Yahoo, AOL, Fastmail | app password |
| Orange, Free, SFR, Bouygues, La Poste, OVHcloud, Infomaniak | password; some require turning IMAP on |
| GMX, mail.com, WEB.DE, T-Online, Libero, Zoho, Yandex, Mail.ru, QQ | password or app password, depending on the provider |
| Outlook, Hotmail, Live, Microsoft 365 | Microsoft sign-in, see below |
| Any other IMAP provider | "Other" |

Proton Mail and Tuta have no direct IMAP access: redirect your delivery mails to another mailbox.

### Gmail

Turn on 2-Step Verification in your Google account, then create an [app password](https://myaccount.google.com/apppasswords) and enter it in Parcel Butler. It gives access to the whole mailbox, which Parcel Butler opens read-only. It stays in your Home Assistant, and you can delete it on the same page at any time.

Google [does not offer app passwords](https://support.google.com/accounts/answer/185833) to some accounts: work or school accounts, Advanced Protection, or 2-Step Verification with security keys only. In that case, forward your delivery mails to another mailbox with a Gmail filter.

### Outlook, Hotmail and Live

Microsoft no longer accepts passwords over IMAP: you sign in on its page, with nothing to create.

1. In Parcel Butler, choose Outlook and enter your address.
2. Open the page it shows, enter the code and sign in. Microsoft asks whether Parcel Butler may read your mails over IMAP, and may say that its publisher is not verified.
3. For the button "Open the mail", allow the links and enter a second code, with the same account. Microsoft then lets Parcel Butler see the list of your mails, without their content. You can also finish without the links.
4. If the mailbox refuses access, turn IMAP on in the Outlook.com settings, under Mail, Forwarding and IMAP.

Your Home Assistant talks to Microsoft directly, and the access stays there. You can withdraw it in [your Microsoft account](https://account.live.com/consent/Manage). A work or school account may need its administrator's approval. If it is refused, create an Outlook rule that **redirects** delivery mails to another mailbox read here. Do not use "forward", which replaces the original sender.

### Folders to read

`INBOX` is the main folder. It is the only one read at first, and it is enough unless a rule or a filter moves your delivery mails to another folder. Then add that folder:

- one name per line, without quotes;
- with the same capitals, spaces and accents as in your mailbox;
- for a folder inside another one, the whole path, such as `Shopping/Parcels`. The sign between the two depends on the provider;
- folders inside `INBOX` are not read with it: add each one.

**You do not know the exact name?** Enter any name that does not exist, such as `x`, and continue. Parcel Butler then shows the list of the real folders of the mailbox, and you pick from it. With a Microsoft sign-in, the list comes after the sign-in.

#### Folders with Gmail

Gmail has labels instead of folders. Use the name of the label:

| In Gmail | To enter |
| --- | --- |
| Inbox, with its Promotions, Social and Updates tabs | `INBOX` |
| Label "Parcels" | `Parcels` |
| Label "Parcels" inside "Shopping" | `Shopping/Parcels` |
| All mail, archived mails included | `[Gmail]/All Mail` |

The names that start with `[Gmail]/` follow the language of Gmail: `[Gmail]/Tous les messages` in French, for example. If a label is not found, open Gmail on a computer, then Settings, **See all settings**, **Labels**, and tick **Show in IMAP** next to it.

#### Folders with Outlook

| In Outlook | To enter |
| --- | --- |
| Inbox, with its Focused and Other tabs | `INBOX` |
| Folder "Parcels", at the same level as the inbox | `Parcels` |
| Folder "Parcels" inside the inbox | `INBOX/Parcels` |
| Folder "Parcels" inside "Shopping" | `Shopping/Parcels` |

The folders created by Outlook follow the language of the mailbox: `Archive`, `Junk Email`. Categories are not folders and cannot be read separately.

#### Folders with iCloud

| In Mail | To enter |
| --- | --- |
| Inbox | `INBOX` |
| Mailbox "Parcels" | `Parcels` |
| Mailbox "Parcels" inside "Shopping" | `Shopping/Parcels` |
| Archive | `Archive` |

Some names differ from the ones Mail shows, such as `Deleted Messages` for the trash. The mailboxes "On My Mac" are not at iCloud and cannot be read.

#### Folders with Yahoo and AOL

| In Yahoo or AOL | To enter |
| --- | --- |
| Inbox | `INBOX` |
| Folder "Parcels" | `Parcels` |
| Folder "Parcels" inside "Shopping" | `Shopping/Parcels` |
| Archive | `Archive` |

#### Folders with Fastmail

| In Fastmail | To enter |
| --- | --- |
| Inbox | `INBOX` |
| Folder "Parcels" | `Parcels` |
| Folder "Parcels" inside the inbox | `INBOX/Parcels` |
| Archive | `Archive` |

#### Folders with OVHcloud

Folders are usually inside `INBOX`, with a dot in between:

| In the webmail | To enter |
| --- | --- |
| Inbox | `INBOX` |
| Folder "Parcels" | `INBOX.Parcels` |
| Folder "Parcels" inside "Shopping" | `INBOX.Shopping.Parcels` |

If the name is refused, pick from the list that Parcel Butler then shows.

#### Folders with another provider

There are two usual ways to write a folder: `Shopping/Parcels`, or `INBOX.Shopping.Parcels`. Which one is used depends on the mail server, so the surest way is the list: enter a name that does not exist, such as `x`, and pick from the folders that Parcel Butler then shows.

These examples come from the documentation of the providers and from other users. Only the list shows what your own mailbox uses.

## Shop accounts

Optional. An account adds to your mailboxes and does not replace them: what the shop and the mails say about a parcel is combined, when they give the same tracking number, order number or shipment. On the integration page, use **Add a shop account**. It is read about every 30 minutes, and at most every 5 minutes when you select **Refresh**.

Neither shop offers an official access for this. Parcel Butler reads the same pages as you do, so a change on their side can stop it until an update. **It has only been tried in simulations so far, with no real account.**

### Amazon

Read this before you add the account:

- **The [conditions of use of Amazon.com](https://www.amazon.com/gp/help/customer/display.html?nodeId=508088) forbid programs that read its site**, and those of the other sites may too. Amazon could ask for checks or block your account. We know of no such case, but the risk is yours.
- **The access covers your whole Amazon account**, not only your orders. It stays in your Home Assistant, and in its backups. Your password and code are used once and not kept.
- **Two-step verification with an authenticator app is required.** Codes sent by SMS do not work. If you have several methods, make the app the preferred one in your Amazon account.

Parcel Butler signs in as a device, as the Alexa Devices integration of Home Assistant does. It shows as "Parcel Butler" among the devices of your account. It opens the list of your orders of the last 30 days and the tracking page of those that are not delivered yet.

Many parcels are delivered by Amazon itself. No carrier knows their number: their steps then come from the tracking page of Amazon.

Sites: amazon.ae, .ca, .co.uk, .co.za, .com, .com.au, .com.be, .com.br, .com.mx, .com.tr, .de, .es, .fr, .ie, .in, .it, .nl, .pl, .sa, .se and .sg. Not Japan, whose accounts sign in differently. The expected day is only understood in English, French, German, Spanish and Italian. The program this is based on had only been tried with amazon.it by its author.

### Vinted Go

Enter the address of your Vinted account. Vinted Go sends a mail with a link: copy the link without opening it, and paste it in Parcel Butler. There is no password.

Only the parcels that Vinted Go carries are found. A Vinted purchase sent with Mondial Relay, for example, still depends on its mails, or on the number you add. The account is read at Vinted Go, the carrier, because Vinted itself offers buyers no access: its own is [for selected professional sellers](https://pro-docs.svc.vinted.com), and its site is protected against programs, a protection that Parcel Butler does not get past. The mails of Vinted give no order number: if you show parcels without a tracking number, a purchase can then have two lines, one from the mail and one from Vinted Go.

### If a shop refuses

When a shop wants to check that you are not a robot, Parcel Butler does not get past it: it stops asking for 6 hours and Home Assistant shows a repair. When the access is no longer accepted, a repair asks you to sign in again. Your mails are still read.

To withdraw the access, delete the account on the integration page: Parcel Butler also tells the shop to forget it. For Amazon, check in the devices of your account that "Parcel Butler" is gone.

## Shops and carriers

Mails from any shop are read when they announce a shipment. These are recognized by name: Amazon, Leboncoin, E.Leclerc, Vinted, Lidl, Carrefour, Cdiscount, Temu, Fnac, Darty, SHEIN, AliExpress, eBay, Boulanger, Leroy Merlin, Decathlon, Zalando, Rakuten, Veepee, Showroomprivé, La Redoute, Back Market, ManoMano, Castorama, IKEA, Conforama, BUT, Maisons du Monde, Auchan, Intermarché, Action, Cultura, Micromania, LDLC, Materiel.net, TopAchat, Rue du Commerce, Sephora, Nocibé, Yves Rocher, Kiabi, Spartoo, Sarenza, Oscaro, Truffaut, Etsy, Walmart, Target, Best Buy, Costco, The Home Depot, Wayfair, Mercado Libre, Shopee, Lazada, Flipkart, Alibaba, Banggood, Otto, MediaMarkt, bol, Coolblue, Allegro, ASOS, H&M, Zara, Uniqlo, Nike, adidas, Zooplus, Apple, Samsung, Google Store, Dell, HP, Lenovo.

The engine's catalog lists more than 5,500 carriers, including La Poste and Colissimo, Chronopost, Mondial Relay, Colis Privé, DPD, GLS, DHL, UPS, FedEx, USPS, Royal Mail, Evri, bpost, Correos, InPost, YunExpress, 4PX and SF Express. Being listed does not mean it works yet: see [the limits of this beta](CHANGELOG.md). Some, such as Mondial Relay and DPD France, [require a browser](#carriers-that-require-a-browser). A carrier can change its site or block requests for a while: the card says so and Parcel Butler tries again.

**Parcels without a number**, as is common with Amazon, are only shown if you turn that setting on. An [Amazon account](#amazon) gives their number. They still move forward from the mails themselves: shipped, out for delivery, delivered.

## Automations

The "Parcel" event entity changes at every step: `added`, `number_missing`, `status_changed`, `out_for_delivery`, `ready_for_pickup`, `delivered`, `problem`. The same data is fired as a `parcel_butler_event` event. `problem` covers a missed delivery, an incident, a return, and a carrier that asks you for something, such as your postcode. When a mailbox is read, each parcel is announced where it is now, not at every step it went through, and those delivered long ago are not announced. `number_missing`, as in this example, needs the setting "Show parcels without a tracking number".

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

If you add a [shop account](#shop-accounts), Home Assistant keeps its address and an access token, and for each parcel its number, contents, order number and steps. They are only exchanged with that shop.

Home Assistant stores passwords and tokens in its configuration, as for any integration: protect your backups. For mails that announce a parcel, only the subject, date, mail identifier, shop, order number and tracking details are kept, with fingerprints of the references in the mails of carriers, to recognize an order number later. The tracking number, and the postcode if you give it, are only sent to the tracking sites the engine queries. When a carrier has no answer, the number alone is also sent to the Universal Postal Union, the organization of the world's postal services, unless you turn that setting off. No commercial tracking service is used. When it starts, the optional browser asks a public service, such as ipify.org, for your public IP address, to set its time zone.

The integration itself is downloaded from GitHub, which publicly shows how many times each version was downloaded, without saying by whom.

## Development

You need Python 3.14 (3.13 to test with Home Assistant 2025.12 to 2026.2). The tests use the official plugin `pytest-homeassistant`, which has the number of the Home Assistant version it installs; the constraints file is the one of that same version:

```bash
pip install -r requirements_test.txt -c https://raw.githubusercontent.com/home-assistant/core/2026.12.3/homeassistant/package_constraints.txt
ruff check .
pytest -q
```

To propose a change or report a problem, see [CONTRIBUTING.md](CONTRIBUTING.md). The changes of each version are in [CHANGELOG.md](CHANGELOG.md), and how to report a flaw in [SECURITY.md](SECURITY.md).

## License and sources

Code under the [MIT license](LICENSE), © 2026 vifhlab.

The engine, [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), is a separate project under PolyForm Noncommercial 1.0.0: personal use is allowed, commercial use is not. The optional browser, [TRAWL](https://github.com/germondai/trawl), is another one, under AGPL-3.0.

The shop accounts reuse code from [ha-amazon-orders](https://github.com/LordHenry76/ha-amazon-orders) (MIT), [aioamazondevices](https://github.com/chemelli74/aioamazondevices) (Apache-2.0), [amazon-auth](https://github.com/alexdlaird/amazon-auth) (MIT) and [ha-vinted-go](https://github.com/ha-parcel-integrations/ha-vinted-go) (MIT). Their notices are in [NOTICE.md](custom_components/parcel_butler/shops/NOTICE.md).

This project is not affiliated with Home Assistant, Nabu Casa, Peek, or any shop or carrier.

## Support the project

This project is made in spare time. To encourage what comes next: [Ko-fi](https://ko-fi.com/vifhlab).

You can also help for free, by letting Home Assistant count installations: Settings, System, Analytics, turn on "Basic analytics" then "Usage". Home Assistant then sends, anonymously, the list of integrations in use, and the total is [public](https://analytics.home-assistant.io/custom_integrations.json). The integration itself sends nothing.
