<!-- 0.6.1-beta.1 -->
**En français** : [lire la documentation complète](https://github.com/vifhlab/parcel-butler/blob/main/README.fr.md).

**New in 0.6.1 beta 1**: mailboxes are simpler to set up.

- **Sign in first, choose the folders next.** Parcel Butler shows the list of the folders of the mailbox, and you pick the ones to read. No more names to type exactly as the mail server writes them.
- **Change the folders without the password.** Press the gear of the mailbox on the integration page, then "Choose the folders to read". With Outlook, there is no new code to enter either.
- **The password can still be changed**, from the same place, as well as the address. Left empty, the password stays as it is.

**Also fixed**: a notification with "Every other step" now tells each new passage that the carrier gives, such as an arrival in the country, even when the parcel was already "in transit".

There is nothing to do for the mailboxes already added: they keep their folders and their sign-in.

**Two clear buttons on each mailbox.** "Check for new mails" is a quick refresh. "Read old mails again", until now "Read mails again", goes through the mails of the last days once more, which can take a few minutes. Automations that use the former button keep working.

**Reading mails again no longer disturbs the sensors.** "To complete" and "In progress" used to rise, then fall back, while old mails were read. What the reading finds now shows at the end, without the parcels already over.

[Full changelog](https://github.com/vifhlab/parcel-butler/blob/dev/CHANGELOG.md)
