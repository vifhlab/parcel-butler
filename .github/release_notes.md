<!-- 0.1.0-beta.2 -->
Parcel Butler now speaks German, Spanish and Italian, on top of English and French.

- **Interface and card**: they follow the language of your Home Assistant, and use English for any other language.
- **Help welcome**: these three translations have not been reviewed by native speakers yet. If something sounds wrong, please [tell us](https://github.com/vifhlab/parcel-butler/issues).
- **Colissimo and Amazon**: Colissimo mails are now recognized and complete the matching Amazon parcel. Amazon parcels are no longer wrongly shown as handled by La Poste.
- **Engine**: its watchdog is now turned on, so Home Assistant starts it again if it crashes.
- **Mail folders**: when a folder does not exist, the form now lists the ones of your mailbox to pick from.

**This is a test version.** The engine installed itself on a real Home Assistant OS, and parcels were found in a first real Gmail mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. **Mondial Relay and DPD France do not work yet**: their sites only answer a browser service that the app does not include. DHL refused our test request. Other carriers have not been tried. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
