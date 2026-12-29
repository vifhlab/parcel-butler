# Parcel Butler

[![Tests](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/tests.yml)
[![Validation](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml/badge.svg)](https://github.com/vifhlab/parcel-butler/actions/workflows/validate.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![Soutenir sur Ko-fi](https://img.shields.io/badge/Ko--fi-soutenir-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/vifhlab)

[English](README.md) | **Français**

Tous tes colis dans Home Assistant, suivis depuis chez toi, sans compte ni serveur intermédiaire.

- **Tes boîtes mail** sont lues par ton Home Assistant, en lecture seule. Les numéros de suivi sont trouvés et ajoutés pour toi.
- **Un colis expédié sans numéro dans le mail** est gardé de côté jusqu'à ce qu'un autre mail le donne. Si tu préfères le voir, active « Afficher les colis sans numéro de suivi » dans les réglages : il apparaît dans « À compléter », où tu colles le numéro ou le lien.
- **Les transporteurs** sont interrogés directement depuis chez toi, par un moteur que l'intégration installe pour toi.

> Version de test. La reconnaissance des mails a été construite sur des exemples écrits à la main en français, anglais, allemand, espagnol et italien. Si un mail est ignoré ou mal lu, ouvre un ticket, sans aucune donnée personnelle.

## Installer

Il faut Home Assistant 2025.12 ou plus récent. Avec Home Assistant OS, sur amd64 ou aarch64, le moteur de suivi est installé pour toi et prend environ 2 Go. Sinon, voir [Sans applications](#sans-applications).

### Depuis le Marketplace (Home Assistant 2026.11 ou plus récent)

[![Ouvrir ce dépôt dans le Marketplace de ton Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

Ce bouton ouvre le dépôt dans le Marketplace de ton Home Assistant. Installe **Parcel Butler**, puis redémarre Home Assistant. Jusqu'à la première version stable, autorise les préversions pour ce dépôt. Sans le bouton :

1. Paramètres, Marketplace, menu ⋮, Dépôts personnalisés.
2. Ajoute `https://github.com/vifhlab/parcel-butler`, type « Intégration ».
3. Installe « Parcel Butler » et redémarre Home Assistant.

### Depuis HACS (Home Assistant 2025.12 à 2026.10)

[![Ouvrir ce dépôt dans HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=vifhlab&repository=parcel-butler&category=integration)

Avant 2026.11, le Marketplace ne fait pas partie de Home Assistant : il te faut [HACS](https://www.hacs.xyz/). Ce bouton y ouvre le dépôt. Sinon : HACS, menu ⋮, Dépôts personnalisés, ajoute la même adresse, type « Intégration », puis installe « Parcel Butler » et redémarre Home Assistant.

Jusqu'à 2026.2, l'intégration n'a pas d'icône.

### À la main

1. Télécharge `parcel_butler.zip` depuis les [versions publiées](https://github.com/vifhlab/parcel-butler/releases).
2. Dans la configuration de Home Assistant, vide ou crée le dossier `custom_components/parcel_butler` et extrais-y le zip : `manifest.json` doit se trouver directement dedans.
3. Redémarre Home Assistant.

## Configurer

[![Ouvrir ton Home Assistant et commencer à configurer l'intégration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=parcel_butler)

1. Paramètres, Appareils et services, Ajouter une intégration : **Parcel Butler**. Elle installe et démarre son moteur, ce qui peut prendre plusieurs minutes la première fois.
2. Sur la page de l'intégration, utilise **Ajouter une boîte mail**, une fois par boîte.
3. Ouvre **Mes colis** dans la barre latérale. La page est là dès que l'intégration est ajoutée : tes colis s'y affichent, et c'est là que tu les ajoutes, les complètes et les actualises. Si elle manque, recharge la page.

Home Assistant ne permet pas à une intégration d'afficher une carte sur sa propre page dans les paramètres, d'où cette page dans la barre latérale. Pour l'enlever, ouvre ton profil et modifie la barre latérale.

**Pour voir aussi tes colis sur un tableau de bord** (facultatif), ajoutes-y la carte : ouvre le tableau de bord, clique sur le crayon, puis sur **Ajouter une carte**, et cherche **Parcel Butler**.

Ces réglages se changent ensuite sur la page de l'intégration :

| Réglage | Par défaut | Effet |
| --- | --- | --- |
| Ton code postal | vide | Certains transporteurs le demandent pour montrer un colis |
| Utiliser un navigateur pour les transporteurs qui l'exigent | désactivé | Installe l'application Parcel Browser, pour [ces transporteurs](#les-transporteurs-qui-exigent-un-navigateur) |
| Interroger l'Union postale universelle en dernier recours | activé | Lui envoie aussi le numéro d'un colis pour lequel un transporteur n'a pas de réponse. Utile pour le courrier international |
| Afficher les colis sans numéro de suivi | désactivé | Désactivé, ceux connus par un mail qui ne donne pas leur numéro sont gardés de côté : ils n'apparaissent ni sur la page, ni dans la carte, les capteurs, le calendrier et les événements. Ils s'affichent quand un mail avec le même numéro de commande le donne. Certaines boutiques, comme Amazon, le donnent rarement |
| Garder les colis dont la livraison n'est pas confirmée | désactivé | Seulement pour les colis sans numéro de suivi, quand ils sont affichés. Activé, ils restent jusqu'à ce qu'un mail confirme la livraison ou que tu les retires, au lieu de quitter la liste tout seuls |
| Relever les boîtes mail toutes les | 10 min | |
| Garder les colis livrés pendant | 3 jours | À partir du jour où Parcel Butler l'apprend, si le transporteur ne répond que plus tard. Aussi la durée pendant laquelle un colis sans numéro reste après son jour de livraison, car certaines boutiques ne disent jamais qu'il est livré |
| À l'ajout ou à la relecture d'une boîte, remonter sur | 14 jours | |

Les transporteurs sont interrogés plus ou moins souvent selon le colis, pour éviter d'être bloqué : toutes les 15 minutes quand il est en cours de livraison, 30 minutes le jour prévu, une heure en transit, 2 heures quand il est prêt à retirer ou juste annoncé, et 6 heures s'il est encore seulement annoncé après 3 jours. Le bouton **Actualiser** les interroge tout de suite.

Chaque boîte mail a un bouton **Relire les mails**. Il remonte sur la durée du dernier réglage, complète ou corrige les colis déjà listés et ajoute ceux qui ont été manqués. Les colis que tu as retirés ne reviennent pas.

Ce que plusieurs mails disent du même colis est combiné, quel que soit leur ordre d'arrivée et la boîte où ils se trouvent : la boutique, la commande, le numéro, le jour de livraison. Cela n'est fait que s'ils donnent le même numéro de suivi ou le même numéro de commande, pour toutes les boutiques et tous les transporteurs. Dans le doute, par exemple quand une commande arrive en plusieurs colis, rien n'est modifié : une boutique qui ne donne jamais de numéro de commande peut alors avoir plusieurs lignes pour le même colis.

Dans la carte, ouvre un colis pour voir son historique. **Ouvrir le mail** mène au dernier mail qui dit où il en est, avec Gmail, Outlook, Fastmail et iCloud. Pour Gmail, il s'ouvre dans le navigateur, sur un ordinateur ou un téléphone. Sur un téléphone, un mail que tu viens de mettre à la corbeille, ou d'en sortir, mène à la boîte de réception jusqu'à la relève suivante. Le bouton n'apparaît pas sur les tablettes, où il n'a pas été essayé. Pour Outlook, il s'ouvre aussi dans le navigateur. Si la boîte a été ajoutée avant la version 0.1.0-beta.9, reconfigure-la pour te reconnecter et autoriser les liens. Pour iCloud, il n'apparaît que sur iPhone, iPad ou Mac, et ouvre l'app Mail, où le compte doit être configuré. Pour les autres messageries, aucun lien vers un mail précis n'est connu. **Voir la commande** mène à la commande sur le site de la boutique, quand son mail en donne le lien. Pour Amazon, dont les mails ne le donnent pas, l'adresse est composée à partir du numéro de commande. La boutique peut te demander de te connecter.

L'interface et la carte suivent la langue de ton Home Assistant : anglais, français, allemand, espagnol ou italien, et anglais pour toute autre langue. Les trois dernières n'ont pas encore été relues par des natifs : les corrections sont bienvenues.

## Le moteur

Parcel Butler a besoin de l'application **Parcel Engine**, qui interroge les transporteurs. Tu n'as pas à t'en occuper : l'intégration ajoute ce dépôt à ta boutique d'applications, installe l'application, la relance si elle était arrêtée au démarrage de Home Assistant, et la met à jour quand une nouvelle version de Parcel Butler en a besoin. Quand Home Assistant propose une mise à jour des deux, commence par l'intégration : une fois redémarrée, elle met l'application à jour elle-même. Elle active aussi son chien de garde, pour que Home Assistant relance le moteur s'il plante : tu peux le désactiver sur la page de l'application. L'application reste visible dans ta liste. Supprimer l'intégration retire l'application et le dépôt.

### Les transporteurs qui exigent un navigateur

Certains sites refusent tout ce qui n'est pas un vrai navigateur. Pour eux, active « Utiliser un navigateur pour les transporteurs qui l'exigent » dans les réglages. L'intégration installe alors une seconde application, **Parcel Browser**, et la retire si tu désactives le réglage. Compte environ 3,5 Go de disque, 200 à 400 Mo de mémoire au repos et jusqu'à 1 Go pendant la lecture d'une page. Son chien de garde est activé aussi.

| | Transporteurs |
| --- | --- |
| L'exigent | Mondial Relay, DPD France, et à l'étranger Azul Cargo, Costco Logistics, FM Transportes, GlobalPost, Kolay Gelsin, Loggi, Mandaê, OCASA, Poșta Moldovei, Stallion Express, toyou, Trendyol Express, Western Bid, Zoom |
| S'en servent quand leur site refuse une demande | DHL (Allemagne), UPS, Chronopost, DPD Portugal, et d'autres |
| Demandent un navigateur adapté à eux, ce que cette application n'est pas | FedEx, USPS, SF Express, DPD Grèce, J&T Express au Brésil et en Malaisie, et d'autres |

Cette liste vient de la documentation du moteur. Avec l'application, seul Mondial Relay a répondu pour l'instant, pour un colis. DHL a refusé, même avec le navigateur. Depuis la bêta 11, le navigateur ouvre lui-même la page de suivi de DHL, qui a affiché l'historique d'un colis. Sa lecture est nouvelle, et pas encore confirmée. Les autres n'ont pas été essayés : un site peut quand même la refuser, ou changer. Passer un tel contrôle peut aussi être contraire aux conditions d'utilisation d'un site : activer le navigateur est ton choix.

### Sans applications

Avec Home Assistant Container, lance `ghcr.io/plhery/universal-parcel-scraper:0.1941.0` avec Docker sur ton réseau local, et saisis son adresse à l'ajout de l'intégration. Les mises à jour sont alors à ta charge. Pour les transporteurs qui exigent un navigateur, lance aussi `ghcr.io/germondai/trawl:2.0.1` et donne son adresse au moteur, dans `FLARESOLVERR_URL`. Mets `SCRAPER_PROVIDERS` à une valeur vide si tu ne veux pas que l'Union postale universelle soit interrogée. N'expose pas le moteur sur Internet.

## Messageries

| Messagerie | Connexion |
| --- | --- |
| Gmail | mot de passe d'application, ou [connexion avec Google](#gmail--se-connecter-avec-google) |
| iCloud, Yahoo, AOL, Fastmail | mot de passe d'application |
| Orange, Free, SFR, Bouygues, La Poste, OVHcloud, Infomaniak | mot de passe ; certaines demandent d'activer l'IMAP |
| GMX, mail.com, WEB.DE, T-Online, Libero, Zoho, Yandex, Mail.ru, QQ | mot de passe ou mot de passe d'application, selon la messagerie |
| Outlook, Hotmail, Live, Microsoft 365 | connexion Microsoft, voir plus bas |
| Toute autre messagerie IMAP | « Autre » |

Proton Mail et Tuta n'ont pas d'accès IMAP direct : redirige tes mails de livraison vers une autre boîte.

### Gmail : se connecter avec Google

Un [mot de passe d'application](https://myaccount.google.com/apppasswords) est le plus rapide. Se connecter avec Google donne le même résultat sans mot de passe, mais Google ne le permet à une application libre que si chacun crée sa propre clé. C'est gratuit, et à faire une seule fois :

1. [Crée un projet](https://console.cloud.google.com/projectcreate) avec un nom quelconque, puis vérifie que c'est bien lui qui est sélectionné en haut de la page.
2. Ouvre la [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) et clique sur **Activer**.
3. Ouvre [Google Auth Platform](https://console.cloud.google.com/auth/overview) et clique sur **Premiers pas**. Donne un nom d'application quelconque et ton adresse, choisis **Externe** dans **Cible**, redonne ton adresse dans **Coordonnées**, accepte le règlement de Google, puis clique sur **Créer**.
4. Ouvre [Branding](https://console.cloud.google.com/auth/branding) et remplis ces champs, sans lesquels Google ne laisse pas publier l'application. Laisse le logo vide, car il obligerait à une validation. Clique ensuite sur **Enregistrer**.
   - **Page d'accueil de l'application** : `https://github.com/vifhlab/parcel-butler`
   - **Lien vers les règles de confidentialité de l'application** : `https://github.com/vifhlab/parcel-butler#your-data`
   - **Domaines autorisés** : clique sur **Ajouter un domaine** et saisis `github.com`
5. Ouvre [Audience](https://console.cloud.google.com/auth/audience), clique sur **Publier l'application** et confirme. L'état devient **En production**. S'il reste sur **Test**, Google te déconnecte tous les 7 jours. Google parle d'une validation : tu n'en as pas besoin pour ton propre usage.
6. Ouvre [Clients](https://console.cloud.google.com/auth/clients), clique sur **Créer un client**, puis choisis le type **Application Web**. Dans **URI de redirection autorisés**, et non dans les origines JavaScript, clique sur **Ajouter un URI** et saisis l'adresse que Parcel Butler affiche, en général `https://my.home-assistant.io/redirect/oauth`. Clique sur **Créer**.
7. Copie l'ID client et le code secret dans Parcel Butler avant de fermer la fenêtre : Google ne remontre pas le code secret. Si tu le perds, ouvre le client dans **Clients**, puis son panneau d'informations (le **i** en haut à droite sur un petit écran), et clique sur **Add secret**, que Google n'a pas traduit.
8. La page de connexion de Google s'ouvre. Elle prévient que l'application n'est pas validée, puisque c'est la tienne : clique sur **Paramètres avancés**, puis continue.

Si Google refuse l'adresse de redirection (`redirect_uri_mismatch`), compare-la avec celle que Parcel Butler affiche. Une nouvelle clé peut aussi mettre de 5 minutes à quelques heures à fonctionner.

Si le navigateur revient sur le mauvais Home Assistant, corrige son adresse sur https://my.home-assistant.io. En IMAP, Google ne propose que l'accès à toute la boîte : Parcel Butler l'ouvre en lecture seule. La clé et l'accès restent dans ton Home Assistant, et tu peux retirer l'accès dans [ton compte Google](https://myaccount.google.com/connections). Changer ton mot de passe Google y met fin aussi : modifie alors la boîte mail pour te reconnecter.

### Outlook, Hotmail et Live

Microsoft n'accepte plus les mots de passe en IMAP : tu te connectes sur sa page, sans rien avoir à créer.

1. Dans Parcel Butler, choisis Outlook et saisis ton adresse.
2. Ouvre la page affichée, saisis le code et connecte-toi. Microsoft demande si Parcel Butler peut lire tes mails en IMAP, et peut dire que son éditeur n'est pas vérifié.
3. Pour le bouton « Ouvrir le mail », autorise les liens et saisis un deuxième code, avec le même compte. Microsoft laisse alors Parcel Butler voir la liste de tes mails, sans leur contenu. Tu peux aussi terminer sans les liens.
4. Si la boîte refuse l'accès, active l'IMAP dans les réglages d'Outlook.com, dans Courrier, Transfert et IMAP.

Ton Home Assistant parle directement à Microsoft, et l'accès reste chez toi. Tu peux le retirer dans [ton compte Microsoft](https://account.live.com/consent/Manage). Un compte professionnel ou scolaire peut demander l'accord de son administrateur. S'il est refusé, crée dans Outlook une règle qui **redirige** les mails de livraison vers une autre boîte lue ici. N'utilise pas « transférer », qui remplace l'expéditeur d'origine.

### Dossiers à lire

`INBOX` est la boîte de réception. C'est le seul dossier lu au départ, et il suffit, sauf si une règle ou un filtre range tes mails de livraison dans un autre dossier. Dans ce cas, ajoute ce dossier :

- un nom par ligne, sans guillemets ;
- avec les mêmes majuscules, espaces et accents que dans ta boîte ;
- pour un dossier rangé dans un autre, le chemin complet, par exemple `Achats/Colis`. Le signe entre les deux dépend de la messagerie ;
- les dossiers rangés dans `INBOX` ne sont pas lus avec lui : ajoute chacun d'eux.

**Tu ne connais pas le nom exact ?** Saisis un nom qui n'existe pas, par exemple `x`, et continue. Parcel Butler affiche alors la liste des vrais dossiers de la boîte, et tu choisis dedans. Avec une connexion Google ou Microsoft, la liste vient après la connexion.

#### Dossiers avec Gmail

Gmail a des libellés à la place des dossiers. Utilise le nom du libellé :

| Dans Gmail | À saisir |
| --- | --- |
| Boîte de réception, avec ses onglets Promotions, Réseaux sociaux et Notifications | `INBOX` |
| Libellé « Colis » | `Colis` |
| Libellé « Colis » dans « Achats » | `Achats/Colis` |
| Tous les messages, y compris archivés | `[Gmail]/Tous les messages` |

Les noms qui commencent par `[Gmail]/` suivent la langue de Gmail : `[Gmail]/All Mail` en anglais, par exemple. Si un libellé est introuvable, ouvre Gmail sur un ordinateur, puis les paramètres, **Voir tous les paramètres**, **Libellés**, et coche **Afficher dans IMAP** à côté de lui.

#### Dossiers avec Outlook

| Dans Outlook | À saisir |
| --- | --- |
| Boîte de réception, avec ses onglets Prioritaire et Autres | `INBOX` |
| Dossier « Colis », au même niveau que la boîte de réception | `Colis` |
| Dossier « Colis » dans la boîte de réception | `INBOX/Colis` |
| Dossier « Colis » dans « Achats » | `Achats/Colis` |

Les dossiers créés par Outlook suivent la langue de la boîte : `Archive`, `Courrier indésirable`. Les catégories ne sont pas des dossiers et ne peuvent pas être lues à part.

#### Dossiers avec iCloud

| Dans Mail | À saisir |
| --- | --- |
| Boîte de réception | `INBOX` |
| Boîte « Colis » | `Colis` |
| Boîte « Colis » dans « Achats » | `Achats/Colis` |
| Archive | `Archive` |

Certains noms diffèrent de ceux que Mail affiche, comme `Deleted Messages` pour la corbeille. Les boîtes « Sur mon Mac » ne sont pas chez iCloud et ne peuvent pas être lues.

#### Dossiers avec Yahoo et AOL

| Dans Yahoo ou AOL | À saisir |
| --- | --- |
| Boîte de réception | `INBOX` |
| Dossier « Colis » | `Colis` |
| Dossier « Colis » dans « Achats » | `Achats/Colis` |
| Archives | `Archive` |

#### Dossiers avec Fastmail

| Dans Fastmail | À saisir |
| --- | --- |
| Boîte de réception | `INBOX` |
| Dossier « Colis » | `Colis` |
| Dossier « Colis » dans la boîte de réception | `INBOX/Colis` |
| Archive | `Archive` |

#### Dossiers avec OVHcloud

Les dossiers sont le plus souvent rangés dans `INBOX`, avec un point entre les deux :

| Dans le webmail | À saisir |
| --- | --- |
| Boîte de réception | `INBOX` |
| Dossier « Colis » | `INBOX.Colis` |
| Dossier « Colis » dans « Achats » | `INBOX.Achats.Colis` |

Si le nom est refusé, choisis dans la liste que Parcel Butler affiche alors.

#### Dossiers avec une autre messagerie

Un dossier s'écrit en général de l'une de ces deux façons : `Achats/Colis`, ou `INBOX.Achats.Colis`. Cela dépend du serveur de mail, donc le plus sûr est la liste : saisis un nom qui n'existe pas, par exemple `x`, et choisis parmi les dossiers que Parcel Butler affiche alors.

Ces exemples viennent de la documentation des messageries et d'autres utilisateurs. Seule la liste montre ce que ta propre boîte utilise.

## Boutiques et transporteurs

Les mails de toute boutique sont lus quand ils annoncent une expédition. Environ 75 boutiques sont reconnues par leur nom, dont Amazon, Leboncoin, E.Leclerc, Vinted, Lidl, Carrefour, Cdiscount, Temu, Fnac, Darty, SHEIN, AliExpress et eBay. La liste complète est dans le [README en anglais](README.md#shops-and-carriers).

Le catalogue du moteur compte plus de 5 500 transporteurs, dont La Poste et Colissimo, Chronopost, Mondial Relay, Colis Privé, DPD, GLS, DHL, UPS, FedEx, USPS, Royal Mail, Evri, bpost, Correos, InPost, YunExpress, 4PX et SF Express. Y figurer ne veut pas dire que cela marche déjà : voir [les limites de cette bêta](CHANGELOG.md), en anglais. Certains, comme Mondial Relay et DPD France, [exigent un navigateur](#les-transporteurs-qui-exigent-un-navigateur). Un transporteur peut changer son site ou bloquer les demandes pendant un temps : la carte le dit et Parcel Butler réessaie.

**Les colis sans numéro**, fréquents avec Amazon, ne s'affichent que si tu actives ce réglage. Ils avancent quand même grâce aux mails : expédié, en livraison, livré.

## Automatisations

L'entité événement « Colis » change à chaque étape : `added`, `number_missing`, `status_changed`, `out_for_delivery`, `ready_for_pickup`, `delivered`, `problem`. Les mêmes données sont envoyées dans un événement `parcel_butler_event`. `number_missing`, comme dans cet exemple, demande le réglage « Afficher les colis sans numéro de suivi ».

```yaml
triggers:
  - trigger: event
    event_type: parcel_butler_event
    event_data:
      type: number_missing
actions:
  - action: notify.notify
    data:
      title: "{{ trigger.event.data.title }}"
      message: Expédié, mais il manque le numéro de suivi
```

Actions : `parcel_butler.add_parcel`, `update_parcel`, `remove_parcel`, `mark_delivered`, `refresh`, `get_parcels`.

## Tes données

Home Assistant garde les mots de passe et les jetons dans sa configuration, comme pour toute intégration : protège tes sauvegardes. Pour les mails qui annoncent un colis, seuls l'objet, la date, l'identifiant du mail, la boutique, le numéro de commande et les informations de suivi sont gardés, avec des empreintes des références citées dans les mails des transporteurs, pour reconnaître plus tard un numéro de commande. Le numéro de suivi, et le code postal si tu le donnes, ne sont envoyés qu'aux sites de suivi que le moteur interroge. Quand un transporteur n'a pas de réponse, le numéro seul est aussi envoyé à l'Union postale universelle, l'organisme des services postaux du monde, sauf si tu désactives ce réglage. Aucun service de suivi commercial n'est utilisé. À son démarrage, le navigateur facultatif demande ton adresse IP publique à un service public, comme ipify.org, pour régler son fuseau horaire.

L'intégration elle-même est téléchargée depuis GitHub, qui montre publiquement combien de fois chaque version a été téléchargée, sans dire par qui.

## Participer

Pour proposer un changement ou signaler un problème, voir [CONTRIBUTING.md](CONTRIBUTING.md), en anglais. Les tickets en français sont acceptés. Les changements de chaque version sont dans [CHANGELOG.md](CHANGELOG.md), et la façon de signaler une faille dans [SECURITY.md](SECURITY.md).

## Licence et sources

Code sous [licence MIT](LICENSE), © 2026 vifhlab.

Le moteur, [universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper), est un projet séparé sous PolyForm Noncommercial 1.0.0 : usage personnel autorisé, usage commercial interdit. Le navigateur facultatif, [TRAWL](https://github.com/germondai/trawl), en est un autre, sous AGPL-3.0.

Ce projet n'est affilié ni à Home Assistant, ni à Nabu Casa, ni à Peek, ni à aucune boutique ou transporteur.

## Soutenir le projet

Ce projet est fait sur le temps libre. Pour encourager la suite : [Ko-fi](https://ko-fi.com/vifhlab).

Tu peux aussi aider gratuitement, en laissant Home Assistant compter les installations : Paramètres, Système, Analyses, active « Analyses de base » puis « Utilisation ». Home Assistant envoie alors, de façon anonyme, la liste des intégrations utilisées, et le total est [public](https://analytics.home-assistant.io/custom_integrations.json). L'intégration elle-même n'envoie rien.
