<!-- 0.1.0-beta.14 -->
This version stops taking the mails of GitHub for parcels, and goes on with DHL (Germany).

- **Mails about a GitHub repository**, such as the one that announces a version of Parcel Butler, are ignored. Remove by hand the one that may be in your list.
- **DHL**: the tracking page is accepted, but Parcel Butler still could not read its data. It now asks for them as the page does. This has not been tried yet with a real parcel.

Coming from beta 12 or earlier? See the [notes of beta 13](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.13).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser, before this version. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
