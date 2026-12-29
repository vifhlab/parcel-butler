<!-- 0.2.0-beta.1 -->
Connect your **Amazon** and **Vinted Go** accounts, to get the tracking numbers that their mails lack. Your mailboxes are still read: the accounts come on top.

- On the integration page, use **Add a shop account**.
- What the shop and the mails say about a parcel is combined only when it is certain: same tracking number, order number or shipment.
- Parcels that Amazon delivers itself are followed from its own tracking page.

**Before you add Amazon**: it forbids programs on its site and could block your account, and the access that Home Assistant keeps covers the whole account. It needs two-step verification with an authenticator app. [Read more](https://github.com/vifhlab/parcel-butler#shop-accounts).

**These connections were only tried in simulations, with no real account**: expect problems, and please report them without personal data.

**This is a test version.** It has run on one real Home Assistant OS, with one Gmail and one Outlook mailbox. Other mail providers were only tried in simulations, so expect some mails to be missed or misread. With real carriers, La Poste (Colissimo), Chronopost, Yanwen, Mondial Relay and DHL (Germany) answered, the last two through the browser app. Please [report it](https://github.com/vifhlab/parcel-butler/issues) when something is wrong, without personal data.

It needs Home Assistant 2025.12 or newer, and about 2 GB for the engine. The [README](https://github.com/vifhlab/parcel-butler#install) has a button that opens it in your Marketplace.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
