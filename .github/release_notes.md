<!-- 0.1.0-beta.2 -->
Parcel Butler can now use a real browser for carriers that require one, reads mails better, and speaks five languages.

- **My parcels**: your parcels now have their own page in the sidebar, there as soon as the integration is added. The dashboard card is optional.
- **Mondial Relay and DPD France**: turn on "Use a browser for carriers that require one" in the settings. It installs a second app, about 3.5 GB. The [README](https://github.com/vifhlab/parcel-butler#carriers-that-require-a-browser) lists the other carriers concerned.
- **Read mails again**: each mailbox has a button for it. It goes back as far as your settings say, and corrects or completes the parcels already listed.
- **Open the mail**: the card links to the mail a parcel comes from, with Gmail, Fastmail, and iCloud on Apple devices.
- **Colissimo and Amazon**: Colissimo mails are now recognized and complete the matching Amazon parcel. Amazon parcels are no longer wrongly shown as handled by La Poste. After the update, press "Read mails again" to correct those already listed.
- **Languages**: German, Spanish and Italian, on top of English and French. These three have not been reviewed by native speakers yet: if something sounds wrong, please [tell us](https://github.com/vifhlab/parcel-butler/issues). The README also exists in French.
- **Engine**: its watchdog is now turned on, so Home Assistant starts it again if it crashes.
- **Mail folders**: when a folder does not exist, the form now lists the ones of your mailbox to pick from.

**This is a test version.** The engine installed itself on a real Home Assistant OS, and parcels were found in a first real Gmail mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. The browser has not been tried with a real carrier yet, and a site can still refuse it. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
