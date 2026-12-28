<!-- 0.1.0-beta.3 -->
This version corrects how shop mails are read, and adds a setting.

- **Parcels wrongly shown as delivered**: the progress bar of Amazon's mails names every step up to "Delivered", and an order confirmation could mark a parcel as delivered. It is now ignored.
- **Amazon parcels that stayed "Shipped"**: Amazon does not always send a mail on delivery. A parcel without a number now leaves the list 3 days after its delivery day.
- **No more guessing**: a mail updates a parcel only if it gives the same tracking number or order number. A shop that never gives an order number can then have several lines for one parcel.
- **Everything known is combined**: several mails about the same parcel, in any order and from any of your mailboxes, make one line.
- **Parcels without a tracking number are no longer shown by default**. They show once a mail with the same order number gives it. Some shops, such as Amazon, rarely do: to see their parcels, turn on "Show parcels without a tracking number" in the settings.
- **Order numbers**: more ways of writing them are read, and dates are no longer mistaken for one.
- **View the order**: a new button in the card opens the order at the shop, when its mail links to it, and for Amazon.
- **Updates of the apps** are now offered only once the matching version of the integration is published. Update the integration first: once restarted, it updates its apps itself.
- **Security**: both apps now have their own security profile, which limits what they can read and write.
- **Order confirmations**: they no longer add a parcel. It appears once the shop says it has shipped.

After the update, press **Read mails again** on your mailbox: it corrects the parcels already listed.

New since beta 1: a page in the sidebar, an optional browser for Mondial Relay and DPD France, five languages and more. See the [notes of beta 2](https://github.com/vifhlab/parcel-butler/releases/tag/0.1.0-beta.2).

**This is a test version.** The engine installed itself on a real Home Assistant OS, and parcels were found in a first real Gmail mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo) and Chronopost answered. The browser has not been tried with a real carrier yet, and a site can still refuse it. Please [report it](https://github.com/vifhlab/parcel-butler/issues), without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
