<!-- 0.1.0-beta.3 -->
This version corrects how shop mails are read.

- **Parcels wrongly shown as delivered**: the progress bar of Amazon's mails names every step up to "Delivered", and an order confirmation could mark a parcel as delivered. It is now ignored.
- **Amazon parcels that stayed "Shipped"**: Amazon does not always send a mail on delivery. The mails of the carrier are now matched by delivery day, and a parcel without a number leaves the list 3 days after its delivery day.
- **Order confirmations**: they no longer add a parcel. It appears once the shop says it has shipped.

After the update, press **Read mails again** on your mailbox: it corrects the parcels already listed.

New since beta 1: a page in the sidebar, an optional browser for Mondial Relay and DPD France, five languages and more. See the [notes of beta 2](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.2).

**This is a test version.** The engine installed itself on a real Home Assistant OS, and parcels were found in a first real Gmail mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. The browser has not been tried with a real carrier yet, and a site can still refuse it. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
