<!-- 0.1.0-beta.8 -->
"Open the mail" now works with Outlook, and with the mails in the trash of Gmail on a phone.

- **Outlook, Hotmail, Live and Microsoft 365**: the button opens the mail in Outlook on the web. Microsoft asks for one more permission at sign-in: to see the list of your mails, without their content. That is what gives the address of a mail. **This has not been tried with a real mailbox yet.**
- **Outlook mailboxes already added**: use "Reconfigure" on the mailbox to sign in again. Without it, the mailbox keeps working, without the button.
- **Gmail on a phone**: the button also opens the mails in the trash, instead of the inbox. A mail you have just moved to the trash, or back, is known at the next reading of the mailbox.

Coming from beta 5 or earlier? See the [notes of beta 6](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.6): press "Read mails again" on your Gmail mailbox once after the update.

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen and Mondial Relay answered; DHL refused, even through the browser. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
