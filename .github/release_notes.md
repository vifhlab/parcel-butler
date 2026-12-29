<!-- 0.1.0-beta.19 -->
A review of what you see, to remove what made no sense.

- **Parcels no longer vanish too early**: one returned to its sender, one ready for pickup without a tracking number (it stays 15 days), or one you add that has had no news for long.
- **Parcels no longer go backwards** when the carrier's site is behind a mail, or when you mark one as delivered while its carrier is being asked.
- "Arriving today", "Next delivery" and the calendar now agree, and change at midnight.
- Home Assistant shows a repair when a mail folder was renamed or deleted, instead of silently no longer reading the mailbox.

**If you have automations**: customs no longer count as a problem. Reading a mailbox announces each parcel once, where it is now, and not those delivered long ago. `problem` is also sent when a carrier has to be chosen, or refuses a number.

Coming from beta 17 or earlier with a Gmail mailbox signed in with Google? See the [notes of beta 18](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.18): it needs an app password.

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen, Mondial Relay and DHL (Germany) answered, the last two through the browser app. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
