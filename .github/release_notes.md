<!-- 0.6.0 -->
**En français** : [lire la documentation complète](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md).

**First stable version of Parcel Butler**: all your parcels in Home Assistant, found in your mails and tracked at the carriers, without a tracking account nor a server in between.

- **A list that fills itself**: orders and tracking numbers are read in the mails of shops and carriers, in Gmail, Outlook, iCloud, Yahoo or any IMAP mailbox. Mails are only ever read.
- **Where each parcel is**: steps, expected day, pickup point and last day to collect, when the carrier gives them. They show on the page "My parcels", and on a card for the dashboards.
- **Notifications on phones**, for the steps you choose, with a reminder before the last day to collect. A calendar, sensors and events serve your own automations.
- **Optional accounts**, for what the mails do not say: Amazon and Vinted Go, and the carriers DHL (Germany), InPost, PostNL, Swiss Post, Airmee and Instabox.
- **A gift mode** that hides what is in the parcels.
- In English, French, German, Spanish and Italian.

**To install it**: Home Assistant 2025.12 or newer, and the app Parcel Engine, about 2 GB, on Home Assistant OS with amd64 or aarch64. The [README](https://github.com/vifhlab/parcel-butler#install) has the links and the steps, also for the other types of installation.

**What to know before**: the project is young, and has run on a few installations only.

- Tried for real: Gmail and Outlook, La Poste (Colissimo), Chronopost, Yanwen, Mondial Relay and DHL, and one account each at Amazon.fr and Vinted Go.
- Not tried with a real account: the carrier accounts, the other mail providers and the other countries of Amazon.
- FedEx, USPS and some others cannot be tracked yet.

The [full table](https://github.com/vifhlab/parcel-butler#what-has-been-tried) is in the README. Please [tell what works and what does not](https://github.com/vifhlab/parcel-butler/issues), without personal data.

**If you come from 0.6.0-beta.3**, almost nothing changes but the version number and the documentation, and there is nothing to do. You can stop allowing pre-release versions for this repository.

**If you come from an older beta**, three things to check:

- Update the Parcel Engine app if Home Assistant offers it, under Settings, Repairs.
- Only administrators now see the subject of the mails and the buttons "Open the mail" and "View the order". To show them to everyone, turn on **Show the mails and the orders to all users** in the settings.
- The attribute `mailbox` no longer holds the mail address: check the automations that read it.

[What each beta brought](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
