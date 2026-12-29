<!-- 0.1.0-beta.6 -->
This version fixes "Open the mail" with Gmail.

- **On a computer**: the button opens the mail itself, even in the trash. It used to start a search, which could find nothing.
- **On a phone**: it opens the mail too, in the browser, instead of the inbox. A mail in the trash still leads to the inbox there.
- **On a tablet**: the button is hidden for Gmail, as this has not been tried.

**After the update**, press "Read mails again" on your Gmail mailbox once: the button comes back for the parcels already listed, if their mail is still in a folder that is read.

Coming from beta 4 or earlier? See the [notes of beta 5](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.5).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
