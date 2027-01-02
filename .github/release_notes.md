<!-- 0.6.4 -->
**En français** : [lire la documentation complète](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md).

**Parcel Butler 0.6.4**: corrections found by reading again the code of the last versions. The apps do not change.

**New since 0.6.3**

- **The page in the sidebar is called "Parcel Butler"** in every language, instead of "My parcels". Its address does not change.
- **A mail also calls the account of a carrier** that lists its parcel, as it already did for the account of a shop: the news come a few minutes after the mail, instead of up to 30 minutes.

**Security**

- When the server of a mailbox "Other" changes, the password has to be typed again. The saved one is no longer sent to a server that it was not given for.

**Corrected**

- An Amazon mail with a broken tracking link is no longer left out, and an Amazon tracking page that does not exist is given up after three times.
- At shops other than Amazon, some tracking links were taken for the link of an article.
- A parcel whose dates cannot be read no longer stops the questions to the carriers about all the others.

**After the update**: nothing to do.

These corrections have only been tried in simulation.

**To install it**: Home Assistant 2025.12 or newer. The [README](https://github.com/vifhlab/parcel-butler#install) has the links and the steps, and tells [what has been tried](https://github.com/vifhlab/parcel-butler#what-has-been-tried) for real and what has not. Please [tell what works and what does not](https://github.com/vifhlab/parcel-butler/issues), without personal data.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/main/CHANGELOG.md)
