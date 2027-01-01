<!-- 0.6.3-beta.1 -->
**En français** : [lire la documentation complète](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md).

**New in 0.6.3 beta 1**: the sources work together without waiting for each other, and more Amazon parcels are completed. The apps do not change.

- **Carriers are asked at the right pace.** When a mail says that a parcel is out for delivery, its carrier is asked every 15 minutes from then on. Until now, the next question could be up to 6 hours away.
- **A mail calls the account of its shop.** The number, the stops left or the photo then come a few minutes after the mail, instead of up to 30 minutes. Accounts no longer follow the interval of the mailboxes, which could be 4 hours.
- **A carrier takes over from its account** when the account cannot be read for about two hours, or asks for a check against robots.
- **Amazon**: with an account, a parcel that only a mail announced is completed even if it was bought more than 30 days ago. An order of several articles is no longer taken for a parcel already sent, nor an article named "Tracker" for the tracking link. Press "Read old mails again" once on the mailbox to correct the parcels already listed.
- **The six carrier accounts are marked as experimental** (DHL in Germany, InPost, PostNL, Swiss Post, Airmee and Instabox): none has been tried with a real account yet. [Tell what works and what does not](https://github.com/vifhlab/parcel-butler/issues/new/choose), without personal data.

The new pace of the readings has only been tried in simulation.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/dev/CHANGELOG.md)
