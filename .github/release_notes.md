<!-- 0.1.0-beta.4 -->
This version updates the engine and changes the icon.

- **Engine 0.1941.0**: eleven more carriers and corrections to many others. The integration updates it by itself after the restart, which can take a few minutes.
- **Keep parcels whose delivery is not confirmed**: a new setting, off by default. Shops such as Amazon may never say that a parcel was delivered. With it, such a parcel without a number stays until you remove it.
- **Browser**: its watchdog is now turned on even if its installation was interrupted.
- **Sign in with Google**: an alternative to the app password for Gmail. You need to create your own Google key once, see the [steps](https://github.com/vifhlab/parcel-butler#gmail-signing-in-with-google). It has only been tried in simulations.
- **Outlook, Hotmail and Live**: sign in on Microsoft's page with a code, with nothing to create anymore. Not tried with a real mailbox yet.
- **New icon**: the box is seen from the front, and its tape is the shirt of the butler.

Coming from beta 2 or earlier? See the [notes of beta 3](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.3), and press **Read mails again** on your mailbox after the update.

**This is a test version.** The engine installed itself on a real Home Assistant OS, and parcels were found in a first real Gmail mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. The browser has not been tried with a real carrier yet, and a site can still refuse it. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
