<!-- 0.1.0-beta.15 -->
This version reads the tracking page of DHL (Germany) as it shows in the browser app.

- **DHL**: the page showed the history of a real parcel, and Parcel Butler now reads it there instead of asking DHL a second time. This reading has only been tried on invented pages so far. It needs the setting "Use a browser for carriers that require one".
- **"Read mails again"** no longer brings back a finished parcel whose number you had entered by hand.

Coming from beta 13 or earlier? See the [notes of beta 14](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.14).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser, before this version. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
