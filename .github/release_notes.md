<!-- 0.1.0-beta.18 -->
Gmail now takes an app password only: signing in with Google is removed, as it required each user to create their own Google key.

- **If your Gmail mailbox was signed in with Google**, it is no longer read after this update. [Create an app password](https://myaccount.google.com/apppasswords), then edit the mailbox in Parcel Butler to enter it. Your parcels are kept, and Home Assistant shows a repair as a reminder.
- Nothing changes for the other mailboxes, Gmail ones with an app password included.

Coming from beta 16 or earlier? See the [notes of beta 17](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.17).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen, Mondial Relay and DHL (Germany) answered, the last two through the browser app. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
