<!-- 0.1.0-beta.11 -->
This version tries another way to follow DHL (Germany) parcels, without a key.

- **DHL**: when DHL refuses the request, the browser app opens the tracking page of DHL, and Parcel Butler reads what the page receives. It has not been tried yet with a real parcel, and DHL can refuse this too. It needs the setting "Use a browser for carriers that require one".

Coming from beta 9 or earlier? See the [notes of beta 10](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.10).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser, before this version. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
