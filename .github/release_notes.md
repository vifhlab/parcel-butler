<!-- 0.1.0-beta.9 -->
This version fixes the sign-in to Outlook, Hotmail, Live and Microsoft 365.

- **Two codes instead of one**: the first to read the mailbox, the second, optional, for the button "Open the mail". In beta 8, one code asked for both, which Microsoft seems to refuse for personal accounts: the mailbox was not saved.
- **Outlook mailboxes already added** keep working. To get the button, use "Reconfigure" on the mailbox. The links have not been tried with a real mailbox yet.

Coming from beta 7 or earlier? See the [notes of beta 8](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.8).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
