# Parcel Browser

This app runs [TRAWL](https://github.com/germondai/trawl), a real browser that Parcel Engine uses for carriers whose sites refuse anything else, such as Mondial Relay and DPD France. Once it is started, the **Parcel Butler** integration asks you in the repairs of Home Assistant to connect it to the engine. It has no setting of its own. Uninstall it if you no longer want it.

Expect about 3.5 GB of disk, 200 to 400 MB of memory when idle and around 800 MB while it reads a page. The browser stops after ten idle minutes. Its security profile only lets it read its own files and write to its temporary folders.

It opens carriers' tracking pages with the number of your parcel, and the postcode if the carrier asks for it. When its browser starts, it also asks a public service, such as ipify.org, for the public IP address of the connection, to set its time zone.

TRAWL is not part of this project. It is licensed under AGPL-3.0, and its source is at the address above.

## En français

Cette application exécute [TRAWL](https://github.com/germondai/trawl), un vrai navigateur dont Parcel Engine se sert pour les transporteurs dont le site refuse tout le reste, comme Mondial Relay et DPD France. Une fois qu'elle est démarrée, l'intégration **Parcel Butler** propose, dans les corrections de Home Assistant, de la relier au moteur. Elle n'a pas de réglage propre et peut être désinstallée à tout moment.

Prévoir environ 3,5 Go de disque, 200 à 400 Mo de mémoire au repos et environ 800 Mo pendant la lecture d'une page. Le navigateur s'arrête après dix minutes sans demande. Son profil de sécurité ne lui permet que de lire ses propres fichiers et d'écrire dans ses dossiers temporaires.

Il ouvre les pages de suivi des transporteurs avec le numéro du colis, et le code postal si le transporteur le demande. À son démarrage, il demande aussi l'adresse IP publique de la connexion à un service public, comme ipify.org, pour régler son fuseau horaire.

TRAWL ne fait pas partie de ce projet. Il est sous licence AGPL-3.0, et son code source est à l'adresse ci-dessus.
