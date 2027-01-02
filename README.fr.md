# Parcel Butler

[![Read the documentation in English](https://img.shields.io/badge/Documentation-Read_in_English-0055A4?style=for-the-badge)](https://github.com/vifhlab/parcel-butler/blob/main/README.md)

[![Tests](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml)
[![Validation](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![Soutenir sur Ko-fi](https://img.shields.io/badge/Ko--fi-soutenir-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/vifhlab)

**Tous les colis dans Home Assistant : trouvés dans les mails, suivis auprès des transporteurs, sans compte de suivi ni serveur intermédiaire.**

![La page des colis sur un téléphone. À gauche, une seule liste : un pull à retirer avec l'adresse et le dernier jour, un casque en livraison entre 14 h et 16 h, des bottes prévues demain, un câble en douane. À droite, un colis ouvert : son numéro, sa commande, ses étapes, et les liens vers le transporteur et la commande.](docs/overview.fr.png)

*Captures de Home Assistant, avec des colis inventés.*

- **Une liste qui se remplit seule.** Les commandes et les numéros de suivi sont trouvés dans les mails des boutiques et des transporteurs, ouverts en lecture seule : Gmail, Outlook, iCloud, Yahoo ou toute boîte IMAP.
- **Un seul endroit au lieu de dix applications.** Étapes, jour prévu, point de retrait et dernier jour pour retirer, si le transporteur les donne. Certains transporteurs ne peuvent pas encore être lus, ou demandent une seconde application : voir [Boutiques et transporteurs](#boutiques-et-transporteurs).
- **Ce que les mails ne disent pas.** Un [compte Amazon ou Vinted Go](#comptes-marchands) donne les numéros manquants, et un [compte de transporteur](#comptes-de-transporteurs) liste les colis en route : DHL, InPost, PostNL, La Poste suisse, Airmee et Instabox, selon le pays (expérimental). Les deux sont facultatifs.
- **Prévenu au bon moment.** Des [notifications](#notifications) sur les téléphones, pour les étapes choisies, sans écrire d'automatisation. Un calendrier, des capteurs et des événements servent aux [automatisations](#automatisations).
- **Pas de surprise gâchée.** Le [mode cadeau](#mode-cadeau) masque le contenu des colis.
- **Respectueux de la vie privée.** Aucun service de suivi commercial : Home Assistant lit lui-même les mails, et les transporteurs sont interrogés directement depuis le réseau local. Voir [Données personnelles](#données-personnelles).

### Comment ça marche

1. Un mail confirme une commande : elle apparaît comme « Commandé ». Voir [Commandes](#commandes-pas-encore-expédiées).
2. Un mail annonce l'expédition : la commande devient un colis, avec son numéro de suivi. Sans numéro dans le mail, le colis attend dans « À compléter », où coller le numéro ou le lien.
3. L'application Parcel Engine, installée à côté de Home Assistant (environ 2 Go, sur amd64 ou aarch64), demande au transporteur où en est le colis, jusqu'à la livraison.

> Parcel Butler est un projet récent. Les mails sont compris en français, anglais, allemand, espagnol et italien, et les plus courants en néerlandais, portugais, polonais, suédois, danois et norvégien. Tout n'a pas encore été essayé : voir [Ce qui a été essayé](#ce-qui-a-été-essayé). Si un mail est ignoré ou mal lu, ouvrir un ticket, sans aucune donnée personnelle.

## Installer

Il faut Home Assistant 2025.12 ou plus récent. Avec Home Assistant OS, sur amd64 ou aarch64, le moteur de suivi est une application à installer, qui prend environ 2 Go. Le [navigateur](#les-transporteurs-qui-exigent-un-navigateur), facultatif, prend environ 3,5 Go de plus. Sinon, voir [Sans applications](#sans-applications).

### Depuis le Marketplace (Home Assistant 2026.11 ou plus récent)

[![Ouvrir ce dépôt dans le Marketplace de Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

Ce bouton ouvre le dépôt dans le Marketplace de Home Assistant. Installer **Parcel Butler**, puis redémarrer Home Assistant. Sans le bouton :

1. Paramètres, Marketplace, menu ⋮, Dépôts personnalisés.
2. Ajouter `https://github.com/vifhlab/parcel-butler`, type « Intégration ».
3. Installer « Parcel Butler » et redémarrer Home Assistant.

### Depuis HACS (Home Assistant 2025.12 à 2026.10)

[![Ouvrir ce dépôt dans HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

Avant 2026.11, le Marketplace ne fait pas partie de Home Assistant : il faut [HACS](https://www.hacs.xyz/). Ce bouton y ouvre le dépôt. Sinon : HACS, menu ⋮, Dépôts personnalisés, ajouter la même adresse, type « Intégration », puis installer « Parcel Butler » et redémarrer Home Assistant.

Jusqu'à 2026.2, l'intégration n'a pas d'icône.

### À la main

1. Télécharger `parcel_butler.zip` depuis les [versions publiées](https://github.com/vifhlab/parcel-butler/releases).
2. Dans la configuration de Home Assistant, vider ou créer le dossier `custom_components/parcel_butler` et y extraire le zip : `manifest.json` doit se trouver directement dedans.
3. Redémarrer Home Assistant.

## Configurer

[![Ouvrir Home Assistant et commencer à configurer l'intégration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=parcel_butler)

1. Installer le moteur : [ouvrir la page de **Parcel Engine**](https://my.home-assistant.io/redirect/supervisor_addon/?addon=7bb59d6c_parcel_engine&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler) dans Home Assistant, accepter d'ajouter le dépôt, appuyer sur **Installer**, puis sur **Démarrer**. L'installation peut prendre plusieurs minutes. L'application facultative [**Parcel Browser**](https://my.home-assistant.io/redirect/supervisor_addon/?addon=7bb59d6c_parcel_browser&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler) s'installe de la même façon, maintenant ou plus tard.
2. Paramètres, Appareils et services, Ajouter une intégration : **Parcel Butler**. Elle détecte le moteur, puis affiche les [réglages](#réglages).
3. Ajouter la première boîte mail dans la fenêtre qui suit. Pour les autres, ou si cette fenêtre ne s'ouvre pas (Home Assistant plus ancien), utiliser **Ajouter une boîte mail** sur la page de l'intégration.
4. Ouvrir **Parcel Butler** dans la barre latérale. La page est là dès que l'intégration est ajoutée : elle affiche les colis, et permet de les ajouter, de les compléter et de les actualiser. Si elle manque, recharger la page.

Home Assistant ne permet pas à une intégration d'afficher une carte sur sa propre page dans les paramètres, d'où cette page dans la barre latérale. Pour l'enlever, ouvrir le profil utilisateur et modifier la barre latérale.

**Pour afficher aussi les colis sur un tableau de bord** (facultatif), y ajouter la carte : ouvrir le tableau de bord, cliquer sur le crayon, puis sur **Ajouter une carte**, et chercher **Parcel Butler**. La carte s'adapte à la place disponible : compacte dans une demi-colonne, sur deux colonnes de colis quand elle est large.

### Réglages

Ils s'affichent à l'ajout de l'intégration, et se changent ensuite sur sa page :

| Réglage | Par défaut | Effet |
| --- | --- | --- |
| Code postal | vide | Certains transporteurs le demandent pour montrer un colis |
| Interroger l'Union postale universelle en dernier recours | activé | Lui envoie aussi le numéro d'un colis pour lequel un transporteur n'a pas de réponse. Utile pour le courrier international |
| Afficher les commandes pas encore expédiées | activé | Voir [Commandes](#commandes-pas-encore-expédiées). Désactivé, elles sont gardées de côté, sans notification, jusqu'à leur expédition |
| Afficher les colis sans numéro de suivi | activé | Désactivé, ceux connus par un mail qui ne donne pas leur numéro sont gardés de côté : ils n'apparaissent ni sur la page, ni dans la carte, les capteurs, le calendrier et les événements. Ils s'affichent quand un mail avec le même numéro de commande le donne. Certaines boutiques, comme Amazon, le donnent rarement |
| Garder les colis dont la livraison n'est pas confirmée | activé | Seulement pour les colis sans numéro de suivi, quand ils sont affichés. Activé, ils restent jusqu'à ce qu'un mail confirme la livraison ou qu'ils soient enlevés de la liste. Désactivé, ils quittent la liste tout seuls quelques jours après leur jour de livraison, et sont gardés de côté 90 jours, au cas où le réglage serait réactivé |
| Mode cadeau : masquer le contenu des colis | désactivé | Voir [Mode cadeau](#mode-cadeau) |
| Mode cadeau : masquer aussi le nom de la boutique | désactivé | Ne compte que si le mode cadeau est activé |
| Montrer les mails et les commandes à tous les utilisateurs | désactivé | Désactivé, seuls les administrateurs voient l'objet des mails et les boutons qui mènent au mail, à la commande et à la page de la boutique. Les colis eux-mêmes restent visibles par tous. Voir [Données personnelles](#données-personnelles) |
| Relever les boîtes mail toutes les | 10 min | |
| Garder les colis livrés pendant | 5 jours | À partir du jour où Parcel Butler l'apprend, si le transporteur ne répond que plus tard. Aussi la durée pendant laquelle un colis sans numéro reste après son jour de livraison, quand « Garder les colis dont la livraison n'est pas confirmée » est désactivé. Un colis à retirer reste 15 jours |
| À l'ajout ou à la relecture d'une boîte, remonter sur | 14 jours | |
| Garder une liste des mails ignorés | activé | Voir [Mails ignorés](#mails-ignorés). Désactivé sur une installation d'avant la 0.5.0-beta.8, tant que le réglage n'est pas activé |

Les réglages à cocher peuvent changer à tout moment, et s'appliquent aussitôt aux colis déjà connus. Seules les notifications déjà envoyées, ou non envoyées, restent telles quelles.

Les transporteurs sont interrogés plus ou moins souvent selon le colis, pour éviter d'être bloqué : toutes les 15 minutes quand il est en cours de livraison, 30 minutes le jour prévu, une heure en transit, 2 heures quand il est prêt à retirer ou juste annoncé, et 6 heures s'il est encore seulement annoncé après 3 jours. Quand un mail ou un compte indique que le colis se rapproche, ou quand le jour prévu arrive, le transporteur est interrogé à ce nouveau rythme sans attendre la fin du précédent. Le bouton **Actualiser** les interroge tout de suite.

Un mail transféré par quelqu'un d'autre compte aussi, par exemple celui d'une commande faite par un proche : son colis porte le nom de la boutique, pas celui de la personne.

Quand une boîte mail refuse la connexion, Home Assistant demande de se reconnecter : ouvrir la demande dans Paramètres, Corrections, ou sur la page de l'intégration. Seul le mot de passe ou la connexion est demandé, pas les autres réglages. Si plusieurs boîtes refusent, elles sont demandées l'une après l'autre. D'ici là, Parcel Butler ne lit plus la boîte, pour ne pas faire bloquer le compte. Le bouton d'actualisation de la carte fait un nouvel essai.

Chaque boîte mail a deux boutons. **Chercher les nouveaux mails** lit tout de suite ceux arrivés depuis la dernière lecture, sans attendre la prochaine. **Relire les anciens mails** reprend aussi ceux déjà lus, par exemple après un changement de réglage ou pour un colis manqué. Cette relecture prend quelques minutes quand il y a beaucoup de mails : la carte l'indique jusqu'à la fin, tout comme **Relecture des mails** sur la boîte. Elle remonte sur la durée du dernier réglage, complète ou corrige les colis déjà listés et ajoute ceux qui ont été manqués. Jusqu'à la fin, elle ne fait bouger ni la liste, ni les entités, ni le calendrier : ce qu'elle trouve s'affiche à la fin, sans les colis déjà livrés entre-temps, et un ancien colis avec un numéro de suivi une fois que son transporteur a répondu. Les colis enlevés de la liste ne reviennent pas, sauf un colis qui n'avait pas de numéro de suivi, si un mail suivant le donne. Quand un colis en route est enlevé, les autres colis de sa commande ne s'affichent pas non plus tant qu'ils n'ont pas de numéro ; quand un colis déjà livré est enlevé, ils s'affichent.

Ce que plusieurs mails disent du même colis est combiné, quel que soit leur ordre d'arrivée et la boîte où ils se trouvent : la boutique, la commande, le numéro, le jour de livraison. Cela n'est fait que s'ils donnent le même numéro de suivi ou le même numéro de commande, pour toutes les boutiques et tous les transporteurs. Un numéro de commande de moins de 8 caractères ne compte que dans la même boutique, car beaucoup utilisent les mêmes. Dans le doute, par exemple quand une commande arrive en plusieurs colis, rien n'est modifié : une boutique qui ne donne jamais de numéro de commande peut alors avoir plusieurs lignes pour le même colis.

Chaque source complète les autres :

- **Étapes** : celles du transporteur, plus celles que le compte marchand donne avant ou après. Si le transporteur ne répond pas ou ne connaît pas le colis, celles du compte s'affichent à la place.
- **Jour prévu** : celui du transporteur. S'il n'en donne pas, ou s'il est injoignable, le dernier jour donné par un mail ou un compte.
- **Livraison** : quand un mail ou un compte annonce la livraison en premier, le transporteur est encore interrogé, pendant un jour, pour ses dernières étapes et l'heure.
- **Heures de livraison** : celles du transporteur, d'un compte ou d'un mail. Le mail que le transporteur envoie le matin est souvent plus précis que son site : le créneau le plus étroit ou le plus récent s'affiche.
- **Comptes** : quand un mail annonce qu'un colis sans numéro avance, le compte de sa boutique est lu aussitôt, ou 5 minutes après sa dernière lecture, sans attendre son tour. Il en va de même pour un colis déjà présent dans un compte, chez un marchand ou un transporteur.
- **Point de retrait** : son nom et son adresse, donnés par le transporteur, ou sinon par le mail qui annonce l'arrivée du colis. Le dernier jour pour le retirer et les horaires d'ouverture s'affichent quand le transporteur les donne.
- **Un autre transporteur pour la fin du trajet**, comme pour beaucoup de colis venus de l'étranger : ses étapes rejoignent celles du premier, et la carte nomme les deux. Cela n'est fait que si le premier transporteur donne le numéro chez l'autre.
- **Ce qui est demandé au destinataire** : des taxes à payer, avec leur montant et la page de paiement quand le transporteur les donne, un numéro fiscal, un document, une adresse ou un rendez-vous. La carte le dit en rouge, comme pour un colis qui repart vers l'expéditeur.

### Liens dans les mails des boutiques

Certaines boutiques ne donnent pas de numéro dans leur mail, seulement un bouton vers une page de suivi. Quand le mail ne donne rien d'autre, Parcel Butler suit ce lien pour trouver le numéro :

- Les pages d'AfterShip, Narvar, Sendcloud, parcelLab, ShipStation, 17TRACK et Shopify, entre autres, sont comprises, et les liens qui servent aux boutiques à compter les clics sont suivis. **La boutique peut alors voir que son lien a été ouvert**, comme après un clic du destinataire.
- Une page qui demande de se connecter, comme chez Amazon, ou de saisir le numéro de commande ne donne rien : le numéro vient alors des mails du transporteur, d'un [compte](#comptes-marchands), ou d'un ajout à la main.
- Au plus 3 liens d'un mail sont ouverts, et seulement des adresses sur Internet, jamais celles du réseau local. Si le numéro n'y est pas encore, Parcel Butler redemande plus tard.
- Il faut l'application Parcel Engine. Avec un moteur [installé sans application](#sans-applications), seuls les liens qui contiennent le numéro sont compris.

Si une boutique est ignorée, ouvrir un ticket avec son nom.

La carte commence par les colis à compléter. Viennent ensuite les colis en cours : d'abord ceux à retirer, puis ceux en livraison, puis les autres par date prévue, commandes pas encore expédiées comprises, et enfin ceux sans date. Les colis livrés terminent la liste, du plus récent au plus ancien.

Chaque colis porte le nom de l'article commandé quand il est connu, avec la boutique et le transporteur en dessous. L'information vient des mails de la boutique, quelle qu'elle soit, ou du compte Amazon ou Vinted Go. Dans un mail, un article n'est reconnu que par sa quantité, son numéro d'article ou des données destinées aux programmes : beaucoup de boutiques donnent l'un des trois, dans le mail qui confirme la commande ou dans celui qui l'expédie, mais pas toutes. Les transporteurs ne savent pas ce que contient un colis. Sans cette information, le colis porte le nom de la boutique. Un nom donné à la main passe en premier, et l'article commandé vient ensuite.

Dans la carte, ouvrir un colis pour voir son numéro de suivi, sa commande et son historique. **Ouvrir le mail** mène au dernier mail qui dit où il en est, hors mail d'assurance, avec Gmail, Outlook, Fastmail et iCloud. Pour Gmail, il s'ouvre dans le navigateur, sur un ordinateur ou un téléphone. Sur un téléphone, un mail tout juste mis à la corbeille, ou sorti de celle-ci, mène à la boîte de réception jusqu'à la relève suivante. Le bouton n'apparaît pas sur les tablettes. Pour Outlook, il s'ouvre aussi dans le navigateur. Si la boîte a été ajoutée avant la version 0.1.0-beta.9, la reconfigurer pour se reconnecter et autoriser les liens. Pour iCloud, il n'apparaît que sur iPhone, iPad ou Mac, et ouvre l'app Mail, où le compte doit être configuré. Pour les autres messageries, aucun lien vers un mail précis n'est connu. **Voir la commande** mène à la commande sur le site de la boutique, quand son mail en donne le lien. Pour Amazon, dont les mails ne le donnent pas, l'adresse est composée à partir du numéro de commande. La boutique peut demander une connexion. **Modifier** change le nom du colis, son transporteur ou son numéro. Un autre transporteur ou un autre numéro fait repartir le suivi de zéro.

L'interface et la carte suivent la langue de Home Assistant : anglais, français, allemand, espagnol ou italien, et anglais pour toute autre langue. Les corrections sont bienvenues.

### Photo de la livraison

Quand le livreur a pris une photo, elle s'affiche dans la carte à l'ouverture du colis, et l'entité image « Photo de la dernière livraison » montre la plus récente. Elle accompagne aussi la notification de la livraison, [sur les téléphones](#notifications).

Elle vient du [compte Amazon](#amazon), pour les colis qu'Amazon livre lui-même, et du mail « livré » de :

| Expéditeur | Emplacement de la photo |
| --- | --- |
| Colissimo, Evri, Amazon | À une adresse donnée par le mail : Parcel Butler l'y télécharge, et l'expéditeur peut le voir |
| UPS, FedEx, Walmart | Dans le mail lui-même : rien n'est téléchargé |

- Aucune autre image d'un mail n'est jamais ouverte : beaucoup ne servent qu'à dire à l'expéditeur que le mail a été lu.
- La photo est gardée dans Home Assistant, et supprimée quand le colis quitte la liste. Une sauvegarde faite entre-temps en contient une copie, et une notification déjà reçue garde la sienne.
- L'adresse ne reste pas valable longtemps, 10 jours chez Colissimo. Pour un colis déjà dans la liste, utiliser « Relire les anciens mails » sur la boîte mail.
- Un mail qui parle de plusieurs colis ne donne pas de photo, car rien ne dit duquel il s'agit.

Si une photo manque, ouvrir un ticket, sans le mail ni la photo.

### Mode cadeau

Pour ne pas gâcher une surprise, activer **Mode cadeau** dans les réglages. Le contenu des commandes n'apparaît alors nulle part : page, carte, capteurs, calendrier, événements et actions.

- L'objet des mails est masqué aussi, car il nomme souvent l'article, tout comme les boutons **Ouvrir le mail** et **Voir la commande**. Le lien de suivi ne reste que s'il mène au site du transporteur.
- La boutique, le transporteur, le numéro de suivi, le numéro de commande, les étapes et les noms donnés à la main restent visibles.
- Pour masquer aussi la boutique, activer en plus **Mode cadeau : masquer aussi le nom de la boutique**. Le colis porte alors son numéro de suivi, ou à défaut le nom de son transporteur. Son numéro de commande est masqué, car il trahit souvent la boutique, tout comme la photo de la livraison et le transporteur quand c'est la boutique elle-même, par exemple Amazon. Dans les étapes, « … » remplace le nom de la boutique. Les capteurs des comptes marchands et les diagnostics nomment toujours les boutiques.
- Il s'applique à tous les colis. Le désactiver pour tout revoir : rien n'est perdu, car Parcel Butler connaît toujours le contenu, pour relier les mails aux colis.
- Il peut être activé et désactivé à tout moment, quelle que soit la date d'arrivée des colis. Que le mode soit activé ou non, l'historique de Home Assistant ne garde jamais le contenu ni la boutique, sauf ce qui a été enregistré avant la version 0.3.0-beta.10. Seules les notifications déjà envoyées restent.

## Le moteur

Parcel Butler a besoin de l'application **Parcel Engine**, qui interroge les transporteurs. Elle s'installe à la main, et Parcel Butler ne modifie jamais les applications sans confirmation : quand il manque quelque chose, Home Assistant le signale dans Paramètres, à la rubrique Corrections.

| Message | Que faire |
| --- | --- |
| L'application n'est pas installée | Suivre le lien, puis appuyer sur **Installer** et **Démarrer**. La page des colis le signale aussi |
| Application arrêtée | Valider pour la démarrer. Pour que Home Assistant la relance si elle plante, activer **Chien de garde** sur sa page |
| Application à mettre à jour | Valider : la version requise par Parcel Butler est installée, après une sauvegarde de l'application. La liste des mises à jour convient aussi |
| Le moteur attend un réglage | Valider pour lui relier le navigateur, ou l'en détacher, et le redémarrer |

Les colis sont toujours suivis avec un moteur plus ancien, jusqu'à sa mise à jour. Après la suppression de l'intégration, désinstaller aussi les applications, depuis leurs pages.

### Les transporteurs qui exigent un navigateur

Certains sites refusent tout ce qui n'est pas un vrai navigateur. Pour eux, installer une seconde application, **Parcel Browser** : [ouvrir sa page](https://my.home-assistant.io/redirect/supervisor_addon/?addon=7bb59d6c_parcel_browser&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler), appuyer sur **Installer**, puis sur **Démarrer**, et confirmer dans les corrections que le moteur peut s'en servir. Quand un colis attend cette application, Home Assistant et la page des colis le signalent. Elle peut être désinstallée à tout moment. Prévoir environ 3,5 Go de disque, 200 à 400 Mo de mémoire au repos et jusqu'à 1 Go pendant la lecture d'une page.

| | Transporteurs |
| --- | --- |
| L'exigent | Mondial Relay, DPD France, et à l'étranger Azul Cargo, Costco Logistics, FM Transportes, GlobalPost, Kolay Gelsin, Loggi, Mandaê, OCASA, Poșta Moldovei, Stallion Express, toyou, Trendyol Express, Western Bid, Zoom |
| S'en servent quand leur site refuse une demande | DHL (Allemagne), UPS, Chronopost, DPD Portugal, et d'autres |
| Demandent un navigateur adapté à eux, ce que cette application n'est pas | FedEx, USPS, SF Express, DPD Grèce, J&T Express au Brésil et en Malaisie, et d'autres |

Cette liste vient de la documentation du moteur. DHL refuse les demandes du moteur : le navigateur ouvre donc sa page de suivi et Parcel Butler lit ce qu'elle affiche, sans le jour de livraison prévu. Un site peut quand même la refuser, ou changer. Passer un tel contrôle peut aussi être contraire aux conditions d'utilisation d'un site : l'utilisation du navigateur relève du choix de chacun, et il peut être désinstallé à tout moment.

### Sans applications

Avec Home Assistant Container, lancer `ghcr.io/plhery/universal-parcel-scraper:0.1941.0` avec Docker sur le réseau local, et saisir son adresse à l'ajout de l'intégration. Les mises à jour se font alors à la main. Pour les transporteurs qui exigent un navigateur, lancer aussi `ghcr.io/germondai/trawl:2.0.1` et donner son adresse au moteur, dans `FLARESOLVERR_URL`. Mettre `SCRAPER_PROVIDERS` à une valeur vide pour que l'Union postale universelle ne soit pas interrogée. Ne pas exposer le moteur sur Internet.

## Messageries

| Messagerie | Connexion |
| --- | --- |
| Gmail | [mot de passe d'application](#gmail) |
| iCloud, Yahoo, AOL, Fastmail | mot de passe d'application |
| Outlook, Hotmail, Live, Microsoft 365 | [connexion Microsoft](#outlook-hotmail-et-live) |
| Partout : GMX, mail.com, Zoho, IONOS, OVHcloud, Gandi | mot de passe ou mot de passe d'application, selon la messagerie |
| Allemagne, Autriche, Suisse : A1, Bluewin, GMX, Infomaniak, IONOS, Posteo, STRATO, T-Online, Vodafone, WEB.DE | mot de passe ou mot de passe d'application, selon la messagerie |
| Belgique, Pays-Bas : KPN, Proximus, Ziggo | mot de passe ou mot de passe d'application, selon la messagerie |
| France : Bouygues, Free, La Poste, Orange, SFR | mot de passe ou mot de passe d'application, selon la messagerie |
| Irlande, Royaume-Uni : BT, Sky, Virgin Media | mot de passe ou mot de passe d'application, selon la messagerie |
| Italie, Portugal : Libero, SAPO, Tiscali, Virgilio | mot de passe ou mot de passe d'application, selon la messagerie |
| Pologne, Russie, Tchéquie : Mail.ru, o2.pl, Onet, Seznam, WP, Yandex | mot de passe ou mot de passe d'application, selon la messagerie |
| Amérique : AT&T, Bell, BOL, UOL | mot de passe ou mot de passe d'application, selon la messagerie |
| Asie, Océanie : Daum, Naver, NetEase, QQ, Telstra, Xtra | mot de passe ou mot de passe d'application, selon la messagerie |
| Toute autre messagerie IMAP | « Autre », avec l'adresse de son serveur |

Un mot de passe d'application est un mot de passe à part, créé dans les réglages de sécurité du compte mail, pour une seule application. Si la messagerie en propose un, l'utiliser : le mot de passe habituel est alors souvent refusé.

La liste commence par les plus grandes, puis celles du pays réglé dans Home Assistant. Certaines demandent d'activer l'IMAP dans leurs réglages. Yahoo a le même serveur pour toutes ses adresses, comme yahoo.fr ou yahoo.de, sauf au Japon. Leurs serveurs viennent de [la base de Thunderbird](https://github.com/thunderbird/autoconfig) ou de leur documentation.

Proton Mail et Tuta n'ont pas d'accès IMAP direct : rediriger les mails de livraison vers une autre boîte.

### Gmail

Activer la validation en deux étapes dans le compte Google, puis créer un [mot de passe d'application](https://myaccount.google.com/apppasswords) et le saisir dans Parcel Butler. Il donne accès à toute la boîte, que Parcel Butler ouvre en lecture seule. Il reste dans Home Assistant, et peut être supprimé sur la même page à tout moment.

Google [ne propose pas de mot de passe d'application](https://support.google.com/accounts/answer/185833) à certains comptes : compte professionnel ou scolaire, Protection Avancée, ou validation en deux étapes par clés de sécurité seulement. Dans ce cas, transférer les mails de livraison vers une autre boîte avec un filtre Gmail.

### Outlook, Hotmail et Live

Microsoft n'accepte plus les mots de passe en IMAP : la connexion se fait sur sa page, sans rien avoir à créer.

1. Dans Parcel Butler, choisir Outlook et saisir l'adresse de la boîte.
2. Ouvrir la page affichée, saisir le code et se connecter. Microsoft demande si Parcel Butler peut lire les mails en IMAP, et peut dire que son éditeur n'est pas vérifié.
3. Choisir les [dossiers à lire](#dossiers-à-lire).
4. Pour le bouton « Ouvrir le mail », autoriser les liens et saisir un deuxième code, avec le même compte. Microsoft laisse alors Parcel Butler voir la liste des mails, sans leur contenu. Il est aussi possible de terminer sans les liens.
5. Si la boîte refuse l'accès, activer l'IMAP dans les réglages d'Outlook.com, dans Courrier, Transfert et IMAP.

Home Assistant communique directement avec Microsoft, et l'accès reste stocké localement. Il peut être retiré dans le [compte Microsoft](https://account.live.com/consent/Manage). Un compte professionnel ou scolaire peut demander l'accord de son administrateur. S'il est refusé, créer dans Outlook une règle qui **redirige** les mails de livraison vers une autre boîte lue ici. La préférer à « transférer », qui remplace l'expéditeur d'origine : un mail transféré est lu aussi, mais sa boutique n'est alors connue que par les lignes que la messagerie recopie au-dessus du texte.

### Dossiers à lire

Une fois la boîte connectée, Parcel Butler affiche la liste de ses dossiers : choisir ceux à lire. `INBOX` est la boîte de réception, déjà choisie. Elle suffit, sauf si une règle ou un filtre range les mails de livraison dans un autre dossier. Les dossiers rangés dans un autre, `INBOX` compris, ne sont pas lus avec lui : ajouter chacun d'eux.

Pour changer les dossiers plus tard, appuyer sur la roue dentée de la boîte, sur la page de l'intégration, puis **Choisir les dossiers à lire**. Le mot de passe n'est pas redemandé.

Les noms sont ceux que donne le serveur de mail, et peuvent différer de ceux que le logiciel de messagerie affiche :

| Messagerie | À savoir |
| --- | --- |
| Gmail | Les libellés remplacent les dossiers. `INBOX` comprend les onglets Promotions, Réseaux sociaux et Notifications. Pour lire toute la boîte, mails archivés compris, choisir seulement `[Gmail]/Tous les messages` : il ne laisse de côté que le spam et la corbeille. Les noms qui commencent par `[Gmail]/` suivent la langue de Gmail. Gmail peut masquer n'importe quel libellé de la liste, y compris Tous les messages et Corbeille : s'il en manque un, ouvrir Gmail sur un ordinateur, puis les paramètres, **Voir tous les paramètres**, **Libellés**, et cocher **Afficher dans IMAP** à côté de lui. |
| Outlook | `INBOX` comprend les onglets Prioritaire et Autres. Les catégories ne sont pas des dossiers et ne peuvent pas être lues à part. |
| iCloud | Certains noms sont en anglais, comme `Deleted Messages` pour la corbeille. Les boîtes « Sur mon Mac » ne sont pas chez iCloud et ne peuvent pas être lues. |
| Fastmail | Avec des libellés à la place des dossiers, `Archive` contient les mails sans libellé. |
| OVHcloud et quelques autres | Les dossiers sont souvent rangés dans `INBOX`, avec un point entre les deux : `INBOX.Colis`. |

Aucune messagerie autre que Gmail n'est connue ici pour avoir un dossier qui contient toute la boîte. Avec les autres, ajouter chaque dossier qui reçoit des mails de livraison.

Un dossier déjà choisi n'apparaît plus dans la liste. Si un autre manque malgré tout, son nom exact peut aussi être saisi, à condition que le serveur de mail y donne accès.

### Changer le mot de passe ou l'adresse

Sur la page de l'intégration, appuyer sur la roue dentée de la boîte, puis **Changer l'adresse, le mot de passe ou la connexion**. Un mot de passe laissé vide reste inchangé, sauf avec un autre serveur IMAP : il faut alors le saisir, pour qu'il ne soit jamais envoyé à un serveur pour lequel il n'a pas été donné. Avec Outlook, cela refait la connexion à Microsoft, ce qui permet aussi d'autoriser les liens vers les mails s'ils avaient été refusés la première fois.

## Comptes marchands

Facultatif. Un compte s'ajoute aux boîtes mail et ne les remplace pas : ce que le marchand et les mails disent d'un colis est combiné, s'ils donnent le même numéro de suivi, de commande ou d'expédition. Sur la page de l'intégration, utiliser **Ajouter un compte marchand**. Il est lu toutes les 30 minutes environ, quel que soit l'intervalle des boîtes mail, quand un mail annonce qu'un de ses colis avance, ou à la demande : **Actualiser le compte** sur sa page, ou **Actualiser** pour tout. Il est alors interrogé au plus toutes les 5 minutes : en cas de demande trop rapprochée, un message indique quand réessayer.

Aucun des deux marchands ne propose d'accès officiel pour cela. Parcel Butler lit les pages visibles par le titulaire du compte, donc un changement de leur côté peut l'arrêter jusqu'à une mise à jour. Voir [Ce qui a été essayé](#ce-qui-a-été-essayé).

### Amazon

À lire avant d'ajouter le compte :

- **L'accès porte sur tout le compte Amazon**, pas seulement sur les commandes. Il reste dans Home Assistant, et dans ses sauvegardes.
- **Le mot de passe n'est jamais transmis à Parcel Butler.** La connexion se fait sur les pages d'Amazon, dans le navigateur, avec n'importe quelle validation en deux étapes.

Pour l'ajouter :

1. Choisir le site Amazon et saisir l'adresse du compte, puis ouvrir le lien vers la page de connexion d'Amazon. Un ordinateur est plus pratique qu'un téléphone, où l'application Amazon peut s'ouvrir à la place.
2. Se connecter comme d'habitude. Si Amazon affiche un contrôle anti-robot, y répondre soi-même : un programme ne peut pas s'y connecter, et Parcel Butler n'essaie pas.
3. Amazon finit sur **une page introuvable**. C'est normal : copier son adresse entière, qui contient `maplanding`, et la coller dans Parcel Butler dans les minutes qui suivent. Ne pas partager cette adresse.

Parcel Butler est alors enregistré comme un appareil, à la façon de l'intégration Alexa Devices de Home Assistant. Il apparaît sous le nom « Parcel Butler » dans les appareils du compte. Il ouvre la liste des commandes des 30 derniers jours (50 au plus) et la page de suivi de celles qui ne sont pas encore livrées. Il continue de suivre une commande plus ancienne encore en route, une fois qu'il l'a vue, et ouvre la page de suivi d'un colis plus ancien quand un mail d'Amazon y mène.

Beaucoup de colis sont livrés par Amazon lui-même. Aucun transporteur ne connaît leur numéro : leurs étapes viennent alors de la page de suivi d'Amazon.

Pour ces colis, Parcel Butler montre aussi ce qu'Amazon donne sur cette page :

- **Le nombre d'arrêts avant la livraison**, le jour même. Tant que le livreur est proche, la page de ces colis est lue toutes les 10 minutes environ, pour 3 d'entre eux au plus.
- **La photo de la livraison**, quand le livreur en a pris une. Elle s'affiche dans la carte à l'ouverture du colis, et l'entité image « Photo de la dernière livraison » montre la plus récente. [En savoir plus](#photo-de-la-livraison).

Sites : amazon.ae, .ca, .co.uk, .co.za, .com, .com.au, .com.be, .com.br, .com.mx, .com.tr, .de, .es, .fr, .ie, .in, .it, .nl, .pl, .sa, .se et .sg. Pas le Japon, dont les comptes se connectent autrement. Le jour prévu est compris dans les [langues des mails](#langues-et-pays).

### Vinted Go

Saisir l'adresse du compte Vinted. Vinted Go envoie un mail avec un lien : copier le lien sans l'ouvrir, et le coller dans Parcel Butler. Il n'y a pas de mot de passe.

Seuls les colis transportés par Vinted Go sont trouvés. Un achat Vinted envoyé avec un autre transporteur dépend toujours de ses mails, ou du numéro ajouté à la main. Le compte est lu chez Vinted Go, le transporteur, car Vinted lui-même n'offre aucun accès aux acheteurs : le sien est [réservé à des vendeurs professionnels choisis](https://pro-docs.svc.vinted.com), et son site est protégé contre les programmes, une protection que Parcel Butler ne contourne pas. Les mails de Vinted ne donnent pas de numéro de commande : c'est donc le titre exact de l'article qui les relie aux mails de Vinted Go et au compte. Si deux achats en route ont le même titre, rien n'est associé.

### Si un marchand refuse

Quand un marchand affiche un contrôle anti-robot, Parcel Butler ne contourne pas ce contrôle : il ne demande plus rien pendant 6 heures, même si Home Assistant redémarre, et Home Assistant affiche un message dans Paramètres, à la rubrique Corrections. Quand l'accès n'est plus accepté, Home Assistant demande de se reconnecter, comme pour une boîte mail. Il faut utiliser le même compte. Les mails sont toujours lus.

Pour retirer l'accès, supprimer le compte sur la page de l'intégration : Parcel Butler demande aussi au marchand de l'oublier, quand c'est possible. Pour Amazon, vérifier dans les appareils du compte que « Parcel Butler » a disparu.

## Comptes de transporteurs

> **Expérimental.** Aucun de ces six comptes n'a encore été essayé avec un vrai compte, seulement en simulation : la connexion ou la lecture des colis peut échouer. Les retours sont utiles, que cela marche ou non : [indiquer le résultat](https://github.com/vifhlab/parcel-butler/issues/new?template=carrier_account.yml) (formulaire en anglais, réponses en français acceptées), sans aucune donnée personnelle. Voir aussi [Ce qui a été essayé](#ce-qui-a-été-essayé).

Facultatif. Un compte client chez un transporteur liste les colis envoyés à son titulaire : ils arrivent dans Parcel Butler avec leur numéro, même quand aucun mail ne le donne. Il s'ajoute aux boîtes mail et aux comptes marchands : un même numéro de suivi fait un seul colis. Sur la page de l'intégration, utiliser **Ajouter un compte de transporteur**. Il est lu aussi souvent qu'un compte marchand, et a le même bouton **Actualiser le compte**.

Pour la plupart, la connexion et les vérifications éventuelles se font sur la page du transporteur, dans le navigateur. Le mot de passe n'arrive jamais dans Parcel Butler. Il reste ensuite à copier l'adresse de la dernière page et à la coller. Ne pas partager cette adresse. Airmee et Instabox n'ont pas de mot de passe : ils envoient un code, à saisir dans Parcel Butler.

Aucun de ces transporteurs ne propose d'accès officiel pour cela. Parcel Butler se connecte au service de leur application ou de leur site, avec son identifiant public, et dit pour le reste qu'il est Home Assistant. Le transporteur peut l'arrêter à tout moment.

### DHL (Allemagne)

Pour les comptes clients de dhl.de. **DHL ne répond qu'en Allemagne** : Home Assistant doit être connecté à Internet depuis ce pays. Les comptes de DHL dans d'autres pays et ceux de DHL Express sont autre chose.

L'adresse de la dernière page commence par `dhllogin://` et aucun navigateur ne la montre dans sa barre d'adresse, un ordinateur est donc nécessaire :

1. Ouvrir un nouvel onglet, appuyer sur `F12` (sur un Mac : `Cmd+Option+I`), choisir **Réseau** et activer **Conserver le journal** (**Conserver les journaux** dans Firefox).
2. Dans cet onglet, ouvrir la page de connexion que donne Parcel Butler, et se connecter. La page semble ensuite s'arrêter, c'est normal.
3. Trouver la ligne qui commence par `dhllogin:` et copier son **URL de requête**, en entier. Firefox n'affiche pas cette ligne : sélectionner la dernière, et copier l'en-tête de réponse **Location**.
4. La coller dans Parcel Butler dans les minutes qui suivent.

Le compte donne toutes les étapes, en allemand, l'heure prévue, et le point de retrait une fois le colis sur place. Ces colis n'ont plus besoin de l'[App navigateur](#les-transporteurs-qui-exigent-un-navigateur). Les lettres, les colis archivés et ceux envoyés depuis le compte sont laissés de côté.

### InPost (Pologne et Italie)

Choisir le pays du compte, ouvrir la page de connexion et se connecter avec le numéro de téléphone. La barre d'adresse montre alors une adresse qui commence par `https://account.inpost-group.com/callback` : la copier en entier et la coller.

L'auteur du programme repris ici n'avait pas encore vu de colis italien : l'Italie est donc la moins sûre des deux.

Le compte donne la consigne et, en Pologne, le dernier jour pour retirer le colis. Ses étapes sont en anglais, comme InPost les nomme. Parcel Butler ne lit jamais le code qui ouvre la consigne.

### PostNL (Pays-Bas et Belgique)

Pour les comptes de postnl.nl et postnl.be. Ouvrir la page de connexion et se connecter comme d'habitude. La dernière page reste vide, c'est normal : copier son adresse entière, qui commence par `https://www.postnl.nl/silent-renew`, et la coller.

Le compte donne toutes les étapes, l'heure prévue, le point de retrait et le dernier jour pour retirer le colis. PostNL écrit en néerlandais si Home Assistant est en néerlandais, et en anglais sinon. Les colis envoyés depuis le compte sont laissés de côté.

### La Poste suisse

Pour le compte SwissID utilisé sur post.ch ou dans l'application Post. Un ordinateur est nécessaire, car la dernière adresse ne reste pas dans la barre d'adresse :

1. Ouvrir un nouvel onglet, appuyer sur `F12` (sur un Mac : `Cmd+Option+I`), choisir **Réseau** et activer **Conserver le journal** (**Conserver les journaux** dans Firefox).
2. Dans cet onglet, ouvrir la page de connexion que donne Parcel Butler, et se connecter. La page d'arrivée présente l'application Post, c'est normal.
3. Écrire `callback` dans le filtre, choisir la ligne qui commence par `https://app.post.ch/mainapp/auth/callback` et copier son **URL de requête**, en entier.
4. La coller dans Parcel Butler dans les minutes qui suivent.

Le compte donne le numéro, l'expéditeur, le jour prévu, l'office où un colis attend et si des taxes sont à payer. Les étapes viennent du site de La Poste suisse, interrogé lui aussi. Si le compte a plusieurs profils, c'est le profil privé qui est lu. Les colis envoyés depuis le compte sont laissés de côté.

### Airmee (Suède et Danemark)

Saisir le numéro de téléphone donné aux boutiques, puis le code qu'Airmee envoie par SMS. Le compte donne toutes les étapes et le créneau de livraison.

### Instabox (Suède, Danemark, Finlande, Norvège, Pays-Bas, Belgique)

Saisir l'adresse mail ou le numéro de téléphone du compte Instabox, puis le code reçu. Le compte donne l'état de chaque colis, son heure prévue, le nombre d'arrêts avant la livraison, et pour une consigne son adresse, ses horaires et le dernier jour pour retirer le colis. Parcel Butler ne lit jamais le code qui ouvre la consigne. Les retours et les colis envoyés depuis le compte sont laissés de côté.

Airmee et Instabox ne permettent pas de retirer un accès : après la suppression du compte, Parcel Butler l'oublie, mais il n'est pas annulé chez eux.

### Autres transporteurs

Beaucoup ont été étudiés. Leurs colis sont toujours trouvés dans les mails, ou avec un numéro ajouté à la main.

- **UPS My Choice, FedEx Delivery Manager, La Poste et Chronopost** : aucun accès utilisable à la liste d'un compte n'a été trouvé.
- **Mondial Relay, DPD, Hermes, bpost, PostNord, Posti et USPS** : il faudrait des clés tirées de leur application, se faire passer pour elle, ou contourner un contrôle contre les programmes. Parcel Butler ne le fait pas.

## Boutiques et transporteurs

Les mails de toute boutique sont lus quand ils confirment une commande ou annoncent une expédition, qu'elle soit dans cette liste ou non. Celles-ci sont reconnues par leur nom :

| Surtout en | Boutiques |
| --- | --- |
| Plusieurs pays | Amazon, eBay, AliExpress, Alibaba, Temu, SHEIN, Etsy, Vinted, Zalando, ASOS, H&M, Zara, Mango, Uniqlo, Nike, adidas, Decathlon, IKEA, Lidl, Carrefour, Costco, MediaMarkt, Leroy Merlin, ManoMano, Back Market, Rakuten, Veepee, Sephora, Zooplus, iHerb, Banggood, Action, Apple, Samsung, Google Store, Dell, HP, Lenovo |
| Allemagne, Autriche, Suisse | Otto, Kaufland, ABOUT YOU, Saturn, Thalia, Tchibo, Douglas, notebooksbilliger.de, Alternate, Conrad, Kleinanzeigen, Galaxus, Digitec |
| Belgique, Pays-Bas | bol, Coolblue, Wehkamp, HEMA, Marktplaats |
| France | Leboncoin, E.Leclerc, Cdiscount, Fnac, Darty, Boulanger, Showroomprivé, La Redoute, Castorama, Conforama, BUT, Maisons du Monde, Auchan, Intermarché, Cultura, Micromania, LDLC, Materiel.net, TopAchat, Rue du Commerce, Nocibé, Yves Rocher, Kiabi, Spartoo, Sarenza, Oscaro, Truffaut |
| Irlande, Royaume-Uni | Argos, Currys, John Lewis, Marks & Spencer, Next, Very, Boots, Screwfix |
| Espagne, Italie | Unieuro, IBS, El Corte Inglés, PcComponentes, Wallapop |
| Europe du Nord et de l'Est, Turquie | Elgiganten, Elkjøp, Boozt, CDON, Verkkokauppa.com, Allegro, Empik, Alza, eMAG, Trendyol, Hepsiburada |
| Amérique | Walmart, Target, Best Buy, The Home Depot, Lowe's, Wayfair, Newegg, Chewy, Macy's, Poshmark, Canadian Tire, Mercado Libre, Magazine Luiza |
| Asie, Océanie | Shopee, Lazada, Flipkart, Myntra, JB Hi-Fi, Kogan |

Le catalogue du moteur compte plus de 5 500 transporteurs, du monde entier : DHL, UPS, FedEx, DPD, GLS et InPost, la poste de la plupart des pays, et des transporteurs comme Chronopost, Mondial Relay, Colis Privé, Evri, Hermes, BRT, SEUR, PostNord, Packeta, OnTrac, Purolator, Delhivery ou YunExpress. Y figurer ne veut pas dire que cela marche déjà : voir [ce qui a été essayé](#ce-qui-a-été-essayé). Certains, comme Mondial Relay et DPD France, [exigent un navigateur](#les-transporteurs-qui-exigent-un-navigateur). Un transporteur peut changer son site ou bloquer les demandes pendant un temps : la carte le dit et Parcel Butler réessaie.

**Les colis sans numéro**, fréquents avec Amazon, s'affichent, sauf si ce réglage est désactivé. Un [compte Amazon](#amazon) donne leur numéro, et retire ceux livrés depuis plus longtemps que la durée de conservation des colis livrés. Ils avancent quand même grâce aux mails : expédié, en livraison, livré.

### Commandes pas encore expédiées

Elles viennent des mails qui confirment une commande, et du [compte Amazon](#amazon). Une commande fait une seule ligne, même si elle part ensuite en plusieurs colis.

- **Le mail doit donner le numéro de commande**, ou le titre de l'article pour Vinted. Sans lui, rien ne pourrait relier la commande à son colis, elle n'est donc pas affichée.
- **Si le mail d'expédition ne répète pas ce numéro**, le colis apparaît à côté de sa commande. La commande peut être retirée à la main ; sinon, elle quitte la liste toute seule.
- **Une commande quitte la liste** si un mail dit qu'elle est annulée, ou 30 jours après son jour prévu, ou après son mail si elle n'en a pas. Si elle est expédiée plus tard, elle revient.
- **Les courses à retirer en voiture** (Auchan Drive et autres drives), **les repas, billets et téléchargements** sont écartés autant que le mail le permet, même une fois prêts. Les colis de ces mêmes enseignes restent suivis. Si l'un d'eux apparaît quand même, il peut être retiré à la main.

Les mails déjà lus avant l'arrivée de ce réglage ne sont pas relus tout seuls : utiliser **Relire les anciens mails** sur la boîte.

### Langues et pays

Les mails sont lus dans les langues citées en haut de cette page. Les mots d'une autre langue ne sont pas reconnus : seuls les mails d'un transporteur, ou avec un mot de l'une de ces langues, sont alors lus.

Le pays réglé dans Home Assistant (Paramètres, Système, Général) aide quand un mail peut se lire de deux façons :

- **DPD, GLS, Hermes, GOFO, Correos** et d'autres sont une société différente dans chaque pays. Le pays de la boutique et celui de Home Assistant disent laquelle, s'ils concordent. Sinon, seul le numéro le dit, et la carte peut demander de choisir.
- **01/02** est un jour de janvier aux États-Unis, et de février presque partout ailleurs. Si ni la boutique ni le pays réglé ne permettent de trancher, aucun jour prévu ne s'affiche.

## Ce qui a été essayé

Parcel Butler est récent, et n'a tourné que sur quelques installations. Le reste a été essayé en simulation, avec des mails et des réponses inventés. Les retours sont utiles, que cela marche ou non : [ouvrir un ticket](https://github.com/vifhlab/parcel-butler/issues), sans aucune donnée personnelle.

| Partie | Essayé en vrai | Pas encore |
| --- | --- | --- |
| Installation | Home Assistant OS | Les autres types d'installation, avec un moteur [sans applications](#sans-applications) |
| Boîtes mail | Gmail et Outlook, une boîte chacun | Les autres messageries |
| Mails | De vrais mails publiés par d'autres projets, surtout allemands | Les autres langues, surtout essayées sur des exemples écrits à la main |
| [Liens dans les mails des boutiques](#liens-dans-les-mails-des-boutiques) | Une boîte mail, où aucun mail sans numéro n'avait de lien vers une page lisible : les boutiques demandent de se connecter ou de saisir le numéro de commande | Un lien d'un vrai mail qui donne le numéro |
| [Photo de la livraison](#photo-de-la-livraison) | Mails de Colissimo | Les autres expéditeurs, qui suivent des exemples d'autres projets, et la photo d'un compte Amazon |
| Transporteurs | La Poste (Colissimo), Chronopost et Yanwen | Les autres, que le moteur prend en charge |
| [Transporteurs qui exigent un navigateur](#les-transporteurs-qui-exigent-un-navigateur) | Mondial Relay et DHL, un colis chacun | Les autres |
| [Comptes marchands](#comptes-marchands) | Un compte chacun, sur Amazon.fr et Vinted Go en France | Les autres pays, et le nombre d'arrêts restants chez Amazon |
| [Comptes de transporteurs](#comptes-de-transporteurs), expérimentaux | | Les six : DHL (Allemagne), InPost, PostNL, La Poste suisse, Airmee et Instabox |
| Reconnexion demandée par Home Assistant | | Essayée seulement en simulation |
| **Ouvrir le mail** | Ordinateurs et téléphones | Tablettes, où le bouton n'apparaît pas |
| Traductions | | L'allemand, l'espagnol et l'italien n'ont pas été relus par des natifs |

## Quand une source ne marche plus

Les marchands et les transporteurs changent leur site sans prévenir, et Parcel Butler peut alors ne plus rien y trouver. Quand une boîte mail, un compte ou un transporteur qui fonctionnait ne peut plus être lu, Home Assistant affiche une réparation.

- Elle s'affiche après 24 heures et au moins 4 échecs de suite, pour éviter une alerte lors d'une courte panne. Elle disparaît toute seule quand la source répond de nouveau ou, pour un transporteur, quand plus aucun colis ne l'attend.
- Compte comme un échec un site qui ne répond pas, qui donne une réponse illisible, ou qui ne connaît soudain plus un colis en route. Quand aucune autre source ne répond non plus, la connexion est sans doute en cause, et rien ne s'affiche.
- Elle mène à un signalement sur GitHub déjà rempli, avec le nom du site, les versions et la dernière réponse, mais ni adresse mail ni numéro de suivi. Rien n'est envoyé sans validation.

Un changement reste difficile à remarquer : quand une boutique écrit ses mails autrement, ses colis peuvent être manqués sans aucun échec. Si un colis ne s'affiche pas, [le signaler](https://github.com/vifhlab/parcel-butler/issues).

## Diagnostics

Pour signaler un problème, joindre les diagnostics : **Paramètres**, **Appareils et services**, **Parcel Butler**, puis **Télécharger les diagnostics** dans le menu de l'intégration. Le fichier se télécharge même quand l'intégration est désactivée ou n'a pas démarré, avec seulement la version et les réglages.

- **Contenu** : les versions de l'intégration et des Apps, les réglages, l'état du moteur et sa dernière erreur, l'état de chaque boîte mail, compte et notification, et pour chaque colis son transporteur, son étape, ce qui en est connu et s'il est affiché.
- **Ce qui n'y figure pas** : les numéros de suivi et de commande, les adresses, le code postal (seulement s'il est renseigné ou non), les noms des dossiers et des téléphones, le contenu des colis et l'objet des mails. Seules les boutiques connues sont nommées, même avec le [mode cadeau](#mode-cadeau).
- **Ajouts de Home Assistant** : le fuseau horaire, la version et le type d'installation, la liste des intégrations personnalisées et les réparations en cours de Parcel Butler.

## Mails ignorés

Pour comprendre pourquoi un colis a été manqué, Parcel Butler peut garder une liste des mails qui n'en ont donné aucun, avec le réglage **Garder une liste des mails ignorés**. Elle contient ceux qui semblent parler d'un colis, ou qui viennent d'une boutique ou d'un transporteur connu. Les autres mails n'y laissent aucune trace : une boutique inconnue, avec un objet qui ne parle pas d'expédition, n'y apparaît donc pas.

- **Pour chaque mail** : sa date, la messagerie, l'expéditeur, l'objet et la raison, jamais son texte. Les chiffres des longs numéros sont remplacés par des zéros, les codes reconnus et les adresses par « … ». Un expéditeur qui n'est ni une boutique ni un transporteur connu est réduit à son domaine. Les 500 derniers mails sont gardés.
- **Téléchargement** : ouvrir les réglages de l'intégration, le lien est en haut. Il est réservé aux administrateurs et valable dix minutes.
- **Mails déjà reçus** : une fois le réglage activé, **Relire les anciens mails** sur la boîte ajoute ceux des derniers jours. Un mail compris lors d'une relecture quitte la liste.
- **Effacement** : avec l'action `parcel_butler.ignored_mails` et son option `clear`, réservée elle aussi aux administrateurs. Désactiver le réglage garde les mails déjà notés.

Ce fichier est séparé des diagnostics exprès, car l'objet d'un mail est personnel, et il ne tient pas compte du [mode cadeau](#mode-cadeau). Le relire avant de le partager, et ne pas le joindre tel quel à un ticket GitHub, qui est public : copier seulement les lignes utiles.

| Raison | Signification |
| --- | --- |
| `subject_unknown` | Boutique ou transporteur connu, mais rien dans l'objet ne parle d'une commande ou d'un colis. Le mail n'a pas été ouvert |
| `subject_excluded` | L'objet parle d'autre chose : facture, avis, retour, promotion. Le mail n'a pas été ouvert |
| `no_shipment` | Le mail a été lu, mais rien n'y dit qu'un colis est en route |
| `unreadable` | Le mail n'a pas pu être lu : son contenu est mal formé, ou le serveur a refusé plusieurs fois de le donner |
| `groceries_or_meal` | Repas livré, ou courses à retirer |
| `no_parcel_for_it` | Nouvelles d'une commande ou d'un colis absent de la liste |
| `already_delivered` | Livraison d'un colis qui n'était pas dans la liste |
| `removed_or_finished` | Colis enlevé de la liste, ou livré auparavant |
| `several_parcels` | La commande a plusieurs colis, et rien ne dit duquel parle le mail |
| `cancelled` | Annulation d'une commande qui n'attend pas dans la liste |
| `too_old` | Le jour de livraison est passé depuis trop longtemps |

## Notifications

![La fenêtre d'ajout d'une notification : qui prévenir, les étapes à signaler, et le rappel avant le dernier jour pour retirer un colis.](docs/notifications.fr.png)

Sur la page de l'intégration, utiliser **Ajouter une notification**. Aucune automatisation à écrire : il suffit de choisir qui est prévenu, et de quoi. En ajouter une par personne si les besoins diffèrent.

- **Envoyer à** : les téléphones avec l'application Home Assistant, les autres services de notification, ou la cloche de la barre latérale de Home Assistant.
- **Étapes à signaler** : en livraison, à retirer, action demandée, problème, livré et numéro de suivi manquant sont cochés. Commande confirmée, nouveau colis et toutes les autres étapes ne le sont pas, car elles sont fréquentes. Toutes les autres étapes comprennent chaque nouveau passage donné par le transporteur, comme l'arrivée dans un autre pays ou dans un centre de tri, même quand le colis reste « en transit ».
- **Le rappel avant le dernier jour pour retirer un colis**, activé par défaut : la veille, à partir de 9 h, ou le dernier jour s'il n'est connu qu'à ce moment-là. Il faut que le transporteur donne ce jour, et plusieurs ne le font pas.

À savoir :

- **Une notification arrive un peu après l'étape**, 2 à 3 minutes environ. Un colis tout juste trouvé dans les mails peut se révéler terminé, parce que son transporteur ou un compte le dit. Parcel Butler attend la fin de la lecture et la réponse des transporteurs sur les colis tout juste trouvés, puis ne signale que ce qui est encore vrai. S'ils ne répondent pas, il signale ce qu'il sait au bout de 30 minutes. Quand « Relire les anciens mails » ou la première lecture est interrompue, rien n'est signalé avant qu'une lecture suivante aille au bout.
- Une livraison découverte avec plus de 2 jours de retard, et les actions faites à la main dans Home Assistant, comme « Marquer livré », ne sont pas signalés.
- Sur un téléphone, chaque colis a une seule notification, que la suivante remplace, et appuyer dessus ouvre la page des colis. Celle d'une livraison montre sa [photo](#photo-de-la-livraison) quand il y en a une : hors du domicile, le téléphone doit pouvoir joindre Home Assistant. Sur Android, leur son se règle dans le canal « Parcel Butler » de l'application. C'est pareil pour un groupe qui ne contient que des téléphones. Pour un groupe du fichier de configuration (YAML), l'indiquer avec **Les services choisis sont des groupes de téléphones**, car Home Assistant ne dit pas qui en fait partie. Les autres services, et un groupe qui les mélange avec des téléphones, ne reçoivent qu'un titre et un message : appuyer dessus ouvre alors la page d'accueil. C'est aussi le cas de deux téléphones qui ont le même nom : donner un nom différent à chacun dans l'application.
- Le [mode cadeau](#mode-cadeau) s'applique.
- **Envoyer un essai**, sur l'appareil de la notification, vérifie qu'elle arrive. Si un téléphone est supprimé de Home Assistant, un message le signale dans les Corrections de Home Assistant.

Pour tout le reste, comme un autre texte ou une lampe qui s'allume, écrire une [automatisation](#automatisations).

## Automatisations

Tout peut se faire depuis les menus de Home Assistant, sans modèle à écrire, sauf pour nommer un colis dans un message.

### Ce qui déclenche

| Pour agir quand | Utiliser |
|---|---|
| Il arrive quelque chose à un colis : chacun compte, même si un autre est déjà dans ce cas | L'événement **Colis**, avec le déclencheur « Événement reçu » (`event.received`) et les types voulus (Home Assistant 2026.7 ou plus récent) |
| Il y a, ou il n'y a plus, un colis dans ce cas | Les capteurs binaires **Colis en livraison**, **Colis à retirer**, **Action demandée** et **Problème de colis**, de Non à Oui, ou comme condition |
| Le livreur passe bientôt | **Début du prochain créneau de livraison**, avec le déclencheur « Heure » et un décalage, par exemple 30 minutes avant. Seulement si le transporteur ou la boutique donne des heures |
| Le livreur est tout près | **Arrêts avant la livraison**, par exemple en dessous de 3. Avec un [compte Amazon](#amazon) seulement |
| Un colis va être renvoyé | **Jours restants pour retirer**, par exemple en dessous de 2 : 0 veut dire que c'est le dernier jour. Seulement si le dernier jour est connu |
| Il y a beaucoup de colis | Les compteurs : **En cours**, **Attendus aujourd'hui**, **À retirer**, **À compléter**, **Problèmes**, **Livrés récemment** |

- Pour un capteur binaire, choisir de « Non » à « Oui » dans le déclencheur « État », soit `off` et `on` en YAML. Avec « à Oui » seul, l'automatisation se lance aussi quand Home Assistant redémarre alors qu'un colis est dans ce cas.
- Mettre l'automatisation en mode « File d'attente » : plusieurs colis peuvent être annoncés d'un coup.
- « Colis en livraison » s'éteint à la fin de la journée, même si le transporteur ne dit plus rien.

Les types de l'événement sont `ordered`, `added`, `number_missing`, `status_changed`, `out_for_delivery`, `ready_for_pickup`, `action_needed`, `delivered` et `problem` :

- `problem` couvre un passage manqué, un incident, un renvoi, et un transporteur qui demande quelque chose, comme un code postal. Le capteur binaire et le compteur ne comptent pas ce dernier cas : il est dans **À compléter**.
- `action_needed` signale que quelque chose est demandé pour recevoir le colis, comme des taxes à payer : `action`, dans les données, dit quoi.
- `delivered` couvre aussi un colis retiré en point relais ou en consigne : la carte dit alors « Retiré », et les données contiennent `collected: true`.
- `number_missing` demande le réglage « Afficher les colis sans numéro de suivi ».
- À la lecture d'une boîte mail, chaque colis est annoncé là où il en est, et non à chaque étape déjà passée, et ceux livrés depuis longtemps ne sont pas annoncés.

### Ce qu'il y a à dire

L'événement porte les détails de son colis en attributs. Les plus utiles :

| Attribut | Contenu |
|---|---|
| `display_name` | Un seul nom pour le colis : celui donné à la main, ou ce qui a été acheté, ou sinon la boutique |
| `carrier_name`, `shop` | Le transporteur et la boutique |
| `status`, `place` | La dernière étape, avec les mots du transporteur, et le lieu |
| `expected_day` | Le jour prévu, toujours sous forme de date. `expected_from` et `expected_until` donnent les heures, si elles sont connues |
| `pickup_point`, `pickup_until` | Où le retirer, et jusqu'à quand |
| `collected` | Il a été retiré, et non livré à domicile |
| `number`, `url` | Le numéro de suivi, et la page du transporteur |
| `mailbox` | La boîte mail qui l'a annoncé, par le nom de sa messagerie : `Gmail`, puis `Gmail 2` pour une deuxième |

L'objet du mail, les liens vers le mail et vers la commande, et la page de la boutique ne sont plus dans les attributs ni dans les événements depuis la version 0.5.0-beta.4 : un tel lien peut ouvrir une commande sans se connecter, et tout utilisateur ou App qui lit les entités l'aurait. L'action `parcel_butler.get_parcels` les donne sur demande, sous les noms `subject`, `mail_url`, `order_url` et `url`, aux automatisations et aux administrateurs. Pour un autre utilisateur, ils sont vides et `url` est la page du transporteur, sauf si **Montrer les mails et les commandes à tous les utilisateurs** est activé.

Tous les capteurs, sauf ceux des boîtes mail et des comptes, ont `names`, la liste des colis dont ils parlent. Le [mode cadeau](#mode-cadeau) s'applique partout.

Deux exemples. Les identifiants des entités dépendent de la langue de Home Assistant : les vérifier dans la page de l'intégration.

```yaml
# Chaque colis livré
mode: queued
triggers:
  - trigger: event.received
    target:
      entity_id: event.parcel_butler_colis
    options:
      event_type:
        - delivered
actions:
  - action: notify.notify
    data:
      message: "{{ state_attr('event.parcel_butler_colis', 'display_name') }} est arrivé"
```

```yaml
# Chaque soir, ce qui reste à retirer
triggers:
  - trigger: time
    at: "18:00:00"
conditions:
  - condition: state
    entity_id: binary_sensor.parcel_butler_colis_a_retirer
    state: "on"
actions:
  - action: notify.notify
    data:
      message: "À retirer : {{ state_attr('binary_sensor.parcel_butler_colis_a_retirer', 'names') | join(', ') }}"
```

Les mêmes données sont aussi envoyées dans un événement `parcel_butler_event`, avec son type dans `type`, pour toute version de Home Assistant :

```yaml
triggers:
  - trigger: event
    event_type: parcel_butler_event
    event_data:
      type: number_missing
actions:
  - action: notify.notify
    data:
      title: "{{ trigger.event.data.display_name }}"
      message: Expédié, mais il manque le numéro de suivi
```

Actions : `parcel_butler.add_parcel`, `update_parcel`, `remove_parcel`, `mark_delivered`, `refresh`, `get_parcels`, `ignored_mails`. La dernière, et le champ `tracking_url` de `update_parcel`, sont réservés aux administrateurs.

## Données personnelles

Quand un [compte marchand](#comptes-marchands) est ajouté, Home Assistant garde son adresse et un jeton d'accès, et pour chaque colis son numéro, son contenu, son numéro de commande et ses étapes. Ils ne sont échangés qu'avec ce marchand. Il en va de même pour un [compte de transporteur](#comptes-de-transporteurs), listé sous l'adresse mail ou le numéro de téléphone du titulaire sur la page de l'intégration.

Les [photos des livraisons](#photo-de-la-livraison), venues d'un compte Amazon ou des mails, sont gardées tant que leur colis est dans la liste. Aucune autre image d'un mail n'est ouverte.

Home Assistant garde les mots de passe et les jetons dans sa configuration, comme pour toute intégration : les sauvegardes sont donc à protéger. Pour les mails qui annoncent un colis, seuls l'objet, la date, l'identifiant du mail, la boutique, le numéro de commande, le point de retrait et les informations de suivi sont gardés, avec des empreintes des références citées dans les mails des transporteurs, pour reconnaître plus tard un numéro de commande. Le numéro de suivi, et le code postal s'il est renseigné, ne sont envoyés qu'aux sites de suivi que le moteur interroge. Quand un transporteur n'a pas de réponse, le numéro seul est aussi envoyé à l'Union postale universelle, l'organisme des services postaux du monde, sauf si ce réglage est désactivé. Aucun service de suivi commercial n'est utilisé, sauf pour ouvrir la [page de suivi d'une boutique](#liens-dans-les-mails-des-boutiques) hébergée par l'un d'eux. À son démarrage, le navigateur facultatif demande l'adresse IP publique à un service public, comme ipify.org, pour régler son fuseau horaire.

Tous les utilisateurs de Home Assistant peuvent voir les colis sur la page et la carte. Seuls les administrateurs voient l'objet de leurs mails et les liens vers le mail, la commande et la boutique, sauf si **Montrer les mails et les commandes à tous les utilisateurs** est activé dans les [réglages](#réglages) : un tel lien peut ouvrir une commande sans se connecter. Dans un objet, « … » remplace le code pour retirer un colis quand il est reconnu, ce qui n'est pas toujours le cas. Il en va de même pour les textes des transporteurs. Le journal, les appareils, les attributs et les événements nomment la messagerie, le marchand ou le transporteur, et non l'adresse ni le numéro de téléphone. Les appareils peuvent être renommés.

La [liste des mails ignorés](#mails-ignorés), quand elle est activée, reste dans le dossier `.storage` de Home Assistant, et fait donc partie de ses sauvegardes. Elle n'est jamais envoyée, et est effacée avec l'intégration.

L'intégration elle-même est téléchargée depuis GitHub, qui montre publiquement combien de fois chaque version a été téléchargée, sans dire par qui.

## Participer

Pour proposer un changement ou signaler un problème, voir [CONTRIBUTING.md](CONTRIBUTING.md), en anglais. Les tickets en français sont acceptés. Les changements de chaque version sont dans [CHANGELOG.md](CHANGELOG.md), et la façon de signaler une faille dans [SECURITY.md](SECURITY.md).

## Licence et sources

Code sous [licence MIT](LICENSE), © 2026 vifhlab.

Le moteur, [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), est un projet séparé sous PolyForm Noncommercial 1.0.0 : usage personnel autorisé, usage commercial interdit. Le navigateur facultatif, [TRAWL](https://github.com/germondai/trawl), en est un autre, sous AGPL-3.0.

Les comptes marchands et de transporteurs reprennent du code de [ha-amazon-orders](https://github.com/LordHenry76/ha-amazon-orders) (MIT), [aioamazondevices](https://github.com/chemelli74/aioamazondevices) (Apache-2.0), [ha-amazon](https://github.com/ha-parcel-integrations/ha-amazon), [ha-vinted-go](https://github.com/ha-parcel-integrations/ha-vinted-go), [ha-swiss-post](https://github.com/ha-parcel-integrations/ha-swiss-post), [ha-airmee](https://github.com/ha-parcel-integrations/ha-airmee), [ha-instabox](https://github.com/ha-parcel-integrations/ha-instabox), [ha-dhl](https://github.com/ha-parcel-integrations/ha-dhl), [ha-inpost](https://github.com/ha-parcel-integrations/ha-inpost) (MIT) et [ha-postnl](https://github.com/ha-parcel-integrations/ha-postnl) (MIT et Apache-2.0). Leurs mentions sont dans [NOTICE.md](custom_components/parcel_butler/shops/NOTICE.md).

Ce projet n'est affilié ni à Home Assistant, ni à Nabu Casa, ni à Peek, ni à aucune boutique ou transporteur.

## Soutenir le projet

Ce projet est fait sur le temps libre. Pour encourager la suite : [Ko-fi](https://ko-fi.com/vifhlab).

Une étoile sur [le dépôt GitHub](https://github.com/vifhlab/parcel-butler) aide aussi les autres à trouver l'intégration : le Marketplace et HACS classent leurs résultats par nombre d'étoiles.

Une autre façon d'aider, gratuite, est de laisser Home Assistant compter les installations : Paramètres, Système, Analyses, activer « Analyses de base » puis « Utilisation ». Home Assistant envoie alors, de façon anonyme, la liste des intégrations utilisées, et le total est [public](https://analytics.home-assistant.io/custom_integrations.json). L'intégration elle-même n'envoie rien.
