# Parcel Engine

This app runs [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), the engine behind Peek, locally. Start it, then add the **Parcel Butler** integration, which finds it. Leave its two settings, the Universal Postal Union and the address of the browser, as they are: the integration asks you to confirm when they have to change. It also tells you when this app needs an update.

It stores nothing and only contacts carriers' tracking sites and, unless turned off, the Universal Postal Union. When the mail of a shop only gives a link to its tracking page, it also opens this link to find the number, on the Internet only and never on the local network. Expect about 2 GB of disk and 350 MB of memory when idle. Carriers that require a real browser go through the optional Parcel Browser app. Its security profile only lets it read its own files and write to its temporary folder.

The engine is not part of this project. It is licensed under PolyForm Noncommercial 1.0.0: personal use is allowed, commercial use is not.

## En français

Cette application exécute localement [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), le moteur de Peek. La démarrer, puis ajouter l'intégration **Parcel Butler**, qui la détecte. Ses deux réglages, l'Union postale universelle et l'adresse du navigateur, sont à laisser tels quels : l'intégration demande une confirmation quand il faut les changer. Elle signale aussi quand cette application doit être mise à jour.

Elle ne garde rien et ne contacte que les sites de suivi des transporteurs et, sauf si elle est désactivée, l'Union postale universelle. Quand le mail d'une boutique ne donne qu'un lien vers sa page de suivi, elle ouvre aussi ce lien pour trouver le numéro, sur Internet seulement et jamais sur le réseau local. Prévoir environ 2 Go de disque et 350 Mo de mémoire au repos. Son profil de sécurité ne lui permet que de lire ses propres fichiers et d'écrire dans son dossier temporaire.

Le moteur ne fait pas partie de ce projet. Il est sous licence PolyForm Noncommercial 1.0.0 : usage personnel autorisé, usage commercial interdit.
