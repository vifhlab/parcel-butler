# Changelog

Notable changes of each version. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/). While the version starts with 0, behavior can change in a minor version; it is then stated at the top of that version.

## [0.6.4] - 2027-01-02

The integration is the one of 0.6.4-beta.1, only the version number changes. The apps are the same since 0.6.0. The section of the beta version below tells what changed since 0.6.3.

## [0.6.4-beta.1] - 2027-01-02

The apps do not change.

### Security

- When the server of a mailbox "Other" changes, the password has to be typed again. Until now, a password left empty was the saved one, which was then sent to the new server.

### Changed

- The page in the sidebar is called "Parcel Butler" in every language, instead of "My parcels". Its address does not change.
- A mail that says that a parcel moves also calls the account of a carrier that lists it, as it already did for the account of a shop.

### Fixed

- An Amazon mail with a broken link to the tracking page is no longer left out.
- The tracking page of an Amazon parcel that does not exist, or that leads to another site, is given up after three times. Until now, it was opened at each reading of the account.
- A tracking link is recognized again when its address looks like the one of an article at Amazon, at a shop that is not Amazon.
- A parcel whose dates cannot be read no longer stops the questions to the carriers about all the others.

## [0.6.3] - 2027-01-01

The integration is the one of 0.6.3-beta.1, only the version number changes. The apps are the same since 0.6.0. The section of the beta version below tells what changed since 0.6.2.

## [0.6.3-beta.1] - 2027-01-01

The apps do not change.

### Changed

- The six carrier accounts (DHL in Germany, InPost, PostNL, Swiss Post, Airmee and Instabox) are marked as experimental when adding one and in the README: none has been tried with a real account yet. A new issue template collects what works and what does not.
- When a mail says that a parcel moves, the shop account that lists it, or that should give its number, is read at once instead of up to 30 minutes later. An account is still asked at most every 5 minutes. The notification "Tracking number missing" waits for this reading, and so does "Delivered", for the photo.
- Accounts are read about every 30 minutes whatever the interval of the mailboxes. Until now, with mailboxes read every 4 hours, the accounts were too.
- When the account of a carrier cannot be read four times in a row, or asks for a check against robots, its parcels are followed on the site of the carrier until the account answers again.
- The mails and the accounts that wait for the engine are read a few minutes after it is back, without waiting for the next reading. Meanwhile, the accounts are no longer asked for nothing.
- With an Amazon account, a parcel that only a mail announced is completed even if it was bought more than 30 days ago: Parcel Butler opens the tracking page that the mail leads to. Until now, reading older mails again brought back parcels that stayed as "Number missing".

### Fixed

- A carrier is asked at the pace of the parcel as soon as a mail or an account brings it closer, or its delivery day comes. Until now, a parcel announced as out for delivery by a mail could wait up to 6 hours for the next question to its carrier, instead of 15 minutes.
- The reading of the mailboxes is no longer skipped when it falls during another one, such as that of an account.
- After a check against robots, the pause of 6 hours holds when Home Assistant restarts or the settings change. In both cases, an account read less than 5 minutes before is not read again at once.
- Pressing "Refresh" again before it is over no longer reads everything twice.
- An Amazon order of several articles ("Commandés : 2", "Pedidos: 2", "Ordinati: 2") is an order, no longer a parcel already sent. The order confirmations of Amazon in German, Dutch and Italian are no longer ignored.
- An article whose name speaks of tracking, such as "GPS Tracker", no longer passes for the link to the tracking page. Its parcel was then never matched with the Amazon account. "Read old mails again" corrects the parcels already listed.

## [0.6.2] - 2027-01-01

The apps do not change.

### Security

- A mail written for that purpose could keep Home Assistant busy for minutes, or for ever: some lines took endless time to read. Such lines are now read at once, and the length of what is read in a mail is limited, far above any real one.

### Fixed

- When an account at a shop or at a carrier gives a parcel that cannot be understood, the others are still read. Until now, one of them stopped the reading of the whole account.
- A parcel already removed or finished, that an account recognizes in a mail without a number, no longer comes back when the mails are read again.

### Changed

- The name of a phone to notify comes from its device in Home Assistant, no longer from the data of its app. Nothing changes in the notifications.

## [0.6.1] - 2026-12-31

The integration is the one of 0.6.1-beta.3, only the version number changes. The apps are the same since 0.6.0. The sections of the three beta versions below tell what changed since 0.6.0.

## [0.6.1-beta.3] - 2026-12-31

### Changed

- The page of the parcels uses the width of a computer or of a tablet held sideways: the parcels stand in two columns. So does the card, when it has that much room on a dashboard.
- On the page, the bar at the top stays in place when the list scrolls, so the menu of Home Assistant remains at hand on a phone or a tablet. It also leaves room for the clock and the camera of the phone.
- On touch screens, the buttons and the fields of the card are a little taller.

### Fixed

- In a narrow card, such as half a column of a dashboard, the name of a parcel could vanish and the right side be cut off. The stage now goes under the name, which keeps the whole line, and the details fit. Small phones get the same layout.
- "Read old mails again" also completes the articles of a parcel that was first known by the mail of its order. Until now it only completed those announced by the very mail that ships them. The articles that a shop account gives stay as they are.

## [0.6.1-beta.2] - 2026-12-31

### Fixed

- An order already finished no longer comes back as "Number missing" when the mail that gave its tracking number can no longer be read: deleted, or in a folder that is not read any more. Until now, only the number was remembered as finished, not the earlier mail of the shop that announced the parcel without it.
- An article is found when its size stands below its name, on a line of its own ("7 kg", "12 x 85 g", "Pack of 3", "XL"). Until now it was left out of the contents, so a parcel of zooplus with two articles could show only one. When the line below only counts the article again ("1 feather duster"), the name is shown instead of that line. "Read old mails again" completes the parcels already listed.

## [0.6.1-beta.1] - 2026-12-31

### Added

- A button "Check for new mails" on each mailbox. It reads at once what has arrived since the last reading, without waiting for the next one.

### Changed

- The button "Read mails again" of the mailboxes is now "Read old mails again": it looked like a simple refresh, while it goes through the mails of the last days again. In French, Spanish and Italian, the button of the accounts now says that it refreshes the account, as it only reads what is new. The identifiers of the existing entities do not change, nor do the automations.
- Adding a mailbox asks for the sign-in first. The folders come next, picked in the list of those of the mailbox, instead of typed by hand with their exact names.
- Editing a mailbox no longer asks for the password to change the folders. The password, the address or the sign-in are changed apart, and a password left empty stays as it is. With Outlook, changing the folders no longer asks for a new code.
- The README tells what to know about the folders of each provider in one table, instead of how to write their names.

### Fixed

- A notification with "Every other step" now also tells each new passage that the carrier gives while the parcel stays at the same stage, such as its arrival in the country when it was already "in transit". Until now only a change of stage was told. The events for automations do not change.
- "Read old mails again" no longer makes "To complete", "In progress" and the other entities, the calendar and the card move while it is at work. The parcels already listed stay as they were until the end. Those that it finds show at the end, without the ones already over; an old one with a tracking number waits for the answer of its carrier.

## [0.6.0] - 2026-12-31

First stable version. The integration and the apps are those of 0.6.0-beta.3: only the version number, the documentation and one count of the diagnostics change. The sections of the beta versions below tell how each part came.

### Changed

- The link to the French documentation stands out, at the top of the README.
- The README no longer asks to allow pre-release versions. It tells which links in the mails of shops give no number: those to a page that asks to sign in or to type the order number.
- The diagnostics also count the mails of shops that lead to a tracking page. Until now they only counted those with any link, which looked as if the links had been opened for nothing.

## [0.6.0-beta.3] - 2026-12-31

### Added

- While "Read mails again" is at work, which can take minutes, the card says so, and a new entity of the mailbox, "Reading mails again", is on.
- When a mailbox or an account refuses the sign-in, Home Assistant itself asks to sign in again, and leads to the right one: only the password, the code or the link is asked, not the other settings. This replaces the repairs of Parcel Butler, which only told where to go. If several refuse, one is asked after the other. An account must be signed in again with the same one, so that parcels do not mix.
- A setting "Show the mails and the orders to all users", off by default.

### Changed

- **Only administrators now see the subject of the mails and the links to the mail, the order and the shop**, on the card and in the answers of the actions: such a link may open an order without signing in. Turn on "Show the mails and the orders to all users" to let everyone see them, as before. The parcels themselves still show to everyone, and automations are not affected.
- The README says in one place what has been tried for real and what has not.
- The mailboxes and the accounts are named after their provider, shop or carrier ("Gmail", then "Gmail 2"), and no longer after your mail address or phone number, in the devices, the repairs, the attribute `mailbox` and the events: every user and app of Home Assistant can read those. The page of the integration still shows the address. A name that you gave to a device stays, and so do the identifiers of the existing entities.
- The field `tracking_url` of `parcel_butler.update_parcel` is for administrators, as the engine opens this address. Automations are not affected, and anyone can still add a parcel by its link, which is only read.
- The address of the last page of a sign-in and the codes received are hidden while they are entered.

### Fixed

- A mailbox that refuses its password is no longer tried at every reading, which could get the account blocked. It is read again after a new sign-in, or when you refresh the parcels.
- Entering the same password again, after a provider had refused it for a while, has the mailbox read again. It stayed aside.
- The codes to collect a parcel are also hidden in the texts of the carriers, when they are recognized.
- The part that looks after the apps is no longer loaded in a way that could hold Home Assistant up for a moment.
- Pressing "Read mails again" twice no longer reads everything twice.
- Old orders are no longer announced when "Read mails again", or the first reading of a mailbox or an account, is cut halfway. The later mails, which tell what became of these orders, were not read yet. What was found is now announced once everything is read, and only if it is still true. A restart of Home Assistant no longer leaves such a reading unfinished.
- Many mails read in a short time no longer make the engine pass for stopped, with a repair: Parcel Butler waits for the minute that the engine asks for, then goes on.

## [0.6.0-beta.2] - 2026-12-31

### Added

- The photo of the delivery is read in the mails of Colissimo, Evri, Amazon, UPS, FedEx and Walmart. It only came from an Amazon account until now, for the parcels that Amazon delivers itself. It is downloaded from the address of the photos of the sender alone, or taken in the mail, and no other picture of a mail is opened. Like the others, it is deleted with the parcel, and hidden when the gift mode hides the shop.
- On phones, the notification of a delivery shows its photo.

### Changed

- Notifications no longer end with a full stop.
- The entity "Photo of the last delivery" is also there without an Amazon account, as soon as there is a mailbox.

### Fixed

- When two entries turn out to be the same parcel, the photo of the delivery is no longer lost.

## [0.6.0-beta.1] - 2026-12-31

After a review of the whole code. **The Parcel Engine app has an update**, that a repair of Home Assistant offers.

### Security

- The address of a link in the mail of a shop is checked again when the connection is made. A malicious mail could have made the engine send a request to a device of the home network. Its answer was never given to anyone.

### Changed

- Carriers are asked up to three at a time, and no longer one after the other: a slow one does not hold the others. Each carrier is still asked about one parcel at a time.
- Fewer requests to Gmail: the conversations in the trash are looked for in one request, and no longer in one per parcel.
- Nothing is written to the disk when the mails bring nothing new.
- The card does nothing when an entity that is not its own changes, which is lighter on phones and tablets.
- The code that tracks the parcels is split into smaller files, with no visible change: the version before and this one gave the same results on more than 100,000 random cases.

### Fixed

- One malformed mail could block a whole mailbox: it was read again for ever, and those that followed never were. It is now put in the list of the ignored mails, with the reason `unreadable`.
- A date that does not exist, in the answer of a carrier, could stop the tracking of every parcel or empty the list.
- A mail server that refuses the sign-in for a moment, as too many programs are connected, no longer shows as a wrong password.
- Mails over 1.5 MB, with large attachments, were ignored without a word. Their text is now read.
- A mail that the server refuses to give is asked again, up to five times. It was lost.
- A carrier chosen while Parcel Butler was looking for it could be replaced by the one it found.
- When "Read mails again" stopped on an unexpected error, parcels without a number went back to "Pending".
- A parcel removed during the tracking is no longer asked to its carrier.
- A parcel expected today is asked every 30 minutes also when its carrier gives the time in another time zone.
- A source that stays out of order is told once in the log, and no longer at each try.

## [0.5.0-beta.9] - 2026-12-31

### Fixed

- The shipping mails of shops whose subject only says "Confirmation d'envoi", such as Alternate in France, were ignored. The parcel showed later, with the first mail of the carrier. "Read mails again" on the mailbox finds those already received.
- A mail that says that a parcel will soon be handed to the carrier, with its order and its number, was ignored. It now shows as "Ordered" until it leaves.
- A delivery put off "sous 48h" gives a new expected day.

## [0.5.0-beta.8] - 2026-12-31

### Added

- A list of the ignored mails, to find out why a parcel was missed: date, sender, subject and reason of the mails that gave no parcel, never their text, with the numbers masked. It is downloaded from the settings, by administrators, and is apart from the diagnostics as it is personal. The setting "Keep a list of the ignored mails" is on for new installations. **On an existing one it stays off until it is turned on**; "Read mails again" then adds the mails of the last days. The action `parcel_butler.ignored_mails` returns or clears the list.

### Changed

- The diagnostics are more complete: all the settings (the postcode only as set or not), why the engine does not answer, whether the browser is in use, how each mailbox signs in and how many folders it reads, when each account is read next, and whether each parcel is shown or kept aside by a setting. They still hold no number, address, folder name or mail subject.
- The documentation tells how to download the diagnostics and what they hold.

### Fixed

- The diagnostics can be downloaded when the integration is turned off or did not start. They gave an error.

## [0.5.0-beta.7] - 2026-12-31

### Changed

- The interface, the card and the notifications use a neutral wording in French, German, Spanish and Italian, and no longer speak to the reader directly. The French README too. Some settings lose a word: "Ton code postal" is now "Code postal". Nothing else changes.

## [0.5.0-beta.6] - 2026-12-31

### Changed

- **You install the apps yourself.** Parcel Butler no longer installs, starts, sets, updates nor removes Parcel Engine and Parcel Browser by itself. When you add the integration, it links to the page of the engine in your Home Assistant, then finds it. **If you already have them, they stay as they are and there is nothing to install again.**
- **App updates are confirmed.** When a version of Parcel Butler needs a newer app, a repair of Home Assistant offers to update it. The older engine still tracks your parcels until then. An app that stays stopped, or an engine that waits for a setting, is offered the same way.
- The setting "Use a browser for carriers that require one" is gone: the browser is used when the Parcel Browser app is installed. Uninstall this app if you no longer want it.
- Changing the setting of the Universal Postal Union asks to confirm, as the engine restarts. It is no longer in the form to add the integration, only in the settings.
- Deleting the integration leaves the apps: uninstall them from their pages.

### Added

- An app that is needed and not installed is told in the repairs and above the parcels, with a link to install it: the engine always is, the browser as soon as a parcel needs it.
- The diagnostics give the versions of the apps.

### Fixed

- The hours of the delivery given by a mail, such as "today between 12:05 and 14:05", are now read, and no longer the day only. Those in the mail of the carrier replace those of its site when they are more precise or more recent. Those of a shop fill in what the carrier does not give.
- The day of a parcel stays on the right of the card when the news before it is long, instead of going below on the left.

## [0.5.0-beta.5] - 2026-12-31

### Fixed

- On Android, pressing a notification opens the app among the recent apps. Until now it opened apart from them, because of a [known defect of the app](https://github.com/home-assistant/android/issues/7997): it then seemed to close as soon as a link, such as "Open the mail", opened another app.

## [0.5.0-beta.4] - 2026-12-31

### Changed

- **If a notification goes to a group of phones of your configuration file (YAML)**, open it with "Reconfigure" and turn on "The chosen services are groups of phones". Pressing the notification opens the home page until then. Home Assistant has no public way to know who is in such a group, and Parcel Butler no longer reads its internal data. Groups made in the interface are not concerned.
- **If an automation or a card of your own reads `subject`, `mail_url`, `mail_trashed` or `order_url`**, they are no longer in the attributes of the sensors, nor in the events. A link in a mail may open an order without signing in, and the subject may hold a code. In the same way, `url` is there only for the page of the carrier, and no longer for a page of the shop. The action `parcel_butler.get_parcels` still gives all of them. Nothing changes on the page and the card, which ask for them.
- A phone is found by the name that it has in the app. Two phones with the same name only get a title and a message, through their own notify entity: give each its own name.

### Fixed

- In the subject of a mail, "…" replaces the code to collect a parcel, when it is recognized.
- The logs name the mail provider, the shop or the carrier, and no longer the mail address or the phone number of the account.
- What a mail or a carrier says can no longer show as a link or an image in the notifications of the sidebar of Home Assistant.
- The time zone of an Instabox parcel is read without holding up Home Assistant, and the photo of a delivery is given up as soon as it is too large.

## [0.5.0-beta.3] - 2026-12-31

### Changed

- A long list of articles is shorter: beyond 350 characters, instead of 1,000, the last articles are left out and "…" says so. No article is cut in the middle. The parcels already listed get shorter by themselves after the update.

## [0.5.0-beta.2] - 2026-12-31

### Fixed

- Pressing a notification sent through a group of phones opens the page of the parcels, and no longer the home page. It also replaces the former one about the same parcel. This applies to the test too. A group that has something else than phones still only gets a title and a message.

### Changed

- "Parcel out for delivery", "Parcel to collect", "Action needed" and "Problem with a parcel" show "Yes" or "No". "Off" looked like a sensor that was turned off. Automations are not affected: the states are still `on` and `off`.

## [0.5.0-beta.1] - 2026-12-31

### Added

- Notifications, without writing an automation: "Add a notification", on the integration page, chooses who is told and of which steps. Phones with the Home Assistant app, notify entities and the other notification services are listed. On a phone, each parcel has one notification, which the next one replaces and which opens the page of the parcels.
- A reminder before the last day to collect a parcel, when the carrier gives it.
- A step is only told once mails, accounts and carriers have been read and nothing has changed for two minutes, and if it is still true: reading the mails again no longer has to mean false news. The events for automations are still sent at once.
- A button sends a test, and a repair tells when a phone or a service of a notification no longer exists.
- For your own automations, four binary sensors: "Parcel out for delivery", "Parcel to collect", "Action needed" and "Problem with a parcel". Until now, duties to pay had an event but no entity.
- Three sensors: "Start of the next delivery window", to act some time before the driver comes, "Days left to collect", and, with an Amazon account, "Stops before delivery".
- Each parcel, in the events, sensors and actions, has a `display_name`, the name the card shows, and an `expected_day` that is always a date: `expected` is sometimes a date and sometimes a time.
- The sensors have a `names` attribute, the list of the parcels they are about.
- The README says which entity to use for what, with examples.

## [0.4.0-beta.7] - 2026-12-30

### Fixed

- A long list of articles is no longer cut in the middle of a word, whatever the shop: it shows whole in the open parcel. Beyond 1,000 characters, the last articles are left out and "…" says so. The calendar keeps a short title. For a parcel already listed, the next mail that lists its articles completes it, or "Read mails again" does it at once; an Amazon account completes its own.

## [0.4.0-beta.6] - 2026-12-30

### Added

- After the installation, the window to add the first mailbox opens by itself, on the versions of Home Assistant that allow it. Without any mailbox or account, the empty page of the parcels says what to do, with a button.

### Changed

- "Mark delivered" on the card asks for a confirmation, like "Remove": it cannot be undone.
- The calendar names a parcel as the card does: by the name you gave, then by what was bought, then by the shop. An automation that reads the title of these events gets the new one.
- The calendar entity is on only while a parcel is still to come that day. It stayed on after the delivery, beside "Arriving today: 0". The delivered parcel stays in the calendar.
- On the card, a delivery of the day before shows "yesterday".
- The card is lighter. In an open parcel, the links to the sites and the mail come first, and "Edit", "Mark delivered" and "Remove" are apart, with an icon and no frame. The address of the pickup point stands out. A parcel that has not started no longer has an empty progress bar, and the name, the stage and the icons are on one line.

### Fixed

- An error on the card shows beside what was pressed, and no longer at the top of the list, out of sight on a phone.
- The refresh button of the card turns while it works. "Edit" closes the form when pressed again.
- A mail that only says "follow your shipment", with a number to click on, is now read, whatever the shop. It was ignored when it had neither a word such as "shipped" nor "tracking number" before the number.
- A mail that someone forwards to you is read as the one of its shop or carrier. The parcel had the name of the person as its shop, and the mails of a few carriers were ignored.
- On a phone, the field for a tracking number has its own line: its label was cut. The buttons of a parcel all have the same height, and the texts in red are easier to read on a dark theme.
- Emptying the name of a parcel shows the name that it will take.
- "Other (IMAP)", in the list of mail providers, is translated. The last reading of an account has its own icon.
- French: "Retirer un colis" could mean to collect it. The action is now "Enlever un colis de la liste", like the button.

## [0.4.0-beta.5] - 2026-12-30

### Added

- A repair tells when a source that worked can no longer be read: a mailbox, an account or a carrier. Until now, a site that had changed could look like a site with no parcel. It shows after 24 hours and at least 4 failures in a row, goes away by itself, and leads to a report already filled in, without personal data. The diagnostics hold the same information.
- An account whose answer no longer has the expected shape counts as a failure, no longer as an empty list. So does an empty list while one of its parcels is on its way, and a carrier that suddenly knows nothing of a parcel that it followed.

## [0.4.0-beta.4] - 2026-12-30

### Fixed

- A parcel carried by Cainiao shows "Cainiao", no longer "AliExpress / Cainiao": this carrier also brings the parcels of many other shops. The longer name stays in the list to choose from.
- "Open the mail" no longer leads to the mail about the insurance of a parcel when there is one about its shipping. For a parcel already in the list, use "Read mails again" on the mailbox.
- The entity "Photo of the last delivery" shows its icon as long as there is no photo.
- A mail server that sends a malformed list of folders no longer makes the reading of the mailbox freeze.

## [0.4.0-beta.3] - 2026-12-30

### Added

- An **Edit** button on each parcel of the card changes its name, its carrier or its number. The names of the carriers are suggested as you type.

### Fixed

- Many carriers, such as Mondial Relay, ask for your postcode in their own words. The card then showed these words in English, and your answer was refused. It now asks for the postcode, and takes it.
- When an order comes in several parcels, the next one shows even if the first one was delivered and has left the list, or if you removed it once delivered.
- A missed delivery, a parcel going back to the terminal or an incident now shows with an Instabox account.
- Two shops that use the same short order number no longer have their parcels mixed.
- Correcting the carrier or the number of a parcel forgets what the former one said: a parcel wrongly shown as delivered is tracked again.
- Changing the settings during a reading no longer announces the same thing twice, nor brings back an older list.
- The repair "The tracking engine does not answer" goes away by itself when the engine is back, even without any parcel to track.
- What a carrier asks for, such as duties, is also announced when its site is behind a mail. It goes away with the account that told it.
- A parcel handed over to another carrier, which was also listed on its own, is announced once.
- "Read mails again" says why when the mailbox cannot be read.
- On its delivery day, a parcel is followed more closely according to your time zone, and no longer to UTC.
- The steps of a parcel stay in order when their times are given in several time zones, the calendar no longer adds the day after the period asked for, and the card follows a change of language at once.
- The history of Home Assistant no longer keeps the name of the second carrier, which the gift mode may hide.

## [0.4.0-beta.2] - 2026-12-30

### Added

- The diagnostics tell whether the links in the mails of shops can be followed, how many mails had one, and what each kind of page gave. They hold no address.

## [0.4.0-beta.1] - 2026-12-30

### Added

- Swiss Post accounts (SwissID), Airmee accounts (Sweden, Denmark) and Instabox accounts (Sweden, Denmark, Finland, Norway, Netherlands, Belgium), among the carrier accounts. None has been tried with a real account yet.
- When the mail of a shop gives no number but links to a tracking page, such as those of AfterShip, Narvar, Sendcloud, parcelLab or Shopify, the link is followed to find it. The shop may see that its link was opened.
- A parcel handed over to another carrier is followed there too: the steps of both are put together, and the card names both.
- Duties to pay, a tax number, a document, an address or an appointment asked by the carrier show in red on the card, and send the new event `action_needed`. A parcel on its way back to its sender shows too.
- The opening hours of the pickup point, a note of the carrier about the delivery and whether a signature is needed.
- For the parcels that Amazon delivers itself: the stops left before yours, and the photo of the delivery, in the card and in a new image entity. The photo is kept in Home Assistant as long as the parcel is listed.

### Changed

- All the settings show when you add the integration, and no longer only the postcode. They can still be changed at any time.
- "Use a browser for carriers that require one" is on by default when you add the integration on Home Assistant OS. The browser takes about 3.5 GB and installs in the background, once the integration is added. If it cannot be installed, Parcel Butler works without it and says so in the repairs. Nothing changes if you already have the integration.

## [0.3.0-beta.10] - 2026-12-30

### Added

- Gift mode, off by default: what you ordered and the subject of the mails show nowhere, and the links to the mail and the order are hidden. A second setting also hides the name of the shop. Both can be turned on and off at any time, whenever the parcels arrived.

### Changed

- The history of Home Assistant no longer keeps the title, shop, contents, order, links and status of the "Parcel" event and of the calendar, so that the gift mode has nothing to hide there. Automations still get them.
- The settings to turn on or off no longer depend on when a parcel arrived. With "Keep parcels whose delivery is not confirmed" off, a parcel past its day is kept aside for 90 days instead of being forgotten, and shows again if you turn it back on. Turning on the browser or the Universal Postal Union asks again at once for the parcels that no carrier knew.
- The expected day and the last day to collect stand out on the card.
- The hours that Chronopost gives with the day are shown.
- A parcel that you went to get, at a pickup point or a locker, shows as "Collected" and no longer as "Delivered". For automations nothing changes: its stage and its event are still `delivered`, with `collected: true` added.

### Fixed

- The day given by a shop, such as Amazon, is no longer lost when the carrier takes back its own.

## [0.3.0-beta.9] - 2026-12-30

### Changed

- The stage of a parcel stands out on the card: a coloured label, filled when the parcel arrives today, waits for you or has a problem.

### Fixed

- A parcel on its way inside the network of a shop, such as Amazon, no longer shows "being prepared by the sender" as its latest news because the carrier does not have it yet.

## [0.3.0-beta.8] - 2026-12-30

### Added

- What you ordered is read in the mails of any shop, and no longer only those of Amazon and Vinted, when they give it with a quantity, an item number or schema.org data. Use "Read mails again" on the mailbox for the parcels already listed.
- The diagnostics say whether the contents of each parcel were found, without giving them.

### Changed

- The card is clearer. Each parcel has its own frame, and an open one stands out: colored frame and header, details set apart, history as a timeline.
- What you ordered shows without opening the parcel, when it is known. It replaces the shop as the name, unless you named the parcel yourself. The tracking number of these parcels, and of those you named, is now in the details.

## [0.3.0-beta.7] - 2026-12-30

Everything that each carrier account gives was compared with what reached the parcel.

### Added

- PostNL (Netherlands and Belgium) as a carrier account. It gives the steps, the expected time, the pickup point and the last day to collect. It has not been tried with a real account yet.
- The hours of the expected delivery show on the card when a carrier gives a window, or its days when it covers several. Automations find them in `expected_from` and `expected_until`.
- DHL account: the pickup point, once the parcel is there.
- InPost account: the steps, the locker, the day the parcel was collected and, in Poland, the last day to collect it.

### Fixed

- DHL account: a delivery day that you chose replaces the first one, and the live window of the delivery day replaces the planned one.
- DHL account: the time of the delivery is the one that DHL gives, instead of that of the last step.
- A parcel whose carrier account says that its delivery was put off, or that it is on its way back, no longer stays "out for delivery".
- An account that no longer gives the steps of a parcel does not erase those already known.

## [0.3.0-beta.6] - 2026-12-30

### Fixed

- A mail that only says "your parcel is available", as those of Mondial Relay, is now read as ready for pickup, with its pickup point. "Open the mail" then leads to it.
- "Read mails again" no longer announces, as a parcel without a number, one that the Amazon account already said was delivered.

## [0.3.0-beta.5] - 2026-12-30

What each source says of a parcel was compared with what was kept, for the mails, the accounts and the carriers.

### Added

- "Read the account now", a button on each shop account and carrier account. It reads this account alone, at most every 5 minutes, and says why when it cannot.
- The steps and the status given by an Amazon account show for every parcel, and no longer only for those that Amazon delivers itself. They complete those of the carrier, and replace them when it does not answer or does not know the parcel, or when there is no number.
- The name and address of the pickup point, and the last day to collect the parcel, when the carrier gives them. Otherwise the pickup point comes from the mail that says that the parcel has arrived there. Automations find them in `pickup_point` and `pickup_until`.
- What is in an Amazon parcel, from the subject of its mails, without an account.
- A mail that only gives a new delivery day for a known order is now read.
- When a mail or an account says first that a parcel was delivered, its carrier is still asked for its last steps and the time, for up to a day. Nothing is announced twice.

### Fixed

- "Refresh" could ask an account again at once when the engine did not answer. It now always waits 5 minutes.
- The expected day of a parcel with a number stayed the first one given, even if a later mail or the account changed it. The latest one now counts, unless the carrier gives its own.
- Amazon: orders after the tenth of the last 30 days were not read, and a parcel ordered longer ago was no longer followed.
- Amazon: the contents and the expected day are kept even when its state is not known to Parcel Butler.
- A parcel that an account says was delivered shows the day it was, when the account gives it, instead of the day it was read.
- A mail of the carrier now tells which carrier has a number that fitted several, or that no other one knew.
- A later mail completes the carrier and the tracking link of a parcel without a number.
- An answer of a carrier without any step no longer erases those already known.
- Groceries to collect by car, such as Auchan Drive, are no longer shown as orders or parcels. The parcels of the same shops still are. Remove by hand those already listed.

## [0.3.0-beta.4] - 2026-12-30

### Added

- Orders that have not shipped yet are shown as "Ordered", from the mails that confirm them, when they give the order number, and from an Amazon account. The order becomes a parcel once it ships. It leaves the list if a mail says that it was cancelled, or after 30 days without shipping. A new setting, "Show orders that have not shipped yet", on by default, keeps them aside instead. Mails already read are not read again by themselves: use "Read mails again".
- `ordered`, a new type of event and a new stage, for automations.

### Changed

- Order of the parcels, in the card and in the `parcels` attribute of the sensors: those to collect come first, then those
  out for delivery, then the others by expected day. A parcel to collect without a day used to end up at the bottom.
- Delivered parcels go from the latest to the oldest, instead of following the day they were expected.
- A parcel without a number leaves the list at once, without a notification, when your Amazon account says that it was delivered longer ago than you keep delivered parcels. If Amazon does not give the day, its carrier is asked with the number that Amazon gives. It used to be announced as delivered, and to stay for as long as you keep them.

### Fixed

- When the Amazon account was read before the mails, the mail of an order already delivered no longer adds it to the list if it lacks the link of its parcel. This only applies to orders in one parcel.

## [0.3.0-beta.3] - 2026-12-30

### Changed

- "Show parcels without a tracking number" and "Keep parcels whose delivery is not confirmed" are now on by default. A parcel without a number shows at once, and stays until a mail confirms the delivery or you remove it. This includes those already delivered without a mail to say so, found when a mailbox is added. If you have already saved the settings, your own choices stay.

## [0.3.0-beta.2] - 2026-12-30

How a carrier account combines with the mails, the shop accounts and the parcels added by hand, checked in every order of arrival.

### Fixed

- The name of the shop, from its mail or its account, is kept when the carrier account came first. Until then, the name that the sender gave to the carrier, often a warehouse, stayed.
- A mail read after the carrier account said that the parcel was delivered no longer brings it back as on its way.
- A parcel whose carrier was wrong, and never answered, takes the carrier whose account lists it.

## [0.3.0-beta.1] - 2026-12-30

### Added

- Carrier accounts: the parcels listed by your own account at DHL (Germany) or InPost (Poland, Italy) arrive by themselves, with their number. They add to the mails and to the shop accounts, and the same number makes one parcel. You sign in on the carrier's page, in your browser. Only tried in simulations so far, never with a real account.
- The parcels of a DHL account follow the steps and the expected time that it gives, without the browser app.

## [0.2.0-beta.9] - 2026-12-30

### Changed

- Delivered parcels are kept for 5 days by default, instead of 3. If you have already saved the settings, your own value stays: change "Keep delivered parcels for" there.

## [0.2.0-beta.8] - 2026-12-30

### Added

- Vinted: the mails of Vinted, those of Vinted Go and the Vinted Go account are combined into one parcel, whatever comes first. Their only common point is the exact title of the article. Nothing is combined when two purchases on their way have the same title, or when the account speaks of an earlier purchase.
- The title of the article is shown for Vinted parcels known from mails only.

## [0.2.0-beta.7] - 2026-12-30

### Fixed

- "Read mails again" no longer brings back, without a number, an Amazon parcel that your Amazon account has already said was delivered. One that came back this way leaves the list by itself.

## [0.2.0-beta.6] - 2026-12-30

The mails of the most used shops, checked for the first time against about 170 real mails, made anonymous and published by other projects. Most are in German, the others in English, Italian and Polish. To find the parcels missed so far, press "Read mails again" on each mailbox.

### Added

- The diagnostics tell, for each parcel, the shop and whether its tracking number and order number were found. Only the well-known shops are named, any other one is "other". The "Mail missed or misread" form asks for them.
- The number of the parcel is read in the subject of a shop, as AliExpress writes it: "Package 123: customs clearance started".
- AliExpress parcels move with the mails about customs, sorting center, departure and arrival in your country.
- Shops that write to an address made by "Hide My Email" of Apple are recognized.

### Fixed

- Amazon: "Versendet" and "In Zustellung" mails in Germany and Austria were not read at all, nor "En reparto" in Spain, "Onderweg" in the Netherlands and "Wysłano" in Poland.
- AliExpress and eBay: some parcels on their way were taken for delivered, because of the list of steps or the words "Delivered to:" before the address.
- eBay: "ORDER DELIVERED" and "ORDER UPDATE" mails were missed. The number of an article is no longer tried as a tracking number.
- Temu: the tracking number is found when the name of the carrier comes just before it.
- DHL, DPD, Hermes and Evri: more ways to say that a parcel is about to come, waits in a shop or was left at the chosen place.

## [0.2.0-beta.5] - 2026-12-30

### Fixed

- The receipt of an order is no longer taken for a parcel on its way because it ends with "this mail was sent by the shop". Parcels already listed for this reason can be removed by hand.

## [0.2.0-beta.4] - 2026-12-30

### Changed

- Amazon: you now sign in on Amazon's own pages, in your browser, then paste the address of the last page. Amazon asks a program to prove that it is not a robot, which only a person can answer. Parcel Butler never sees your password, and any two-step verification works, not only an authenticator app.

## [0.2.0-beta.3] - 2026-12-29

A review of the whole project for people outside France.

### Added

- Expected delivery day in German, Spanish and Italian mails. It was only understood in French and English. Also in Dutch, Portuguese, Polish, Swedish, Danish and Norwegian.
- Many more ways to say that a parcel was sent, is out for delivery, can be collected or was delivered, in the same languages.
- About 60 carriers recognized by the address of their mails, and as many by their name in the mail of a shop, on all continents.
- About 50 shops of other countries recognized by name.
- 32 mail providers of other countries. Those of the country set in Home Assistant come right after the largest ones.

### Changed

- DPD, GLS, Hermes, GOFO and Correos are another company in each country. Their name alone always meant the one of France, Germany or Spain. It now depends on the country of the shop and on yours. When they do not agree, only the number tells.
- In English mails, 01/02 was always read as February 1. It is January 2 for an American shop, and no day is shown when nothing tells.

### Fixed

- "Après-demain" was read as tomorrow, and an English day such as "5th January" was not read.
- Amazon: the days of the history were not read on the sites that write the month first, such as amazon.com.
- DHL Express was taken for the German parcel service of DHL.
- Phone numbers of other countries could be taken for a possible tracking number.

## [0.2.0-beta.2] - 2026-12-29

### Fixed

- Amazon: the sign-in stopped with "Amazon showed an unexpected page". It now follows the latest pages of Amazon: the address alone, then the password, then the code, with a passkey offered or several ways to get a code.

### Added

- Amazon sites of Australia, Brazil, India, Mexico, Saudi Arabia, Singapore, South Africa, Turkey and the United Arab Emirates.
- When Amazon shows a page that is still not known, the message and the log say which one, without personal data.

## [0.2.0-beta.1] - 2026-12-29

### Added

- Shop accounts, on top of the mailboxes: **Amazon** and **Vinted Go** give the tracking numbers that their mails lack. What a shop says is combined with the mails only when the tracking number, the order number or the shipment is the same. Parcels that Amazon delivers itself are followed from its own tracking page.
- A "Last read" sensor for each shop account, and repairs when a shop refuses the access or asks for a check.
- The contents of a parcel, when the shop gives them, in the card.

### Changed

- When an Amazon mail names a shipment, it is no longer combined with another parcel of the same order.

### Not tried yet

- No real Amazon or Vinted account was used: the pages were simulated.

## [0.1.0-beta.19] - 2026-12-29

A review of what the user sees, to remove what made no sense.

### Changed

- Customs are a step like another: a parcel from abroad is no longer counted as a problem, nor announced as one.
- When a mailbox is read, each parcel is announced once, where it is now. Adding a mailbox announced every step of parcels delivered days ago. A parcel found in an old mail is announced once its carrier has been asked.
- A carrier that needs its name, or refuses a number, is announced as a `problem`, like one that asks for a postcode.

### Fixed

- A returned parcel vanished from the page and the card, while the "Problems" sensor still counted it.
- A mail that says "ready for pickup" or "out for delivery" was undone by older news on the carrier's site.
- "Mark delivered" was undone when the carrier was being asked at that moment.
- A parcel out for delivery counts for today everywhere: the next delivery and the calendar left it out when no day was announced. The next day, it no longer counts for today without any news.
- What is expected today changes at midnight, even without any news.
- A parcel without a number, ready for pickup, left the list 3 days after its expected day. It now stays 15 days. One that was out for delivery without an announced day stayed 45 days: it now leaves like the others.
- A parcel added by hand vanished at once when its carrier had no news of it for 45 days.
- A finished parcel stays for the whole time of the setting from the day Parcel Butler learns it, as the README says, and a returned one too.
- When an order comes in several parcels and the first one, without a number, was delivered, the number of the next one was given to it: the new parcel showed as delivered.
- A number that only comes with the delivery mail also brings its carrier.
- A postcode entered in the settings is used for the parcels whose carrier had already asked for it.
- A folder that was renamed or deleted stopped the reading of its mailbox without a word: Home Assistant now shows a repair.
- Changing the address of a mailbox could skip the mails of the new one. The repair about a mailbox that was removed goes away.
- Card: no expected day on a parcel that is ready for pickup, no carrier error on a parcel that is delivered, and a refused number says so. A parcel that its carrier has forgotten is no longer "not known yet".
- The settings show "days" in the language of Home Assistant, instead of "j".

## [0.1.0-beta.18] - 2026-12-29

### Removed

- Gmail: signing in with Google, which required each user to create their own Google key. Gmail now takes an app password only. A mailbox that was signed in with Google is no longer read until you edit it and enter an app password: Home Assistant shows a repair with the link. The parcels already listed are kept.

## [0.1.0-beta.17] - 2026-12-29

### Fixed

- A parcel in your list, or that you add by hand, vanished without a word when its carrier answered that it had been delivered more days ago than you keep them. It now shows as delivered, for as long as you keep delivered parcels.

### Documentation

- DHL: tracking through the browser app worked for a first real parcel, with beta 16.

## [0.1.0-beta.16] - 2026-12-29

### Fixed

- DHL: Parcel Butler gave up when the tracking page was slow to receive its data. It now waits for the page to show the history, up to about 25 seconds more.

## [0.1.0-beta.15] - 2026-12-29

### Changed

- DHL: Parcel Butler reads the history that the tracking page of DHL shows in the browser app, instead of asking DHL a second time. The page did show one for a real parcel, but this way of reading it has only been tried on invented pages. The expected delivery day is not read.

### Fixed

- A parcel that you had completed with its number, then delivered or removed, came back without it with "Read mails again".

## [0.1.0-beta.14] - 2026-12-29

### Fixed

- The mails of GitHub about a repository, such as the one that announces a version of Parcel Butler, are no longer taken for a parcel. Remove by hand the one that may be in your list.
- DHL accepts its tracking page in the browser, then answers the second question of Parcel Butler with a page instead of data. The question now asks for data, as the page does. If this is not enough, the diagnostics tell how the page is built, without its content.

## [0.1.0-beta.13] - 2026-12-29

### Changed

- "Open the mail" opens the latest mail that says where the parcel is, such as "ready for pickup" with its code, instead of the first one. If this latest mail is in a mailbox without links, the button keeps the one it can open. For the parcels already listed, press "Read mails again" on the mailbox once.

## [0.1.0-beta.12] - 2026-12-29

### Changed

- DHL, first try with a real parcel: the page opened, but what it received could not be read. The diagnostics now tell what kind of answer it was, with the names of its fields and never their content.
- A DHL number written with spaces, or without its first two zeros, is recognized in the answer.

## [0.1.0-beta.11] - 2026-12-29

### Added

- An attempt for DHL (Germany), not tried yet with a real parcel: when DHL refuses the engine and the browser app is on, the browser opens the tracking page of DHL, and Parcel Butler reads what the page receives. No key is needed. If DHL refuses the page too, the parcel stays without tracking, and the diagnostics tell at which step.

## [0.1.0-beta.10] - 2026-12-29

### Added

- Where the folders to read are entered, a link opens the guide at the part on that provider: how to write the name of a folder with Gmail, Outlook, iCloud, Yahoo, AOL, Fastmail, OVHcloud and others. In French when Home Assistant is in French, in English otherwise. The guide to sign in with Google does the same.

### Fixed

- After a Google or Microsoft sign-in, a folder that does not exist no longer ends the setup: the folders of the mailbox are listed to pick from, without signing in again.

## [0.1.0-beta.9] - 2026-12-29

### Fixed

- Signing in to Outlook asks for two codes: one to read the mailbox, then one, optional, for the links to the mails. In beta 8, one code asked for both, which Microsoft seems to refuse for personal accounts: the mailbox was not saved.

### Added

- When Microsoft refuses a sign-in, the log says why, without naming the account.

## [0.1.0-beta.8] - 2026-12-29

### Added

- "Open the mail" with Outlook, Hotmail, Live and Microsoft 365. Microsoft asks for one more permission at sign-in, to see the list of mails without their content: it is what gives the address of a mail. For a mailbox already added, use "Reconfigure" to sign in again. Without it, the mailbox keeps working, without the button.

## [0.1.0-beta.7] - 2026-12-29

### Fixed

- With Gmail on a phone, "Open the mail" also opens the mails in the trash. A mail you have just moved there, or back, is known at the next reading of the mailbox.

## [0.1.0-beta.6] - 2026-12-29

### Changed

- The README says that DHL refuses the request even with the browser.

### Fixed

- With Gmail, "Open the mail" opens the mail itself, even in the trash. It used to start a search, which could find nothing. For the parcels already listed, the button comes back once you press "Read mails again" on the mailbox, if their mail is still in a folder that is read.
- With Gmail on a phone, "Open the mail" opens the mail too, in the browser, instead of the inbox. A mail in the trash still leads to the inbox there. On tablets, where this has not been tried, the button is no longer shown.

## [0.1.0-beta.5] - 2026-12-29

### Changed

- The guide to create your own Google key follows Google's current pages, with a link to each one. It was missing the home page and privacy policy link, without which Google does not let you publish the app.
- The README says which carriers have answered through the browser: Mondial Relay, for one parcel.

## [0.1.0-beta.4] - 2026-12-28

### Added

- Gmail: sign in with Google, using your own Google key, as an alternative to an app password. The README lists the steps.
- Outlook: sign in on Microsoft's page with a code. You no longer need to create an app registration.
- Setting "Keep parcels whose delivery is not confirmed", off by default: parcels without a tracking number, when shown, stay after their delivery day until a mail confirms the delivery or you remove them.

### Fixed

- The browser app did not start, and stayed without its watchdog, when the integration was reloaded or Home Assistant restarted during its installation.

### Changed

- New icon: the box is seen from the front, and its tape is the shirt of the butler.
- Engine 0.1941.0: eleven more carriers, among them J&T Malaysia and Peru, ShipBob and Temu orders, and corrections to many others.

## [0.1.0-beta.3] - 2026-12-28

### Added

- A setting to show parcels without a tracking number, off by default: they are now kept aside, without a notification, and show once a mail with the same order number gives their number.
- What several mails say about the same parcel is combined in any order and across mailboxes, when they give the same tracking number or order number. Two lines that turn out to be the same parcel become one.
- "View the order" in the card, when the mail of the shop links to the order, and for Amazon.
- Both apps have their own security profile (AppArmor): they can only read their own files and write to their temporary folders.

### Changed

- Updates of the apps are only offered once the version of the integration they belong to is published.

### Fixed

- Order numbers that were missed: "Commande n. : 123", "commande Auchan n°123", "order with the reference 123", codes made mostly of letters, long identifiers. A date after "commande" is no longer taken for an order number, nor the name of the shop or the next word when they are glued to it.
- Shipping mails titled "Tracking information for your order", deliveries announced by Cainiao, and the shop's name in the mails of GLS and Colis Privé, or when a shop writes through its carrier ("Chronopost via ...").
- An order confirmation from Amazon could mark a parcel as delivered, because its progress bar names every step up to "Delivered". Progress bars are now ignored.
- An order confirmation no longer adds a parcel: it appears once the shop says it has shipped.
- "Read mails again" also corrects a wrong status of a parcel without a number, removes those that no mail says have shipped, and no longer lists twice a parcel already delivered.
- A mail is attached to a parcel only if it gives the same tracking number or order number, whatever the shop, the carrier or the country. Until now the name of the shop was enough when a single parcel was on its way, which could be wrong.
- Numbers written in groups in the mail of a carrier are read, such as those of Colis Privé.
- Some shops, such as Amazon, do not always send a mail on delivery: a parcel without a number leaves the list once its delivery day is past for as long as delivered parcels are kept (3 days by default), instead of staying "Shipped" for weeks.

## [0.1.0-beta.2] - 2026-12-28

### Added

- Interface and card in German, Spanish and Italian. These translations have not been reviewed by native speakers yet: corrections are welcome.
- "My parcels" page in the sidebar, there as soon as the integration is added. Adding the card to a dashboard is now optional.
- Optional browser, off by default, for carriers whose sites refuse anything else, such as Mondial Relay and DPD France. The integration installs and removes its app, Parcel Browser. The card says when a carrier requires it.
- "Read mails again" button on each mailbox. It goes back as far as the settings say, completes the parcels already listed and adds those that were missed.
- "Open the mail" in the card, for Gmail, Fastmail, and iCloud on Apple devices.
- Version, author and engine on the service information of the integration and of each mailbox.
- French version of the README.

### Changed

- New icon: the bow tie is larger and centered on the box.
- The watchdog of the Parcel Engine app is turned on, once: Home Assistant starts the engine again if it crashes.
- When a mail folder does not exist, the form names it and lists the folders of the mailbox. Gmail, for instance, translates its folder names.
- The calendar is named "Delivery calendar" and says "Nothing today" or "Delivery today" instead of "Off" or "On".
- When the language of Home Assistant is unknown, the card is shown in English instead of French.

### Fixed

- Colissimo notification mails are recognized: they give its number to the matching parcel of a shop that does not, such as Amazon.
- Amazon parcels were all shown as handled by La Poste, because of the return conditions at the bottom of the mail.
- An expected day given by its name ("Arrive samedi") or as "ce jour" is read, in French and English.

### Known

- The automatic installation of the engine now worked on a real Home Assistant OS, and reading mails on a first real Gmail mailbox. The other limits of 0.1.0-beta.1 still apply.
- The browser was tested between the two apps, without contacting a carrier. Whether Mondial Relay and DPD France accept it still has to be confirmed.

## [0.1.0-beta.1] - 2026-12-28

First public beta.

### Added

- Mailboxes read over IMAP, read-only: 23 preset providers, any other IMAP server, and Microsoft sign-in for Outlook.
- Tracking numbers found in shipping mails and confirmed by the local engine.
- Parcels shipped without a number in the mail, to complete by hand. Until then they move forward from the mails.
- Tracking through the Parcel Engine app, which queries carriers from your home. The integration installs, starts, updates and removes it.
- Setting to ask the Universal Postal Union when a carrier has no answer, on by default.
- Dashboard card, sensors, delivery calendar, event entity, refresh button and six actions.
- English and French interface.
- Works from Home Assistant 2025.12 on.

### Known

- Mail reading was tested with a simulated mailbox only. Real shop mails still have to be confirmed.
- The automatic installation of the engine was tested against a simulated Supervisor only.
- Real tracking was confirmed for La Poste (Colissimo) and Chronopost only.
- Mondial Relay and DPD France do not work yet: their sites only answer a browser service that the Parcel Engine app does not include.
- DHL refused the test request. Other carriers have not been tried.
