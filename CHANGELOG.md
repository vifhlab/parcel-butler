# Changelog

Notable changes of each version. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/). While the version starts with 0, behavior can change in a minor version; it is then stated at the top of that version.

## [Unreleased]

## [0.1.0-beta.1] - 2026-12-28

First public beta.

### Added

- Mailboxes read over IMAP, read-only: 23 preset providers, any other IMAP server, and Microsoft sign-in for Outlook.
- Tracking numbers found in shipping mails and confirmed by the local engine.
- Parcels shipped without a number in the mail, to complete by hand. Until then they move forward from the mails.
- Tracking through the Parcel Engine app, which queries carriers from your home.
- Dashboard card, sensors, delivery calendar, event entity, refresh button and six actions.
- English and French interface.

### Known

- Mail reading was tested with a simulated mailbox only. Real shop mails still have to be confirmed.
- Real tracking was confirmed for La Poste (Colissimo) and Chronopost only.
- Mondial Relay and DPD France do not work yet: their sites only answer a browser service that the Parcel Engine app does not include.
- DHL refused the test request. Other carriers have not been tried.
