<!-- 0.1.0-beta.17 -->
This version no longer makes a parcel vanish when its carrier says that it was delivered days ago.

- A parcel in your list, or that you add by hand, now shows as delivered, for as long as you keep delivered parcels (3 days unless you changed it). Before, it left the list without a word.
- **DHL (Germany)**: tracking through the browser app worked for a first real parcel, which had indeed been delivered.

Coming from beta 15 or earlier? See the [notes of beta 16](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.16).

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen, Mondial Relay and DHL (Germany) answered, the last two through the browser app. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
