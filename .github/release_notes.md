<!-- 0.6.3 -->
**En français** : [lire la documentation complète](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md).

**Parcel Butler 0.6.3**: the mails, the accounts and the carriers work together without waiting for each other, and more Amazon parcels are completed. The apps do not change.

**New since 0.6.2**

- **Carriers are asked at the right pace.** When a mail says that a parcel is out for delivery, its carrier is asked every 15 minutes from then on. Until now, the next question could be up to 6 hours away.
- **A mail calls the account of its shop.** The number, the stops left or the photo then come a few minutes after the mail, instead of up to 30 minutes. Accounts are read about every 30 minutes, whatever the interval of the mailboxes.
- **A carrier takes over from its account** when the account cannot be read for about two hours, or asks for a check against robots.
- **Amazon**: with an account, a parcel that only a mail announced is completed even if it was bought more than 30 days ago.
- **The six carrier accounts are marked as experimental** (DHL in Germany, InPost, PostNL, Swiss Post, Airmee and Instabox): none has been tried with a real account yet. [Tell how it went](https://github.com/vifhlab/parcel-butler/issues/new?template=carrier_account.yml), without personal data.

**Corrected**

- An Amazon order of several articles is no longer taken for a parcel already sent, and the order confirmations in German, Dutch and Italian are no longer ignored.
- An article whose name speaks of tracking, such as "GPS Tracker", is no longer taken for the tracking link.
- After a check against robots, the pause of 6 hours holds when Home Assistant restarts.

**After the update**: with Amazon parcels already listed, press "Read old mails again" once on the mailbox to correct them. Nothing else to do.

The new pace of the readings and the older Amazon parcels have mostly been tried in simulation.

**To install it**: Home Assistant 2025.12 or newer. The [README](https://github.com/vifhlab/parcel-butler#install) has the links and the steps, and tells [what has been tried](https://github.com/vifhlab/parcel-butler#what-has-been-tried) for real and what has not. Please [tell what works and what does not](https://github.com/vifhlab/parcel-butler/issues), without personal data.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
