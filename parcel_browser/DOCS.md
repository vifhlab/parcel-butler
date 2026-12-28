# Parcel Browser

This app runs [TRAWL](https://github.com/germondai/trawl), a real browser that Parcel Engine uses for carriers whose sites refuse anything else, such as Mondial Relay and DPD France. The **Parcel Butler** integration installs it when you turn on its "Use a browser" setting, and removes it when you turn that off: you have nothing to do here.

Expect about 3.5 GB of disk, 200 to 400 MB of memory when idle and around 800 MB while it reads a page. The browser stops after ten idle minutes. Its security profile only lets it read its own files and write to its temporary folders.

It opens carriers' tracking pages with the number of your parcel, and the postcode if the carrier asks for it. When its browser starts, it also asks a public service, such as ipify.org, for your home's public IP address, to set its time zone.

TRAWL is not part of this project. It is licensed under AGPL-3.0, and its source is at the address above.

## En français

Cette application fait tourner [TRAWL](https://github.com/germondai/trawl), un vrai navigateur dont Parcel Engine se sert pour les transporteurs dont le site refuse tout le reste, comme Mondial Relay et DPD France. L'intégration **Parcel Butler** l'installe quand tu actives son réglage « Utiliser un navigateur », et la retire quand tu le désactives : tu n'as rien à faire ici.

Compte environ 3,5 Go de disque, 200 à 400 Mo de mémoire au repos et environ 800 Mo pendant la lecture d'une page. Le navigateur s'arrête après dix minutes sans demande. Son profil de sécurité ne lui permet que de lire ses propres fichiers et d'écrire dans ses dossiers temporaires.

Il ouvre les pages de suivi des transporteurs avec le numéro de ton colis, et ton code postal si le transporteur le demande. À son démarrage, il demande aussi l'adresse IP publique de ta maison à un service public, comme ipify.org, pour régler son fuseau horaire.

TRAWL ne fait pas partie de ce projet. Il est sous licence AGPL-3.0, et son code source est à l'adresse ci-dessus.
