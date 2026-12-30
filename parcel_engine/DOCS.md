# Parcel Engine

This app runs [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), the engine behind Peek, in your home. The **Parcel Butler** integration installs, sets, updates and removes it: you have nothing to do here. Its two settings, the Universal Postal Union and the address of the browser, follow those of the integration.

It stores nothing and only contacts carriers' tracking sites and, unless turned off, the Universal Postal Union. When the mail of a shop only gives a link to its tracking page, it also opens this link to find the number, on the Internet only and never on your home network. Expect about 2 GB of disk and 350 MB of memory when idle. Carriers that require a real browser go through the optional Parcel Browser app. Its security profile only lets it read its own files and write to its temporary folder.

The engine is not part of this project. It is licensed under PolyForm Noncommercial 1.0.0: personal use is allowed, commercial use is not.

## En français

Cette application fait tourner chez toi [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), le moteur de Peek. L'intégration **Parcel Butler** l'installe, la règle, la met à jour et la retire : tu n'as rien à faire ici.

Elle ne garde rien et ne contacte que les sites de suivi des transporteurs et, sauf si tu l'as désactivée, l'Union postale universelle. Quand le mail d'une boutique ne donne qu'un lien vers sa page de suivi, elle ouvre aussi ce lien pour trouver le numéro, sur Internet seulement et jamais sur ton réseau. Compte environ 2 Go de disque et 350 Mo de mémoire au repos. Son profil de sécurité ne lui permet que de lire ses propres fichiers et d'écrire dans son dossier temporaire.

Le moteur ne fait pas partie de ce projet. Il est sous licence PolyForm Noncommercial 1.0.0 : usage personnel autorisé, usage commercial interdit.
