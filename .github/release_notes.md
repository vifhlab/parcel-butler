<!-- 0.6.0-beta.3 -->
**New in 0.6 beta 3**: "Read mails again" shows that it is at work. It can take a few minutes, and nothing told it. The card now says so until it is over, and so does the new entity "Reading mails again" of the mailbox.

- **Old orders are no longer announced** when this reading is cut halfway: notifications wait until every mail is read.
- When many mails are read at once, the engine may ask to slow down. Parcel Butler now waits a minute and goes on, instead of saying that the engine does not answer.

**To do if someone who is not an administrator uses the buttons "Open the mail" and "View the order"**: turn on **Show the mails and the orders to all users** in the settings. From this version, only administrators see these buttons and the subject of the mails, as such a link may open an order without signing in. Everyone still sees the parcels.

**Signing in again is simpler**: when a mailbox or an account refuses the sign-in, Home Assistant asks for it and leads to the right one, with only the password, the code or the link to give. This was only tried in simulations: please [tell if it does not work](https://github.com/vifhlab/parcel-butler/issues).

Also in beta 3, your data is better kept:

- **Your mail address and phone number no longer name the devices**, nor show in the attributes and the events, which every user of Home Assistant can read: a mailbox is now "Gmail", then "Gmail 2" for a second one. The names that you gave and the identifiers of your entities stay. **To check** if an automation of yours reads the attribute `mailbox`: it no longer has the address.
- **A mailbox that refuses its password is left alone** until you sign in again, so as not to get the account blocked. Refreshing the parcels tries once more.
- The codes to collect a parcel are also hidden in the texts of the carriers, when they are recognized.
- Only an administrator can answer a carrier that asks for its tracking link.

**New in 0.6 beta 2**: the photo of the delivery, from your mails.

- When the driver took a photo, it is now read in the "delivered" mails of **Colissimo, Evri, Amazon, UPS, FedEx and Walmart**, and shows when you open the parcel. No other picture of a mail is opened, and the photo is deleted with the parcel. [Read more](https://github.com/vifhlab/parcel-butler#photo-of-the-delivery).
- **It comes with the notification** of the delivery on phones, which no longer ends with a full stop.
- For the parcels already listed, use "Read mails again" on the mailbox.

Only the mails of Colissimo were checked with real ones. If a photo of another sender is missed, please [report it](https://github.com/vifhlab/parcel-butler/issues), without the mail nor the photo.

**New in 0.6 beta 1**: a review of the whole code, for a more reliable tracking.

- **To do**: update the Parcel Engine app, that Home Assistant offers under Settings, Repairs. A link in a malicious mail could have made it send a request to a device of the home network.
- **One malformed mail no longer blocks a mailbox**, nor one odd answer of a carrier the tracking of the other parcels.
- **Mails with large attachments** (over 1.5 MB) are now read. For those already received, use "Read mails again" on the mailbox.
- A mail server that is busy for a moment no longer shows as a wrong password.
- Lighter: carriers are asked up to three at a time, Gmail gets fewer requests, nothing is written to the disk without any news, and the card only works when its parcels change.

[All the corrections](https://github.com/vifhlab/parcel-butler/blob/dev/CHANGELOG.md).

**New in 0.5 beta 9**: shipping mails in French whose subject only says "Confirmation d'envoi", such as those of Alternate, are now read. They were ignored, and the parcel only showed with the first mail of the carrier. A parcel that "will soon be handed to the carrier" now shows as "Ordered", and a delivery put off by 48 hours gives a new expected day. For the mails already received, use "Read mails again" on the mailbox.

**New in 0.5 beta 8**: more complete diagnostics, to find the cause of a problem faster. They now hold every setting, why the engine does not answer, and whether each parcel is shown or kept aside. Still no tracking number, address nor mail subject. [What they hold](https://github.com/vifhlab/parcel-butler#diagnostics).

Also new, a **list of the ignored mails**, to find out why a parcel was missed: date, sender, subject and reason, never the text. **To do on an existing installation**: turn on "Keep a list of the ignored mails" in the settings, then use "Read mails again" on the mailbox. The link to download the list is at the top of the settings. Subjects of mails are personal: read the file again before sharing it. [Read more](https://github.com/vifhlab/parcel-butler#ignored-mails).

**New in 0.5 beta 7**: a more neutral wording in French, German, Spanish and Italian, in the settings, the card, the notifications and the French documentation. Nothing else changes, and there is nothing to do.

**New in 0.5 beta 6**: you now install and update the two apps yourself, with one press each. Parcel Butler no longer changes anything in your apps without asking.

- **If you already have Parcel Butler, there is nothing to install again**: your apps and your parcels stay as they are.
- When an app has to be updated, started or connected, Home Assistant offers it under Settings, Repairs: submit, and it is done.
- **An app that is needed but not installed is told** in the repairs and above your parcels, with a link to install it.
- The setting "Use a browser" is gone: install the Parcel Browser app to use it, uninstall it to stop. [Read more](https://github.com/vifhlab/parcel-butler#the-engine).
- The **hours of the delivery given by a mail** ("today between 12:05 and 14:05") now show on the card and in the sensors. Only the day was read until now. The mail of the carrier is often more precise than its site. For a mail already received, use "Read mails again" on the mailbox.

On the card, the day of a parcel now always stays on the right.

**New in 0.5 beta 5**: on Android, the Home Assistant app no longer seems to close after you pressed a notification of Parcel Butler, then a link such as "Open the mail". This is a way around a [known defect of the app](https://github.com/home-assistant/android/issues/7997). If it still happens after the update, force the app to stop once in the settings of Android, then open it with its icon.

**New in 0.5 beta 4**: your data is better kept, and Parcel Butler no longer relies on internal parts of Home Assistant.

- **To do if a notification goes to a group of phones of your configuration file (YAML)**: open it with "Reconfigure" and turn on **The chosen services are groups of phones**. Until then, pressing the notification opens the home page. Groups made in the interface are not concerned.
- **The subject of the mails and the links to the mail, the order and the shop** are no longer in the attributes of the sensors nor in the events. The page and the card look the same. If an automation of your own reads them, use the action `parcel_butler.get_parcels`. [Read more](https://github.com/vifhlab/parcel-butler#what-to-say).
- The code to collect a parcel is hidden in the subject of its mail when it is recognized, and the logs no longer hold your mail address.

**New in 0.5 beta 3**: a long list of articles takes half the room or less in an open parcel. It keeps the first articles, about 350 characters, and "…" says that there are more. The parcels already listed get shorter by themselves.

**New in 0.5 beta 2**: two corrections after trying beta 1 at home.

- **Pressing a notification opens your parcels**, also when it is sent to a group of phones. It opened the home page.
- "Parcel to collect", "Action needed" and the two others show **Yes or No** instead of On or Off. Automations are not affected.

**New in 0.5 beta 1**: notifications without writing an automation, and entities made for your own automations.

- On the integration page, use **Add a notification**: choose the phones and the steps. Out for delivery, ready to collect, action needed, problem, delivered and tracking number missing are on. Add one per person.
- **A reminder before the last day to collect a parcel**, when the carrier gives this day.
- Notifications come 2 to 3 minutes after the step, or later while mails are read: a parcel that shows and goes again during "Read mails again" is not told. [Read more](https://github.com/vifhlab/parcel-butler#notifications).
- **For your own automations**: binary sensors such as "Parcel to collect" and "Action needed", the start of the next delivery window, the days left to collect, and one name for each parcel, `display_name`. [Which one to use](https://github.com/vifhlab/parcel-butler#automations).

If you already have an automation that sends these notifications, turn it off or you will get both.

**New in 0.4 beta 7**: a long list of articles shows whole.

- When you open a parcel, **what you ordered** is no longer cut in the middle of a word, whatever the shop. A very long list loses its last articles, and "…" says so.
- For a parcel already listed, use "Read mails again" on the mailbox. An Amazon account completes its own parcels.

**New in 0.4 beta 6**: a review of every screen, to make them clearer.

- After the installation, the window to **add your first mailbox** opens by itself, on the versions of Home Assistant that allow it. Without a mailbox, the empty page says what to do.
- On the card, **Mark delivered** asks for a confirmation, an error shows beside the button you pressed, and the refresh button turns while it works.
- **An open parcel is lighter**: the links come first, and what changes the list is apart. The address of the pickup point stands out.
- The **calendar** names parcels as the card does, by what was bought when it is known. If an automation reads the title of its events, check it. Its state no longer says "Delivery today" once the parcel is there.
- **More mails are read**: those that only say "follow your shipment" with a number to click on, and those that someone **forwards** to you, now listed under the name of the shop. For the mails already received, use "Read mails again" on the mailbox.

**New in 0.4 beta 5**: Home Assistant tells you when a source stops working.

When a mailbox, an account or a carrier that worked can no longer be read for 24 hours, a **repair** shows, with a link to report it here. Until then, a site that had changed could look like a site with no parcel. It goes away by itself once the source answers again. [Read more](https://github.com/vifhlab/parcel-butler#when-a-source-stops-working).

**New in 0.4 beta 4**: three details on the display.

- A parcel carried by **Cainiao** no longer mentions AliExpress when it comes from another shop.
- **Open the mail** leads to the shipping mail rather than the one about the insurance. For a parcel already in the list, use "Read mails again" on the mailbox.
- **Photo of the last delivery** shows its icon as long as there is no photo.

**New in 0.4 beta 3**: an **Edit** button on each parcel of the card, to change its name, its carrier or its number, and many corrections after a review of how all the features work together.

- **Carriers that ask for your postcode**, such as Mondial Relay: the card now takes your answer. If a parcel was waiting for it, type your postcode again.
- **Orders in several parcels**: the next parcel shows even when the first one was delivered and has left the list.
- **Correcting a carrier or a number** starts the tracking afresh, even for a parcel wrongly shown as delivered.
- Two shops that use the same short order number are no longer mixed, and the repair about the engine goes away by itself.

[All the corrections](https://github.com/vifhlab/parcel-butler/blob/dev/CHANGELOG.md).

**New in 0.4 beta 2**: the diagnostics tell what the links in the mails of shops gave, without their address. If a shop gives no number in its mail and its parcel is not found, please [attach them to your report](https://github.com/vifhlab/parcel-butler/issues).

**New in 0.4 beta 1**: more from each source, and three more carrier accounts.

- **Shops that give no number in their mail**, only a button to a tracking page (AfterShip, Narvar, Sendcloud, parcelLab, Shopify and others): Parcel Butler follows the link to find the number. The shop may see that its link was opened. Use "Read mails again" on the mailbox for the mails already read.
- **Parcels handed over to another carrier**, as from abroad: the steps of both show together.
- **What is asked of you**, such as duties to pay, shows in red on the card, with the amount and the page to pay when the carrier gives them. Automations get a new event, `action_needed`.
- **Pickup points** show their opening hours when the carrier gives them.
- **Amazon**, for the parcels that it delivers itself: the stops left before yours, and the photo of the delivery.
- **New carrier accounts**: Swiss Post (SwissID), Airmee (Sweden, Denmark) and Instabox (Nordic countries, Netherlands, Belgium). On the integration page, use **Add a carrier account**.

**All of this was only tried in simulations**, not with real parcels or accounts. Please [tell what works and what does not](https://github.com/vifhlab/parcel-butler/issues), with the diagnostics and without personal data.

All the settings now show when you add the integration, and no longer only the postcode.

"Use a browser for carriers that require one", such as Mondial Relay and DPD France, is now on by default for new installations on Home Assistant OS. It takes about 3.5 GB of disk and installs in the background: turn it off when you add the integration if you do not want it. **If you already have Parcel Butler, nothing changes**: turn it on in the settings if you want it.

**New in 0.3 beta 10**: a **gift mode**, so as not to spoil a surprise. Turn it on in the settings: what you ordered then shows nowhere, neither on the card nor in sensors, calendar and events, and the links to the mail and the order are hidden. A second setting also hides the name of the shop. Both are off by default. You can turn them on and off at any time, whenever the parcels arrived. [Read more](https://github.com/vifhlab/parcel-butler#gift-mode).

The other settings to turn on or off no longer depend on when a parcel arrived either: from this version, changing them also applies to the parcels already known.

Also in beta 10: the expected day and the last day to collect stand out on the card, with the hours that Chronopost gives. A parcel from a pickup point or a locker ends as "Collected", no longer as "Delivered" (automations on `delivered` still work).

The day given by a shop, such as Amazon, is no longer lost when the carrier takes back its own. One already lost comes back at the next reading of the account.

**New in beta 9**: the stage of each parcel stands out on the card, as a coloured label. It is filled when the parcel arrives today, waits for you or has a problem.

A parcel that Amazon has already moved no longer shows "being prepared by the sender" as its latest news, only because the carrier does not have it yet.

**New in beta 8**: a clearer card, which says what you ordered.

- Each parcel has its own frame, and an open one stands out, with its history as a timeline.
- What you ordered is the name of the parcel, with the shop and the carrier below. A name that you gave stays first.
- It is now read in the mails of any shop, when they give it with a quantity, an item number or data meant for programs. If a name is wrong or missing, please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.
- Use "Read mails again" on the mailbox for the parcels already listed. It reads every folder set for that mailbox.

**New in beta 7**: your **PostNL** account, for the Netherlands and Belgium. On the integration page, use **Add a carrier account**. The last page of the sign-in stays empty, which is expected: paste its address.

**It has not been tried with a real account yet.** If you have one, please [tell whether it works](https://github.com/vifhlab/parcel-butler/issues), with the diagnostics and without personal data.

Everything that the carrier accounts give was also compared with what reached the parcel:

- The hours of the delivery show on the card when a carrier gives them, not only the day.
- The DHL and InPost accounts now give the pickup point, and InPost its steps and the last day to collect.
- A delivery put off by the carrier no longer stays "out for delivery".

**Fixed in beta 6**, after trying beta 5 at home:

- The mail of Mondial Relay that says that a parcel is available was not understood. Its state and pickup point are now read, and "Open the mail" leads to it. Use "Read mails again" on the mailbox for the parcels already listed.
- "Read mails again" no longer announces, as a parcel without a number, one that your Amazon account already said was delivered.

**Since beta 5**: nothing that a source says of a parcel should be lost anymore. Mails, accounts and carriers complete each other.

- The steps given by your Amazon account show for every parcel, together with those of the carrier, or instead of them when it does not answer.
- The expected day follows the latest news. It used to stay the first one given when the carrier gave none.
- Your Amazon account is read beyond the first ten orders, and orders older than 30 days are still followed.
- After a delivery announced by a mail or an account, the carrier is asked for the last steps and the time.
- A parcel to collect shows its pickup point, and the last day to collect it when the carrier gives it.
- The contents of an Amazon parcel are read in the subject of its mails. Use "Read mails again" on the mailbox for the parcels already listed.
- Each shop account and carrier account has a **Read the account now** button. It asks at most every 5 minutes.
- Groceries to collect by car, such as Auchan Drive, are no longer taken for parcels. Remove by hand those already listed.

This was tried with one real Amazon account so far.

**Since beta 4**: orders that have not shipped yet are shown as "Ordered", and become parcels once they ship.

- They come from the mails that confirm an order, when they give its number, and from your Amazon account.
- An order leaves the list if a mail says that it was cancelled, or after 30 days without shipping.
- To leave them out, turn off "Show orders that have not shipped yet" in the settings. It is on for everyone, even if you have already saved the settings.
- Mails already read are not read again by themselves: use "Read mails again" on the mailbox to find the orders already placed.

Parcels are in a more useful order: those to collect first, then those out for delivery, then the others by expected day. Delivered parcels go from the latest to the oldest.

An Amazon parcel that your account says was delivered long ago now leaves the list at once. If Amazon does not give the day, the carrier is asked.

**Since beta 3**: parcels without a tracking number are now shown by default, and stay until a mail confirms the delivery or you remove them. To go back, turn off "Show parcels without a tracking number" and "Keep parcels whose delivery is not confirmed" in the settings. If you have already saved the settings, your own choices stay.

**Since beta 2**: carrier accounts combine better with the other sources, whatever comes first. The shop keeps its own name instead of the one of its warehouse, a mail read late no longer brings back a delivered parcel, and a wrong carrier is corrected.

**New in 0.3**: carrier accounts. Your own account at a carrier lists the parcels sent to you: they arrive by themselves, with their number, on top of your mails.

- **DHL (Germany)**, only if your Home Assistant is connected to the Internet from Germany. Its parcels no longer need the browser app.
- **InPost**, in Poland and Italy.
- **PostNL**, in the Netherlands and Belgium.
- On the integration page, use **Add a carrier account**. You sign in on the carrier's page, in your browser, then paste the address of the last page.

**None has been tried with a real account yet**: they were only tried in simulations. If you have one, please [tell whether it works](https://github.com/vifhlab/parcel-butler/issues), with the diagnostics and without personal data. [Read more, and why other carriers are not there](https://github.com/vifhlab/parcel-butler#carrier-accounts).

If you have none of these accounts, nothing changes for you.

**From 0.2 beta 9**: delivered parcels are kept for 5 days by default, instead of 3. If you have already saved the settings, your own value stays: change "Keep delivered parcels for" there.

**From 0.2 beta 8**: the mails of Vinted, those of Vinted Go and your Vinted Go account now make one parcel, linked by the exact title of the article. If two purchases on their way have the same title, nothing is combined.

**From 0.2 beta 7**: "Read mails again" no longer brings back an Amazon parcel that your account has already said was delivered.

**From 0.2 beta 6**: better reading of the mails of large shops. **Press "Read mails again" on each mailbox** to find what was missed.

- Amazon in Germany, Austria, Spain, the Netherlands and Poland: several shipping mails were not read at all.
- AliExpress and eBay: many mails were missed, and some parcels on their way were shown as delivered.
- The diagnostics tell which well-known shop each parcel comes from and whether a number was found, with nothing personal. Please attach them when you report a mail.

This was checked against real mails that other projects published, mostly German. None was found for SHEIN, Zalando and Etsy: your reports help most there.

**From 0.2 beta 5**: a receipt is no longer taken for a parcel on its way because it ends with "this mail was sent by the shop". Remove by hand those already listed.

**From 0.2 beta 4**: you sign in to Amazon on its own pages, in your browser, then paste the address of the last page, which does not exist. Amazon wants to check that a person is there, so the former form could not work. Parcel Butler no longer sees your password.

**From 0.2 beta 3**: made for everyone, not only for people in France.

- The expected delivery day is read in German, Spanish and Italian too, and in the usual mails in Dutch, Portuguese, Polish, Swedish, Danish and Norwegian.
- DPD, GLS, Hermes and others are the company of your country, and 01/02 is January 2 in the United States. Check that your country is set in Home Assistant, under Settings, System, General.
- Many more mail providers, carriers and shops of other countries.

Apart from German and English, these languages were mostly tried on hand-written mails: please report what is missed or misread, without personal data.

New in 0.2:

Connect your **Amazon** and **Vinted Go** accounts, to get the tracking numbers that their mails lack. Your mailboxes are still read: the accounts come on top.

- On the integration page, use **Add a shop account**.
- What the shop and the mails say about a parcel is combined only when it is certain: same tracking number, order number or shipment.
- Parcels that Amazon delivers itself are followed from its own tracking page.

**Before you add Amazon**: the access that Home Assistant keeps covers the whole account. [Read more](https://github.com/vifhlab/parcel-butler#shop-accounts).

The two accounts were tried with one real account each, on Amazon.fr and Vinted Go in France. The other countries of Amazon were only tried in simulations: please report problems, without personal data.

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen, Mondial Relay and DHL (Germany) answered, the last two through the browser app. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine, an app that you install. The [README](https://github.com/vifhlab/parcel-butler#install) has the links and the steps.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
