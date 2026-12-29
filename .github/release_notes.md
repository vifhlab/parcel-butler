<!-- 0.1.0-beta.12 -->
This version helps find out what DHL (Germany) answers. It changes nothing for the other carriers.

- **DHL**: with a real parcel, the tracking page opened in the browser app, but what it received could not be read. The diagnostics now tell what kind of answer it was, with the names of its fields and never their content.

Coming from beta 10 or earlier? See the [notes of beta 11](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.11).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser, before this version. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
