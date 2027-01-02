# Parcel Butler

[![Lire la documentation en français](https://img.shields.io/badge/Documentation-Lire_en_fran%C3%A7ais-0055A4?style=for-the-badge)](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md)

[![Tests](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml)
[![Validation](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/vifhlab)

**Every parcel in Home Assistant: found in the mails, followed at the carriers, with no tracking account and no server in between.**

![The page of the parcels on a phone. On the left, one list: a sweater ready for pickup with the address and the last day, headphones out for delivery between 2 and 4 PM, boots expected tomorrow, a cable in customs. On the right, one parcel opened: its number, its order, its steps, and links to the carrier and to the order.](docs/overview.en.png)

*Screenshots of Home Assistant, with invented parcels.*

- **A list that fills by itself.** Orders and tracking numbers are found in the mails of shops and carriers, opened read-only: Gmail, Outlook, iCloud, Yahoo or any IMAP mailbox.
- **One place instead of ten apps.** Steps, expected day, pickup point and last day to collect, as far as the carrier gives them. Some carriers cannot be read yet, or need a second app: see [Shops and carriers](#shops-and-carriers).
- **What the mails leave out.** An [Amazon or Vinted Go account](#shop-accounts) gives the missing numbers, and a [carrier account](#carrier-accounts) lists the parcels on their way: DHL, InPost, PostNL, Swiss Post, Airmee and Instabox, depending on the country (experimental). Both are optional.
- **Told at the right time.** [Notifications](#notifications) on the phones, for the steps chosen, without writing an automation. A calendar, sensors and events are there for [automations](#automations).
- **No surprise spoiled.** The [gift mode](#gift-mode) hides what is in the parcels.
- **Private.** No commercial tracking service: Home Assistant reads the mails itself, and the carriers are asked directly from the local network. See [Your data](#your-data).

### How it works

1. A mail confirms an order: it shows as "Ordered". See [Orders](#orders-that-have-not-shipped-yet).
2. A mail announces the shipment: the order becomes a parcel, with its tracking number. Without a number in the mail, the parcel waits under "To complete", where the number or the link can be pasted.
3. The Parcel Engine app, installed next to Home Assistant (about 2 GB, on amd64 or aarch64), asks the carrier where the parcel is, until it is delivered.

> Parcel Butler is a young project. Mails are understood in English, French, German, Spanish and Italian, and the usual ones in Dutch, Portuguese, Polish, Swedish, Danish and Norwegian. Not everything has been tried yet: the [README on GitHub](https://github.com/vifhlab/parcel-butler#what-has-been-tried) says what has. If a mail is missed or misread, please open an issue, without any personal data.

<!-- ha-marketplace:exclude-start -->
## Install

You need Home Assistant 2025.12 or newer. With Home Assistant OS, on amd64 or aarch64, the tracking engine is an app to install, which takes about 2 GB. The [browser](#carriers-that-require-a-browser), which is optional, takes about 3.5 GB more. Elsewhere, see [Without apps](#without-apps).

### From the Marketplace (Home Assistant 2026.11 or newer)

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

This button opens the repository in the Marketplace of your Home Assistant. Install **Parcel Butler**, then restart Home Assistant. Without the button:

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

1. Install the engine: [open the page of **Parcel Engine**](https://my.home-assistant.io/redirect/supervisor_addon/?addon=7bb59d6c_parcel_engine&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler) in your Home Assistant, accept to add the repository, press **Install**, then **Start**. The installation can take several minutes. If you want it, do the same with [**Parcel Browser**](https://my.home-assistant.io/redirect/supervisor_addon/?addon=7bb59d6c_parcel_browser&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler), now or later.
2. Settings, Devices & services, Add integration: **Parcel Butler**. It finds the engine by itself, then shows the [settings](#settings).
3. Add your first mailbox in the window that follows. For the others, or if that window does not open (older Home Assistant), use **Add a mailbox** on the integration page.
4. Open **Parcel Butler** in the sidebar. The page is there as soon as the integration is added: your parcels show up on it, and you add, complete and refresh them there. If it is missing, reload the page.

Home Assistant does not let an integration show a card on its own page in the settings, hence this page in the sidebar. To remove it from your sidebar, open your profile and edit the sidebar.

**To also see your parcels on a dashboard** (optional), add the card there: open the dashboard, select the pencil, then **Add card**, and search for **Parcel Butler**. The card takes the shape of the room it gets: compact in half a column, two columns of parcels when it is wide.

### Settings

They show when you add the integration, and can be changed later on its page:

| Setting | Default | What it does |
| --- | --- | --- |
| Your postcode | empty | Some carriers need it to show a parcel |
| Ask the Universal Postal Union as a last resort | on | Also sends it the number of a parcel that a carrier has no answer for. Useful for international post |
| Show orders that have not shipped yet | on | See [Orders](#orders-that-have-not-shipped-yet). Off, they are kept aside, without a notification, until they ship |
| Show parcels without a tracking number | on | Off, those known from a mail that does not give their number are kept aside: page, card, sensors, calendar and events leave them out. They show once a mail with the same order number gives it. Some shops, such as Amazon, rarely give it |
| Keep parcels whose delivery is not confirmed | on | Only for parcels without a tracking number, when they are shown. On, they stay until a mail confirms the delivery or you remove them. Off, they leave the list by themselves some days after their delivery day, and are kept aside for 90 days in case you turn it back on |
| Gift mode: hide what is in the parcels | off | See [Gift mode](#gift-mode) |
| Gift mode: also hide the name of the shop | off | Only counts when the gift mode is on |
| Show the mails and the orders to all users | off | Off, only administrators see the subject of the mails and the buttons that lead to the mail, to the order and to the page of the shop. The parcels themselves show to everyone. See [Your data](#your-data) |
| Read mailboxes every | 10 min | |
| Keep delivered parcels for | 5 days | Counted from the day Parcel Butler learns it, when the carrier only answers later. Also how long a parcel without a number stays after its delivery day, when "Keep parcels whose delivery is not confirmed" is off. One that is ready for pickup stays 15 days |
| When a mailbox is added or read again, look back | 14 days | |
| Keep a list of the ignored mails | on | See [Ignored mails](#ignored-mails). Off on an installation from before 0.5.0-beta.8, until it is turned on |

The settings to turn on or off can change at any time, and apply at once to the parcels already known. Only the notifications already sent, or not sent, stay as they were.

Carriers are asked more or less often depending on the parcel, to avoid being blocked: every 15 minutes when it is out for delivery, 30 minutes on its delivery day, an hour in transit, 2 hours when it is ready for pickup or just announced, and 6 hours when it is still only announced after 3 days. When a mail or an account says that the parcel is closer, or when its delivery day comes, the carrier is asked at this new pace without waiting for the former one. The **Refresh** button asks at once.

A mail that someone forwards to you counts too, such as the one of a gift or of an order made by your partner: its parcel gets the name of the shop, not of the person.

When a mailbox refuses the sign-in, Home Assistant asks you to sign in again: open the request in Settings, Repairs, or on the integration page, and only the password or the sign-in is asked, not the other settings. When several refuse, it asks for one after the other. Parcel Butler stops reading the mailbox until then, so as not to get the account blocked. The refresh button of the card tries once more.

Each mailbox has two buttons. **Check for new mails** reads at once those that arrived since the last reading, without waiting for the next one. **Read old mails again** also goes through those already read, for instance after a change of settings or for a parcel that was missed. This takes a few minutes when there are many mails: the card says so until it is over, and so does **Reading mails again** on the mailbox. It goes back as far as the last setting says, completes or corrects the parcels already listed and adds those that were missed. Until it is over, the list, the entities and the calendar do not move because of it: what it finds shows at the end, without the parcels that turn out to be delivered already, and an old one with a tracking number once its carrier has answered. Parcels you removed do not come back, except one that had no tracking number, if a later mail gives it. If you remove a parcel on its way, the other parcels of its order do not show either as long as they have no number; if you remove one already delivered, they do.

What several mails say about the same parcel is combined, whichever comes first and whichever mailbox it is in: the shop, the order, the number, the delivery day. This is only done when they give the same tracking number or the same order number, for every shop and carrier. An order number shorter than 8 characters only counts within the same shop, as many shops use the same ones. When in doubt, for example when an order comes in several parcels, nothing is changed: a shop that never gives an order number can then have several lines for the same parcel.

Every source completes the others:

- **Steps**: those of the carrier, plus those that your shop account gives before or after them. If the carrier does not answer or does not know the parcel, those of the account show instead.
- **Expected day**: the carrier's. When it gives none, or cannot be reached, the latest day given by a mail or an account.
- **Delivery**: when a mail or an account says first that a parcel was delivered, the carrier is still asked, for a day, for its last steps and the time.
- **Hours of the delivery**: from the carrier, an account or a mail. The mail that the carrier sends in the morning is often more precise than its site: the narrower or the more recent one shows.
- **Accounts**: when a mail says that a parcel without a number moves, the account of its shop is read at once, or 5 minutes after its last reading, without waiting for its turn. So it is for a parcel that an account already lists, at a shop or a carrier.
- **Pickup point**: its name and address, from the carrier, or else from the mail that says that the parcel has arrived there. The last day to collect it and the opening hours show when the carrier gives them.
- **Another carrier for the last part of the way**, as with many parcels from abroad: its steps join those of the first one, and the card names both. This is only done when the first carrier gives the number at the other one.
- **What is asked of you**: duties to pay, with their amount and the page to pay when the carrier gives them, a tax number, a document, an address or an appointment. The card says it in red, as it does for a parcel on its way back.

### Links in the mails of shops

Some shops give no number in their mail, only a button that leads to a tracking page. When the mail gives nothing else, Parcel Butler follows this link to find the number:

- The pages of AfterShip, Narvar, Sendcloud, parcelLab, ShipStation, 17TRACK and Shopify, among others, are understood, and the links that shops use to count clicks are followed. **The shop may then see that its link was opened**, as if you had clicked on it.
- A page that asks to sign in, as at Amazon, or to type the order number gives nothing: the number then comes from the mails of the carrier, from an [account](#shop-accounts), or by hand.
- At most 3 links of a mail are opened, and only addresses on the Internet, never those of the local network. If the number is not there yet, Parcel Butler asks again later.
- It needs the Parcel Engine app. With an engine that you [run yourself](#without-apps), only the links that contain the number are understood.

If a shop is missed, please open an issue with its name.

The card starts with the parcels to complete. Then come those in progress: to collect first, then out for delivery, then the others by expected day, orders that have not shipped yet included, and those without a day last. Delivered parcels end the list, the latest first.

Each parcel is named after what you ordered when it is known, with the shop and the carrier below. It comes from the mails of the shop, whichever it is, or from your Amazon or Vinted Go account. In a mail, an article is only recognized by its quantity, its item number or data meant for programs: many shops give one of these, in the mail that confirms the order or the one that ships it, but not all. Carriers do not know what is in a parcel. Without it, a parcel is named after the shop. If you gave it a name, that name comes first and what you ordered follows.

In the card, open a parcel to see its tracking number, its order and its history. **Open the mail** leads to the latest mail that says where it is, other than one about its insurance, with Gmail, Outlook, Fastmail and iCloud. For Gmail, it opens in the browser, on a computer or a phone. On a phone, a mail you have just moved to the trash, or back, leads to the inbox until the next reading of the mailbox. The button does not show on tablets. For Outlook, it opens in the browser too. If the mailbox was added before version 0.1.0-beta.9, reconfigure it to sign in again and allow the links. For iCloud, it only shows on an iPhone, iPad or Mac, and opens the Mail app, where the account must be set up. No link to a given mail is known for the other providers. **View the order** leads to the order at the shop, when its mail links to it. For Amazon, whose mails do not, the address is made from the order number. The shop may ask you to sign in. **Edit** changes the name of the parcel, its carrier or its number. Another carrier or another number starts the tracking afresh.

The interface and the card follow the language of your Home Assistant: English, French, German, Spanish or Italian, and English for any other. Corrections are welcome.

### Photo of the delivery

When the driver took a photo, it shows in the card when you open the parcel, and the image entity "Photo of the last delivery" shows the latest one. It also comes with the notification of the delivery, [on phones](#notifications).

It comes from your [Amazon account](#amazon), for the parcels that Amazon delivers itself, and from the "delivered" mail of:

| Sender | Where the photo is |
| --- | --- |
| Colissimo, Evri, Amazon | At an address that the mail gives: Parcel Butler downloads it from there, and the sender may see it |
| UPS, FedEx, Walmart | In the mail itself: nothing is downloaded |

- No other picture of a mail is ever opened: many only tell the sender that the mail was read.
- The photo is kept in your Home Assistant, and deleted when the parcel leaves the list. A backup made in between holds a copy, and a notification already received keeps its own.
- The address does not live long, 10 days at Colissimo. For a parcel already listed, use "Read old mails again" on the mailbox.
- A mail about several parcels gives no photo, as nothing says whose it is.

If a photo is missed, please open an issue, without the mail nor the photo.

### Gift mode

So as not to spoil a surprise, turn on **Gift mode** in the settings. What you ordered then shows nowhere: page, card, sensors, calendar, events and actions.

- The subject of the mails is hidden too, as it often names the article, and so are the buttons **Open the mail** and **View the order**. The tracking link only stays when it leads to the carrier's own page.
- The shop, the carrier, the tracking number, the order number, the steps and the names that you give yourself stay.
- To hide the shop as well, also turn on **Gift mode: also hide the name of the shop**. The parcel then goes by its tracking number, or else its carrier. Its order number is hidden, as it often tells the shop, and so are the photo of the delivery and the carrier when it is the shop itself, such as Amazon. In the steps, "…" replaces the name of the shop. The sensors of your shop accounts and the diagnostics still name the shops.
- It applies to every parcel. Turn it off to see everything again: nothing is lost, as Parcel Butler still knows the contents, to link the mails to the parcels.
- You can turn it on and off at any time, whenever the parcels arrived. The history of Home Assistant never keeps the contents or the shop, whether it is on or off, except for what was recorded before version 0.3.0-beta.10. Only the notifications already sent stay.

## The engine

Parcel Butler needs the **Parcel Engine** app, which queries the carriers. You install it, and Parcel Butler never changes your apps by itself: when something is needed, Home Assistant tells you in Settings, under Repairs, and you confirm.

| Message | What to do |
| --- | --- |
| The app is not installed | Follow the link, then press **Install** and **Start**. The page of the parcels says it too |
| App stopped | Submit to start it. To have Home Assistant start it again when it crashes, turn on **Watchdog** on its page |
| App to update | Submit: the version that your version of Parcel Butler needs is installed, after a backup of the app. You can also update from the list of updates |
| The engine waits for a setting | Submit to connect the browser to it, or to disconnect it, and restart it |

Parcels are still tracked with an older engine, until you update it. If you delete the integration, also uninstall the apps, from their pages.

### Carriers that require a browser

Some sites refuse anything but a real browser. For them, install a second app, **Parcel Browser**: [open its page](https://my.home-assistant.io/redirect/supervisor_addon/?addon=7bb59d6c_parcel_browser&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler), press **Install**, then **Start**, and confirm in the repairs that the engine may use it. When a parcel waits for this app, Home Assistant and the page of the parcels tell you. Uninstall it if you no longer want it. Expect about 3.5 GB of disk, 200 to 400 MB of memory when idle and up to 1 GB while it reads a page.

| | Carriers |
| --- | --- |
| Require it | Mondial Relay, DPD France, and abroad Azul Cargo, Costco Logistics, FM Transportes, GlobalPost, Kolay Gelsin, Loggi, Mandaê, OCASA, Poșta Moldovei, Stallion Express, toyou, Trendyol Express, Western Bid, Zoom |
| Use it when their site refuses a request | DHL (Germany), UPS, Chronopost, DPD Portugal, and others |
| Need a browser adapted to them, which this app is not | FedEx, USPS, SF Express, DPD Greece, J&T Express in Brazil and Malaysia, and others |

This list comes from the documentation of the engine. DHL refuses the questions of the engine, so the browser opens its tracking page and Parcel Butler reads what it shows, without the expected delivery day. A site can still refuse it, or change. Getting past such a check may also go against the terms of use of a site: using the browser is your choice, and you can uninstall it at any time.

### Without apps

On Home Assistant Container, run `ghcr.io/plhery/universal-parcel-scraper:0.1941.0` with Docker on your local network, and enter its address when you add the integration. Updating it is then up to you. For the carriers that require a browser, also run `ghcr.io/germondai/trawl:2.0.1` and give its address to the engine, in `FLARESOLVERR_URL`. Set `SCRAPER_PROVIDERS` to an empty value if you do not want the Universal Postal Union to be asked. Do not expose the engine to the Internet.

## Mail providers

| Provider | Sign-in |
| --- | --- |
| Gmail | [app password](#gmail) |
| iCloud, Yahoo, AOL, Fastmail | app password |
| Outlook, Hotmail, Live, Microsoft 365 | [Microsoft sign-in](#outlook-hotmail-and-live) |
| Anywhere: GMX, mail.com, Zoho, IONOS, OVHcloud, Gandi | password or app password, depending on the provider |
| Austria, Germany, Switzerland: A1, Bluewin, GMX, Infomaniak, IONOS, Posteo, STRATO, T-Online, Vodafone, WEB.DE | password or app password, depending on the provider |
| Belgium, Netherlands: KPN, Proximus, Ziggo | password or app password, depending on the provider |
| France: Bouygues, Free, La Poste, Orange, SFR | password or app password, depending on the provider |
| Ireland, United Kingdom: BT, Sky, Virgin Media | password or app password, depending on the provider |
| Italy, Portugal: Libero, SAPO, Tiscali, Virgilio | password or app password, depending on the provider |
| Czechia, Poland, Russia: Mail.ru, o2.pl, Onet, Seznam, WP, Yandex | password or app password, depending on the provider |
| Americas: AT&T, Bell, BOL, UOL | password or app password, depending on the provider |
| Asia, Oceania: Daum, Naver, NetEase, QQ, Telstra, Xtra | password or app password, depending on the provider |
| Any other IMAP provider | "Other", with the address of its server |

An app password is a separate password, created in the security settings of the mail account, for one app only. When the provider offers one, use it: the usual password is then often refused.

The list starts with the largest ones, then those of the country set in your Home Assistant. Some require turning IMAP on in their settings. Yahoo has the same server for all its addresses, such as yahoo.co.uk or yahoo.de, except in Japan. Their servers come from [Thunderbird's database](https://github.com/thunderbird/autoconfig) or their documentation.

Proton Mail and Tuta have no direct IMAP access: redirect your delivery mails to another mailbox.

### Gmail

Turn on 2-Step Verification in your Google account, then create an [app password](https://myaccount.google.com/apppasswords) and enter it in Parcel Butler. It gives access to the whole mailbox, which Parcel Butler opens read-only. It stays in your Home Assistant, and you can delete it on the same page at any time.

Google [does not offer app passwords](https://support.google.com/accounts/answer/185833) to some accounts: work or school accounts, Advanced Protection, or 2-Step Verification with security keys only. In that case, forward your delivery mails to another mailbox with a Gmail filter.

### Outlook, Hotmail and Live

Microsoft no longer accepts passwords over IMAP: you sign in on its page, with nothing to create.

1. In Parcel Butler, choose Outlook and enter your address.
2. Open the page it shows, enter the code and sign in. Microsoft asks whether Parcel Butler may read your mails over IMAP, and may say that its publisher is not verified.
3. Choose the [folders to read](#folders-to-read).
4. For the button "Open the mail", allow the links and enter a second code, with the same account. Microsoft then lets Parcel Butler see the list of your mails, without their content. You can also finish without the links.
5. If the mailbox refuses access, turn IMAP on in the Outlook.com settings, under Mail, Forwarding and IMAP.

Your Home Assistant talks to Microsoft directly, and the access stays there. You can withdraw it in [your Microsoft account](https://account.live.com/consent/Manage). A work or school account may need its administrator's approval. If it is refused, create an Outlook rule that **redirects** delivery mails to another mailbox read here. Prefer it to "forward", which replaces the original sender: a forwarded mail is read too, but its shop is then only known from the lines that the mail program copies above the text.

### Folders to read

Once the mailbox is signed in, Parcel Butler shows the list of its folders: pick the ones to read. `INBOX` is the main folder, already chosen. It is enough unless a rule or a filter moves your delivery mails to another folder. Folders inside another one, `INBOX` included, are not read with it: add each one.

To change the folders later, press the gear of the mailbox on the integration page, then **Choose the folders to read**. The password is not asked again.

The names are those that the mail server gives, and may differ from the ones your mail program shows:

| Provider | What to know |
| --- | --- |
| Gmail | Labels take the place of folders. `INBOX` includes the Promotions, Social and Updates tabs. To read the whole mailbox, archived mails included, pick `[Gmail]/All Mail` alone: it leaves out only the spam and the trash. The names that start with `[Gmail]/` follow the language of Gmail. Gmail can hide any label from the list, All Mail and Trash included: if one is missing, open Gmail on a computer, then Settings, **See all settings**, **Labels**, and tick **Show in IMAP** next to it. |
| Outlook | `INBOX` includes the Focused and Other tabs. Categories are not folders and cannot be read separately. |
| iCloud | Some names are in English, such as `Deleted Messages` for the trash. The mailboxes "On My Mac" are not at iCloud and cannot be read. |
| Fastmail | With labels instead of folders, `Archive` holds the mails without a label. |
| OVHcloud and some others | Folders are often inside `INBOX`, with a dot in between: `INBOX.Parcels`. |

No provider other than Gmail is known here to have a folder that holds the whole mailbox. With the others, add each folder that receives delivery mails.

A folder already chosen no longer shows in the list. If another one is still missing, its exact name can also be typed, as long as the mail server gives access to it.

### Change the password or the address

On the integration page, press the gear of the mailbox, then **Change the address, the password or the sign-in**. A password left empty stays as it is, except with another IMAP server: it has to be typed then, so that it is never sent to a server that it was not given for. With Outlook, this signs in again at Microsoft, which also allows the links to the mails if they were refused the first time.

## Shop accounts

Optional. An account adds to your mailboxes and does not replace them: what the shop and the mails say about a parcel is combined, when they give the same tracking number, order number or shipment. On the integration page, use **Add a shop account**. It is read about every 30 minutes, whatever the interval of the mailboxes, when a mail says that one of its parcels moves, or when you press **Read the account now** on its page, or **Refresh** for everything. It is then asked at most every 5 minutes: if you press too soon, a message says when to try again.

Neither shop offers an official access for this. Parcel Butler reads the same pages as you do, so a change on their side can stop it until an update. See [What has been tried](#what-has-been-tried).

### Amazon

Read this before you add the account:

- **The access covers your whole Amazon account**, not only your orders. It stays in your Home Assistant, and in its backups.
- **Your password stays between you and Amazon.** You sign in on Amazon's own pages, in your browser, with any two-step verification.

To add it:

1. Choose your Amazon site and enter the address of your account, then select the link to Amazon's sign-in page. A computer is easier than a phone, where the Amazon app can open instead.
2. Sign in as usual. If Amazon wants to check that you are not a robot, the answer is yours: a program cannot sign in there, and Parcel Butler does not try to.
3. Amazon ends on **a page that does not exist**. This is expected: copy its whole address, which contains `maplanding`, and paste it in Parcel Butler within a few minutes. Do not share this address.

Parcel Butler is then registered as a device, as the Alexa Devices integration of Home Assistant does. It shows as "Parcel Butler" among the devices of your account. It opens the list of your orders of the last 30 days (50 at most) and the tracking page of those that are not delivered yet. It keeps following an older order that is still on its way, once it has seen it, and opens the tracking page of an older parcel when a mail of Amazon leads to it.

Many parcels are delivered by Amazon itself. No carrier knows their number: their steps then come from the tracking page of Amazon.

For these parcels, Parcel Butler also shows what Amazon gives on that page:

- **The stops left before yours**, on the day of the delivery. As long as the driver is near, the page of these parcels is read about every 10 minutes, for 3 of them at most.
- **The photo of the delivery**, when the driver took one. It shows in the card when you open the parcel, and the image entity "Photo of the last delivery" shows the latest one. [Read more](#photo-of-the-delivery).

Sites: amazon.ae, .ca, .co.uk, .co.za, .com, .com.au, .com.be, .com.br, .com.mx, .com.tr, .de, .es, .fr, .ie, .in, .it, .nl, .pl, .sa, .se and .sg. Not Japan, whose accounts sign in differently. The expected day is understood in the [languages of the mails](#languages-and-countries).

### Vinted Go

Enter the address of your Vinted account. Vinted Go sends a mail with a link: copy the link without opening it, and paste it in Parcel Butler. There is no password.

Only the parcels that Vinted Go carries are found. A Vinted purchase sent with another carrier still depends on its mails, or on the number you add. The account is read at Vinted Go, the carrier, because Vinted itself offers buyers no access: its own is [for selected professional sellers](https://pro-docs.svc.vinted.com), and its site is protected against programs, a protection that Parcel Butler does not get past. The mails of Vinted give no order number, so the exact title of the article links them to the mails of Vinted Go and to the account. If two purchases on their way have the same title, nothing is combined.

### If a shop refuses

When a shop wants to check that you are not a robot, Parcel Butler does not get past it: it stops asking for 6 hours, even if Home Assistant restarts, and Home Assistant shows a repair. When the access is no longer accepted, Home Assistant asks you to sign in again, as for a mailbox. It must be the same account. Your mails are still read.

To withdraw the access, delete the account on the integration page: Parcel Butler also tells the shop to forget it, when it can be asked. For Amazon, check in the devices of your account that "Parcel Butler" is gone.

## Carrier accounts

> **Experimental.** None of these six accounts has been tried with a real one yet, only in simulations: signing in or reading the parcels may fail. Reports help, whether it works or not: [tell how it went](https://github.com/vifhlab/parcel-butler/issues/new?template=carrier_account.yml), without any personal data. See also [What has been tried](#what-has-been-tried).

Optional. Your own account at a carrier lists the parcels sent to you, so they arrive in Parcel Butler with their number, even when no mail gives it. It adds to your mailboxes and shop accounts: the same tracking number makes one parcel. On the integration page, use **Add a carrier account**. It is read as often as a shop account, and has the same **Read the account now** button.

For most of them, you sign in on the carrier's own page, in your browser, and answer any check yourself. The password never comes to Parcel Butler. You then copy the address of the last page and paste it. Do not share this address. Airmee and Instabox have no password: they send you a code, that you enter in Parcel Butler.

None of these carriers offers an official access for this. Parcel Butler signs in to the service of their app or site, with its public identifier, and says for the rest that it is Home Assistant. The carrier can stop this at any time.

### DHL (Germany)

For the customer accounts of dhl.de. **DHL only answers in Germany**: your Home Assistant must be connected to the Internet from there. Accounts of DHL in other countries and of DHL Express are something else.

The address of the last page starts with `dhllogin://` and no browser shows it in its address bar, so you need a computer:

1. Open a new tab, press `F12` (on a Mac: `Cmd+Option+I`), choose **Network** and turn on **Preserve log** (**Persist Logs** in Firefox).
2. In this tab, open the sign-in page that Parcel Butler gives, and sign in. The page then seems to stop, which is expected.
3. Find the line that starts with `dhllogin:` and copy its **Request URL**, whole. Firefox does not list this line: select the last one, and copy the **Location** response header.
4. Paste it in Parcel Butler within a few minutes.

The account gives every step, in German, the expected time, and the pickup point once the parcel is there. These parcels no longer need the [browser app](#carriers-that-require-a-browser). Letters, archived parcels and those you sent are left out.

### InPost (Poland and Italy)

Choose the country of the account, open the sign-in page and sign in with your phone number. The address bar then shows an address that starts with `https://account.inpost-group.com/callback`: copy it whole and paste it.

The author of the program this is based on had not seen an Italian parcel yet, so Italy is the less certain of the two.

The account gives the locker and, in Poland, the last day to collect the parcel. Its steps are in English, as InPost names them. Parcel Butler never reads the code that opens the locker.

### PostNL (Netherlands and Belgium)

For the accounts of postnl.nl and postnl.be. Open the sign-in page and sign in as usual. The last page stays empty, which is expected: copy its whole address, which starts with `https://www.postnl.nl/silent-renew`, and paste it.

The account gives every step, the expected time, the pickup point and the last day to collect the parcel. PostNL writes in Dutch if Home Assistant is in Dutch, and in English otherwise. The parcels you sent are left out.

### Swiss Post

For the SwissID account that you use at post.ch or in the Post app. You need a computer, as the last address does not stay in the address bar:

1. Open a new tab, press `F12` (on a Mac: `Cmd+Option+I`), choose **Network** and turn on **Preserve log** (**Persist Logs** in Firefox).
2. In this tab, open the sign-in page that Parcel Butler gives, and sign in. You end up on a page about the Post app, which is expected.
3. Type `callback` in the filter, choose the line that starts with `https://app.post.ch/mainapp/auth/callback` and copy its **Request URL**, whole.
4. Paste it in Parcel Butler within a few minutes.

The account gives the number, the sender, the expected day, the office where a parcel waits and whether duties are due. The steps come from the site of Swiss Post, which is asked too. If the account has several profiles, the private one is read. The parcels you sent are left out.

### Airmee (Sweden and Denmark)

Enter the phone number that you give to the shops, then the code that Airmee sends by SMS. The account gives every step and the hours of the delivery.

### Instabox (Sweden, Denmark, Finland, Norway, Netherlands, Belgium)

Enter the mail address or the phone number of your Instabox account, then the code that you receive. The account gives the state of each parcel, its expected time, the stops left before yours, and for a locker its address, its opening hours and the last day to collect. Parcel Butler never reads the code that opens the locker. Returns and the parcels you sent are left out.

Airmee and Instabox offer no way to withdraw an access: deleting the account makes Parcel Butler forget it, but does not cancel it on their side.

### Other carriers

Many were looked at. Their parcels are still found in your mails, or with the number you add.

- **UPS My Choice, FedEx Delivery Manager, La Poste and Chronopost**: no usable access to the list of an account was found.
- **Mondial Relay, DPD, Hermes, bpost, PostNord, Posti and USPS**: it would take keys taken from their app, passing for this app, or getting past a check against programs. Parcel Butler does not do this.

## Shops and carriers

Mails from any shop are read when they confirm an order or announce a shipment, whether it is in this list or not. These are recognized by name:

| Mostly in | Shops |
| --- | --- |
| Several countries | Amazon, eBay, AliExpress, Alibaba, Temu, SHEIN, Etsy, Vinted, Zalando, ASOS, H&M, Zara, Mango, Uniqlo, Nike, adidas, Decathlon, IKEA, Lidl, Carrefour, Costco, MediaMarkt, Leroy Merlin, ManoMano, Back Market, Rakuten, Veepee, Sephora, Zooplus, iHerb, Banggood, Action, Apple, Samsung, Google Store, Dell, HP, Lenovo |
| Austria, Germany, Switzerland | Otto, Kaufland, ABOUT YOU, Saturn, Thalia, Tchibo, Douglas, notebooksbilliger.de, Alternate, Conrad, Kleinanzeigen, Galaxus, Digitec |
| Belgium, Netherlands | bol, Coolblue, Wehkamp, HEMA, Marktplaats |
| France | Leboncoin, E.Leclerc, Cdiscount, Fnac, Darty, Boulanger, Showroomprivé, La Redoute, Castorama, Conforama, BUT, Maisons du Monde, Auchan, Intermarché, Cultura, Micromania, LDLC, Materiel.net, TopAchat, Rue du Commerce, Nocibé, Yves Rocher, Kiabi, Spartoo, Sarenza, Oscaro, Truffaut |
| Ireland, United Kingdom | Argos, Currys, John Lewis, Marks & Spencer, Next, Very, Boots, Screwfix |
| Italy, Spain | Unieuro, IBS, El Corte Inglés, PcComponentes, Wallapop |
| Northern and Eastern Europe, Turkey | Elgiganten, Elkjøp, Boozt, CDON, Verkkokauppa.com, Allegro, Empik, Alza, eMAG, Trendyol, Hepsiburada |
| Americas | Walmart, Target, Best Buy, The Home Depot, Lowe's, Wayfair, Newegg, Chewy, Macy's, Poshmark, Canadian Tire, Mercado Libre, Magazine Luiza |
| Asia, Oceania | Shopee, Lazada, Flipkart, Myntra, JB Hi-Fi, Kogan |

The engine's catalog lists more than 5,500 carriers, from all over the world: DHL, UPS, FedEx, DPD, GLS and InPost, the postal services of most countries, and carriers such as Evri, Hermes, BRT, SEUR, PostNord, Packeta, Chronopost, Mondial Relay, OnTrac, Purolator, Delhivery or YunExpress. Being listed does not mean it works yet: see [what has been tried](#what-has-been-tried). Some, such as Mondial Relay and DPD France, [require a browser](#carriers-that-require-a-browser). A carrier can change its site or block requests for a while: the card says so and Parcel Butler tries again.

**Parcels without a number**, as is common with Amazon, are shown unless you turn that setting off. An [Amazon account](#amazon) gives their number, and removes those delivered longer ago than you keep delivered parcels. They still move forward from the mails themselves: shipped, out for delivery, delivered.

### Orders that have not shipped yet

They come from the mails that confirm an order, and from your [Amazon account](#amazon). One order makes one line, even if it then ships in several parcels.

- **The mail has to give the order number**, or the title of the article for Vinted. Without it, nothing could link the order to its parcel, so it is not shown.
- **If the shipping mail does not repeat this number**, the parcel shows beside its order. Remove the order by hand, or let it leave by itself.
- **An order leaves the list** if a mail says that it was cancelled, or 30 days after its expected day, or after its mail if it has none. If it ships later, it comes back.
- **Groceries to collect by car** (Auchan Drive, Click & Collect and the like), **meals, tickets and downloads** are left out as far as the mail allows it, once they are ready too. The parcels of the same shops are still followed. One that still shows can be removed.

Mails already read before this setting existed are not read again by themselves: use **Read old mails again** on the mailbox.

### Languages and countries

Mails are read in the languages given at the top of this page. The words of another language are not recognized: only mails from a carrier, or with a word in one of these languages, are then read.

The country set in Home Assistant (Settings, System, General) helps where a mail can be read in two ways:

- **DPD, GLS, Hermes, GOFO, Correos** and others are another company in each country. The country of the shop and yours tell which one, when they agree. Otherwise, only the number tells, and the card may ask you to choose.
- **01/02** is a day of January in the United States, and of February almost everywhere else. If neither the shop nor your country tells, no expected day is shown.

## What has been tried

Parcel Butler is new, and has run on a few installations only. The rest was tried in simulations, with invented mails and answers. Reports help, whether something works or not: [open an issue](https://github.com/vifhlab/parcel-butler/issues), without any personal data.

| Part | Tried for real | Not yet |
| --- | --- | --- |
| Installation | Home Assistant OS | Other types of installation, with an engine [without apps](#without-apps) |
| Mailboxes | Gmail and Outlook, one mailbox each | The other providers |
| Mails | Real mails that other projects published, mostly German | The other languages, mostly tried on hand-written samples |
| [Links in the mails of shops](#links-in-the-mails-of-shops) | One mailbox, where no mail without a number had a link to a page that can be read: the shops ask to sign in or to type the order number | A link of a real mail that gives the number |
| [Photo of the delivery](#photo-of-the-delivery) | Mails of Colissimo | The other senders, which follow examples of other projects, and the photo of an Amazon account |
| Carriers | La Poste (Colissimo), Chronopost and Yanwen | The others, which the engine supports |
| [Carriers that require a browser](#carriers-that-require-a-browser) | Mondial Relay and DHL, one parcel each | The others |
| [Shop accounts](#shop-accounts) | One account each, on Amazon.fr and Vinted Go in France | The other countries, and the number of stops left at Amazon |
| [Carrier accounts](#carrier-accounts), experimental | | All six: DHL (Germany), InPost, PostNL, Swiss Post, Airmee and Instabox |
| Signing in again when Home Assistant asks | | Tried in simulations only |
| **Open the mail** | Computers and phones | Tablets, where the button does not show |
| Translations | | German, Spanish and Italian have not been reviewed by native speakers |

## When a source stops working

Shops and carriers change their sites without notice, and Parcel Butler may then find nothing in them. When a mailbox, an account or a carrier that worked can no longer be read, Home Assistant shows a repair.

- It shows after 24 hours and at least 4 failures in a row, so that a short outage does not disturb you. It goes away by itself once the source answers again, or for a carrier once no parcel waits for it.
- It counts as a failure when a site does not answer, gives something that cannot be read, or suddenly knows nothing of a parcel on its way. When no other source answers either, your connection is probably to blame, and nothing shows.
- It leads to a report on GitHub, already filled in with the name of the site, the versions and the last answer, but neither your address nor a tracking number. Nothing is sent before you submit it.

One change stays hard to notice: when a shop writes its mails in another way, its parcels may be missed without any failure. If a parcel does not show, please [report it](https://github.com/vifhlab/parcel-butler/issues).

## Diagnostics

To report a problem, attach the diagnostics: **Settings**, **Devices & services**, **Parcel Butler**, then **Download diagnostics** in the menu of the integration. The file can be downloaded even when the integration is turned off or did not start, with only the version and the settings.

- **What they hold**: the versions of the integration and of the apps, the settings, the state of the engine and its last error, the state of each mailbox, account and notification, and for each parcel its carrier, its stage, what is known of it and whether it is shown.
- **What they leave out**: tracking and order numbers, addresses, the postcode (only whether it is set), names of folders and phones, contents of the parcels and mail subjects. Only well-known shops are named, even with the [gift mode](#gift-mode).
- **What Home Assistant adds**: the time zone, the version and type of installation, the list of the custom integrations and the current repairs of Parcel Butler.

## Ignored mails

To find out why a parcel was missed, Parcel Butler can keep a list of the mails that gave none, with the setting **Keep a list of the ignored mails**. It holds those that seem to be about a parcel, or that come from a known shop or carrier. Any other mail leaves no trace in it, so a shop that is not known, with a subject that says nothing of a shipment, does not show there.

- **For each mail**: its date, the mail provider, the sender, the subject and the reason, never its text. The digits of long numbers are replaced with zeros, recognized codes and addresses with "…". A sender that is not a known shop or carrier is reduced to its domain. The last 500 mails are kept.
- **Download it**: open the settings of the integration, the link is at the top. It is for administrators and works for ten minutes.
- **Mails already received**: once the setting is on, **Read old mails again** on the mailbox adds those of the last days. A mail that is understood when it is read again leaves the list.
- **Clear it**: with the action `parcel_butler.ignored_mails` and its option `clear`, also for administrators. Turning the setting off keeps the mails already noted.

This file is apart from the diagnostics on purpose, as subjects of mails are personal, and it ignores the [gift mode](#gift-mode). Read it again before sharing it, and do not attach it as it is to a GitHub issue, which is public: copy only the lines that matter.

| Reason | Meaning |
| --- | --- |
| `subject_unknown` | Known shop or carrier, but nothing in the subject speaks of an order or a parcel. The mail was not opened |
| `subject_excluded` | The subject is about something else: invoice, review, return, promotion. The mail was not opened |
| `no_shipment` | The mail was read, but nothing in it says that a parcel is on its way |
| `unreadable` | The mail could not be read: its content is malformed, or the server refused to give it several times |
| `groceries_or_meal` | Meal delivered, or groceries to collect |
| `no_parcel_for_it` | News of an order or a parcel that is not in the list |
| `already_delivered` | Delivery of a parcel that was not in the list |
| `removed_or_finished` | Parcel removed from the list, or delivered earlier |
| `several_parcels` | The order has several parcels, and nothing tells which one the mail is about |
| `cancelled` | Cancellation of an order that is not waiting in the list |
| `too_old` | The delivery day passed too long ago |

## Notifications

![The window that adds a notification: who to tell, the steps to tell, and the reminder before the last day to collect a parcel.](docs/notifications.en.png)

On the integration page, use **Add a notification**. No automation to write: choose who is told, and of what. Add one per person if they do not want the same.

- **Send to**: the phones with the Home Assistant app, your other notification services, or the bell in the sidebar of Home Assistant.
- **Steps to tell**: out for delivery, ready to collect, action needed, problem, delivered and tracking number missing are on. Order confirmed, new parcel and every other step are off, as they come often. Every other step includes each new passage that the carrier gives, such as an arrival in another country or in a sorting centre, even when the parcel stays "in transit".
- **The reminder before the last day to collect a parcel**, on by default: the day before, from 9 am, or on the last day if it is only known then. It needs a carrier that gives this day, and several do not.

What to know:

- **A notification comes a little later than the step**, about 2 to 3 minutes. A parcel just found in the mails can turn out to be over, because its carrier or an account says so. Parcel Butler waits for the end of the reading and for the answer of the carriers about the parcels just found, then only tells what is still true. If they do not answer, it tells what it knows after 30 minutes. When "Read old mails again" or the first reading is cut halfway, nothing is told until a later one gets to the end.
- A delivery found more than 2 days late, and what you do yourself in Home Assistant, such as "Mark delivered", are not told.
- On a phone, each parcel has one notification, which the next one replaces, and pressing it opens the page of your parcels. The one of a delivery shows its [photo](#photo-of-the-delivery) when there is one: away from home, the phone must be able to reach your Home Assistant. On Android, their sound is set in the "Parcel Butler" channel of the app. The same goes for a group with only phones. For a group of your configuration file (YAML), say so with **The chosen services are groups of phones**, as Home Assistant does not tell who is in it. The other services, and a group that mixes them with phones, only get a title and a message: pressing it then opens the home page. So do two phones with the same name: give each its own name in the app.
- The [gift mode](#gift-mode) applies.
- **Send a test**, on the device of the notification, checks that it arrives. If a phone is removed from Home Assistant, a repair tells you.

For anything else, such as another text or a light that turns on, write an [automation](#automations).

## Automations

Everything can be done from the menus of Home Assistant, without a template, except to name a parcel in a message. The names below are those of the English interface.

### What to trigger on

| You want to act when | Use |
|---|---|
| Something happens to a parcel: each one counts, even if another is in the same case | The **Parcel** event, with the trigger "Event received" and the types you want (Home Assistant 2026.7 or newer) |
| There is, or there is no longer, a parcel in this case | The binary sensors **Parcel out for delivery**, **Parcel to collect**, **Action needed** and **Problem with a parcel**, from No to Yes, or as a condition |
| The driver comes soon | **Start of the next delivery window**, with the trigger "Time" and an offset, such as 30 minutes before. Only when the carrier or the shop gives hours |
| The driver is close | **Stops before delivery**, below 3 for example. With an [Amazon account](#amazon) only |
| A parcel will be sent back | **Days left to collect**, below 2 for example: 0 means that today is the last day. Only when the last day is known |
| There are many parcels | The counters: **In progress**, **Arriving today**, **To collect**, **To complete**, **Problems**, **Recently delivered** |

- For a binary sensor, choose from "No" to "Yes" in the trigger "State", which is `off` and `on` in YAML. With "to Yes" alone, the automation also runs when Home Assistant restarts while a parcel is in this case.
- Set the mode of the automation to "Queued": several parcels can be announced at once.
- "Parcel out for delivery" turns off at the end of the day, even if the carrier says nothing more.

The types of the event are `ordered`, `added`, `number_missing`, `status_changed`, `out_for_delivery`, `ready_for_pickup`, `action_needed`, `delivered` and `problem`:

- `problem` covers a missed delivery, an incident, a return, and a carrier that asks you for something, such as your postcode. The binary sensor and the counter leave this last one out: it is in **To complete**.
- `action_needed` tells that something is asked of you to get the parcel, such as duties: `action` in the data says what.
- `delivered` also covers a parcel that you went to get, at a pickup point or a locker: the card then says "Collected", and the data has `collected: true`.
- `number_missing` needs the setting "Show parcels without a tracking number".
- When a mailbox is read, each parcel is announced where it is now, not at every step it went through, and those delivered long ago are not announced.

### What to say

The event has the details of its parcel as attributes. The most useful ones:

| Attribute | Content |
|---|---|
| `display_name` | One name for the parcel: the one you gave, or what was bought, or else the shop |
| `carrier_name`, `shop` | The carrier and the shop |
| `status`, `place` | The last step, in the words of the carrier, and where |
| `expected_day` | The expected day, always as a date. `expected_from` and `expected_until` give the hours, when they are known |
| `pickup_point`, `pickup_until` | Where to collect it, and until when |
| `collected` | It was collected, not delivered at home |
| `number`, `url` | The tracking number, and the page of the carrier |
| `mailbox` | The mailbox that announced it, by its provider: `Gmail`, then `Gmail 2` for a second one |

The subject of the mail, the links to the mail and to the order, and the page of the shop are not in the attributes nor in the events, since version 0.5.0-beta.4: such a link may open an order without signing in, and any user or app that reads your entities would get it. The action `parcel_butler.get_parcels` gives them on request, as `subject`, `mail_url`, `order_url` and `url`, to automations and administrators. For another user they are empty, and `url` is the page of the carrier, unless **Show the mails and the orders to all users** is on.

All the sensors but those of the mailboxes and accounts have `names`, the list of the parcels that they are about. The [gift mode](#gift-mode) applies everywhere.

Two examples. The identifiers of the entities depend on the language of your Home Assistant.

```yaml
# Each parcel delivered
mode: queued
triggers:
  - trigger: event.received
    target:
      entity_id: event.parcel_butler_parcel
    options:
      event_type:
        - delivered
actions:
  - action: notify.notify
    data:
      message: "{{ state_attr('event.parcel_butler_parcel', 'display_name') }} has arrived"
```

```yaml
# Every evening, what remains to be collected
triggers:
  - trigger: time
    at: "18:00:00"
conditions:
  - condition: state
    entity_id: binary_sensor.parcel_butler_parcel_to_collect
    state: "on"
actions:
  - action: notify.notify
    data:
      message: "To collect: {{ state_attr('binary_sensor.parcel_butler_parcel_to_collect', 'names') | join(', ') }}"
```

The same data is also fired as a `parcel_butler_event` event, with its type in `type`, for any version of Home Assistant:

```yaml
triggers:
  - trigger: event
    event_type: parcel_butler_event
    event_data:
      type: number_missing
actions:
  - action: notify.notify
    data:
      title: "{{ trigger.event.data.display_name }}"
      message: Shipped, but the tracking number is missing
```

Actions: `parcel_butler.add_parcel`, `update_parcel`, `remove_parcel`, `mark_delivered`, `refresh`, `get_parcels`, `ignored_mails`. The last one, and the field `tracking_url` of `update_parcel`, are for administrators.

## Your data

If you add a [shop account](#shop-accounts), Home Assistant keeps its address and an access token, and for each parcel its number, contents, order number and steps. They are only exchanged with that shop. The same goes for a [carrier account](#carrier-accounts), which is listed under your mail address or phone number on the page of the integration.

The [photos of the deliveries](#photo-of-the-delivery), from an Amazon account or from the mails, are kept as long as their parcel is listed. No other picture of a mail is opened.

Home Assistant stores passwords and tokens in its configuration, as for any integration: protect your backups. For mails that announce a parcel, only the subject, date, mail identifier, shop, order number, pickup point and tracking details are kept, with fingerprints of the references in the mails of carriers, to recognize an order number later. The tracking number, and the postcode if you give it, are only sent to the tracking sites the engine queries. When a carrier has no answer, the number alone is also sent to the Universal Postal Union, the organization of the world's postal services, unless you turn that setting off. No commercial tracking service is used, except to open the [tracking page of a shop](#links-in-the-mails-of-shops) that is hosted by one. When it starts, the optional browser asks a public service, such as ipify.org, for your public IP address, to set its time zone.

Every user of your Home Assistant can see the parcels on the page and the card. Only administrators see the subject of their mails and the links to the mail, the order and the shop, unless **Show the mails and the orders to all users** is on in the [settings](#settings): such a link may open an order without signing in. In a subject, "…" replaces the code to collect a parcel when it is recognized, which is not always the case. The same goes for the texts of the carriers. The logs, the devices, the attributes and the events name your mail provider, shop or carrier, and not your address nor your phone number. You can rename the devices.

The [list of the ignored mails](#ignored-mails), when it is on, stays in the `.storage` folder of Home Assistant, and so is part of its backups. It is never sent, and is deleted with the integration.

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

The shop and carrier accounts reuse code from [ha-amazon-orders](https://github.com/LordHenry76/ha-amazon-orders) (MIT), [aioamazondevices](https://github.com/chemelli74/aioamazondevices) (Apache-2.0), [ha-amazon](https://github.com/ha-parcel-integrations/ha-amazon), [ha-vinted-go](https://github.com/ha-parcel-integrations/ha-vinted-go), [ha-swiss-post](https://github.com/ha-parcel-integrations/ha-swiss-post), [ha-airmee](https://github.com/ha-parcel-integrations/ha-airmee), [ha-instabox](https://github.com/ha-parcel-integrations/ha-instabox), [ha-dhl](https://github.com/ha-parcel-integrations/ha-dhl), [ha-inpost](https://github.com/ha-parcel-integrations/ha-inpost) (MIT) and [ha-postnl](https://github.com/ha-parcel-integrations/ha-postnl) (MIT and Apache-2.0). Their notices are in [NOTICE.md](custom_components/parcel_butler/shops/NOTICE.md).

This project is not affiliated with Home Assistant, Nabu Casa, Peek, or any shop or carrier.

## Support the project

This project is made in spare time. To encourage what comes next: [Ko-fi](https://ko-fi.com/vifhlab).

A star on [the GitHub repository](https://github.com/vifhlab/parcel-butler) also helps others find the integration: the Marketplace and HACS sort their results by stars.

Another way to help for free is to let Home Assistant count installations: in Settings, System, Analytics, turn on "Basic analytics" then "Usage". Home Assistant then sends, anonymously, the list of integrations in use, and the total is [public](https://analytics.home-assistant.io/custom_integrations.json). The integration itself sends nothing.
