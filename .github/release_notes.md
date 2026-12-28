<!-- 0.1.0-beta.1 -->
First public beta of Parcel Butler: all your parcels in Home Assistant, tracked from your own home.

- **Your mailboxes**: tracking numbers are found in your shipping mails, read-only. Gmail, Outlook, iCloud, Yahoo, Orange, Free and others are preset, and any IMAP provider works.
- **No number in the mail?** The parcel still shows up, and you paste its number or link in the card.
- **Tracking from home**: an engine queries the carriers directly, with no account and no server in between. The integration installs it and keeps it up to date.
- **In Home Assistant**: a dashboard card, sensors, a delivery calendar and events for your automations.

**This is a test version.** The mailbox part and the automatic installation of the engine were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. **Mondial Relay and DPD France do not work yet**: their sites only answer a browser service that the app does not include. DHL refused our test request. Other carriers have not been tried. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
