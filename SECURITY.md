# Security

## Supported versions

Only the latest published version gets fixes.

## Report a flaw

Please **do not open a public issue**. Use GitHub's private report: **Security** tab of the repository, **Report a vulnerability** button ([direct link](https://github.com/vifhlab/parcel-butler/security/advisories/new)). Only the maintainers can see the report.

Give the version of the integration, the version of Home Assistant, and how to reproduce the problem. The project is made in spare time: the answer can take a few days.

## What counts as a flaw

- A mailbox password or Microsoft token written to a log, to the diagnostics or to an entity, or sent anywhere but to its mail provider.
- The token of an account at a shop or a carrier, or the code of its sign-in, written there, or sent anywhere but to that shop or carrier. A code that is kept.
- An account at a shop or a carrier in which Parcel Butler changes anything, besides adding and removing its own access.
- A mail changed, moved, deleted or marked as read.
- A mail or a carrier's answer that runs code in Home Assistant or in the card.
- Diagnostics that hold a tracking number, an address or a mail subject.
- A tracking number sent to anyone but a carrier or, when its setting is on, the Universal Postal Union.
- The engine reachable from the network without the user having chosen it.

## What does not

A missed or misread mail, or a carrier that does not answer: these are ordinary issues. A flaw in the engine itself is to be reported to [its own project](https://github.com/plhery/universal-parcel-scraper/blob/main/SECURITY.md).
