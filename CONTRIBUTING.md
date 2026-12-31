# Contributing

Thank you for your interest in the project. It is made in spare time: answers can take a few days. Discussions follow the [code of conduct](CODE_OF_CONDUCT.md).

## Report a problem

Open an issue from the [Issues](https://github.com/vifhlab/parcel-butler/issues) tab, with the template that fits:

- **Mail missed or misread**: a shipping mail was ignored, or its parcel is wrong;
- **Bug**: installation, engine, carrier that does not answer, crash;
- **Idea or request**: missing shop, carrier or mail provider, improvement.

Do not report a security flaw in a public issue: see [SECURITY.md](SECURITY.md).

**Privacy.** Issues are public. Replace names, addresses, phone numbers, order numbers and tracking numbers before pasting a mail or a log. Keep the same number of digits: the shape of a number matters.

## What belongs where

- This repository holds the integration: reading mails, the parcel list, the entities, the card, and the apps that start the engine and its browser.
- The engine that queries the carriers is a separate project, [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper). A carrier it cannot read has to be fixed there. If in doubt, open the issue here.

## Propose a change

1. For more than a small fix, open an issue first to talk about it.
2. Start from the `dev` branch, in a separate branch, and open the pull request against `dev`. `main` always holds the last published version: Home Assistant reads the apps there, and it only moves when a release is published.
3. Install the test environment (Python 3.14):

   ```bash
   pip install -r requirements_test.txt -c https://raw.githubusercontent.com/home-assistant/core/2026.12.3/homeassistant/package_constraints.txt
   ```

   The constraints file must be the one of the Home Assistant version that `pytest-homeassistant` installs (the number is the same).
4. Check before sending:

   ```bash
   ruff check .
   pytest -q --cov
   ```

   The tests must run at least 95 % of the code, or this fails. The card has its own tests, in a browser, with the same rule:

   ```bash
   pip install -r requirements_card.txt
   playwright install chromium
   pytest -q tests_card
   ```

5. Add a test for what changes, and update the README and [CHANGELOG.md](CHANGELOG.md) if the behavior changes.

A few rules:

- Code, comments and documentation are in English. `README.fr.md` is the French version of the README: change both together. The interface is in English, French, German, Spanish and Italian: a new text goes in every file of `translations/`, and a text of the card in every language of `TEXT`, at the top of `www/parcel-butler-card.js`. Corrections from native speakers are welcome.
- No personal data in the code, tests or examples. The mails in `tests/samples.py` are written by hand, with made-up numbers.
- Mailboxes are only ever read: nothing marks, moves or deletes a mail.
- When you add a source of data (an account, a carrier, a kind of mail), compare everything that it gives with what reaches the parcel: number, shop, contents, state, steps, expected day and hours, pickup point, last day to collect, day of delivery, links. A test covers it, for this source alone and combined with the others.
- A setting to turn on or off can change at any time, and applies at once to the parcels already known, whatever its value when they arrived. So keep everything that is received, and only filter what is shown (`Manager.shown`, `Manager.veiled`). The same goes for every setting added later, with a test in `tests/test_settings_any_time.py` that turns it on and off after a parcel arrived.
- When in doubt, a parcel is shown as "to complete" rather than given a wrong number.
- Only carriers and the Universal Postal Union get a tracking number. No commercial tracking service.
- `mail/parse.py`, `mail/senders.py` and `parcels.py` do not depend on Home Assistant and must stay that way.
- `manager.py` holds the state. Its work is in one file per subject: `mail_reading.py`, `mail_filing.py`, `account_reading.py`, `tracking.py`, `watching.py` (sources that break) and `display.py`.
- The engine's version is written in `parcel_engine/Dockerfile`, `parcel_engine/config.yaml`, `const.py`, `README.md` and `README.fr.md`. A test compares them. When only the app changes, add a fourth number to its version, except in the Dockerfile. The browser's version is in `parcel_browser/` and `const.py`, and in both READMEs too, without the fourth number. Never copy the engine's code here: its license does not allow commercial use.
- Before a release that changes the installation or the apps, run "Try the installation from scratch" on the pushed branch: it adds Parcel Butler, with the apps of that branch, to a brand new Home Assistant OS, in a virtual machine, and keeps the screenshots for a week. The app downloads its image: after a change of the engine, run it on `dev`, once the image is published.
- The image of the engine, `ghcr.io/vifhlab/parcel-engine`, is published by `image.yml` once a change of `parcel_engine/` is merged into `dev`, under the version of the app. An image that a release uses never changes: raise the version first. The browser has no image of its own: that of TRAWL holds fonts and location data that may not be passed on.
- To release a version, write the notes in `.github/release_notes.md`, then run "Draft a release": it creates a draft with `parcel_butler.zip`, which the Marketplace and HACS install. Nobody could install a release published without that file.

Contributions are published under the project's license (MIT).
