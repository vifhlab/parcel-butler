<!-- 0.1.0-beta.1 -->
First public beta of Parcel Butler: all your parcels in Home Assistant, tracked from your own home.

- **Your mailboxes**: tracking numbers are found in your shipping mails, read-only. Gmail, Outlook, iCloud, Yahoo, Orange, Free and others are preset, and any IMAP provider works.
- **No number in the mail?** The parcel still shows up, and you paste its number or link in the card.
- **Tracking from home**: the Parcel Engine app queries the carriers directly, with no account and no server in between.
- **In Home Assistant**: a dashboard card, sensors, a delivery calendar and events for your automations.

**This is a test version.** The mailbox part was only tried with simulated mails, so expect some to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. **Mondial Relay and DPD France do not work yet**: their sites only answer a browser service that the app does not include. DHL refused our test request. Other carriers have not been tried. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2026.12 or newer. Install the Parcel Engine app first: see the [README](https://github.com/vifhlab/parcel-butler#install).

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
