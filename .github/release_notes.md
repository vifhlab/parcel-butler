<!-- 0.6.4-beta.1 -->
**En français** : [lire la documentation complète](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md).

**New in 0.6.4 beta 1**: corrections found by reading again all the code added since 0.6.2. The apps do not change.

- **Mailbox "Other"**: when its server changes, the password has to be typed again. The saved one is no longer sent to a server that it was not given for.
- **The page in the sidebar is called "Parcel Butler"** in every language, instead of "My parcels".
- **A mail also calls the account of a carrier** that lists its parcel, as it already did for the account of a shop.
- **Amazon**: a mail with a broken tracking link is no longer left out, and a tracking page that does not exist is given up after three times.
- **Other shops**: some tracking links were taken for the link of an article since 0.6.3.
- A parcel whose dates cannot be read no longer stops the questions to the carriers about the others.

These corrections have only been tried in simulation.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/dev/CHANGELOG.md)
