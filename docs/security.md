# Security

On a server hosted by Addax Data Science and Smart Parks? See [hosted service](hosted-service.md) for who runs the server.

## How do users log in?

With an email address and a password. Nobody can create an account without an invitation. A password needs at least 15 characters and is stored as a hash (Argon2), so nobody can read it. One address can try to log in at most 20 times in 5 minutes. After 10 wrong passwords in 15 minutes an account is blocked for the rest of those 15 minutes, from any address. An account gets at most three password reset emails per hour. A login lasts one hour and renews itself while you use the app, for at most 24 hours. After an hour without use, you log in again. Changing your password ends all other logins of your account. What each account may see is on the [privacy](privacy.md#who-can-see-the-photos) page.

Every user can add [two-factor login](two-factor.md): a code from an authenticator app after the password. A project admin can require it for everyone who can open the project. The secret of the app is stored encrypted, a code works once, and five wrong codes block the account for 15 minutes.

## How do cameras send their photos?

Over FTPS. A camera must log in over an encrypted connection, a login without encryption is refused. The certificate comes from Let's Encrypt and renews itself. Whether the photo itself is encrypted as well depends on the camera. A [SPARROW unit](cameras/sparrow.md) sends over HTTPS instead, with a key of its own.

## Can other systems read my data?

Only with an [API key](api.md) that an admin made in the app. A key reads camera details, and their locations only when the admin allows that. It can't read photos. It can add cameras when the admin allows that, and it can't change or remove anything. A key belongs to one project, or to the whole server when a server admin made it. The server stores only a hash of the key, so nobody can read it back. Every key can have an end date and can be revoked at any moment.

## Can I see who changed what?

Yes, in the activity log. It lists who verified, changed, added or deleted something, and when. A settings change shows the old and the new value. Passwords, tokens and keys are named as changed, never with their value. Project admins find the log of their project under Admin tools in the sidebar. Server admins find the log of the whole server, with every project, in the account menu. Logins, a user's own account settings and their personal alerts and reports are not in it. The log starts on the day the server got this version, and its lines can't be changed or deleted in the app. It shows who did what, but it is no tamper proof record: someone with access to the database can change it.

## What can be reached from the internet?

The website (ports 80 and 443, where 80 only redirects to the encrypted 443), the camera uploads (port 21 and the range 40000 to 50000), and server access over SSH (port 22). A firewall blocks everything else. The database, the message queue and the photo storage are not reachable from the internet. SSH only accepts keys, no passwords. After five failed SSH logins an address is blocked for an hour. The app pages only run the app's own scripts, so a script injected from somewhere else does not run.

## How is the server kept up to date?

The server installs operating system security updates every day, and restarts at night when an update needs it. A security check runs every night. It emails the server admins when something has changed, for example a port that opened. The server also warns them when the disk fills up, a backup fails or a service stops. There is no separate intrusion detection.

## Is the data encrypted?

The website uses HTTPS, and cameras log in over FTPS. Encryption of stored data is part of the hosting, so it depends on where the server and its storage run. That goes for the server's disk and for the copies in remote storage, the cold storage and the backups.

On a server hosted by Addax Data Science and Smart Parks, the storage provider encrypts all these copies. See [hosted service](hosted-service.md).

## How are backups protected?

Backups are optional and run every night. They go to a separate bucket, with a key that is only for backups. That key cannot erase the backup history. So even someone who takes over the server cannot wipe the backups of the last 90 days. See [operations](operations.md#automated-backups).

## What is planned?

Encryption of the database backup by the app before it is uploaded.

## How do I report a security problem?

Please do not open a public issue. Report it privately on [GitHub](https://github.com/PetervanLunteren/AddaxAI-Connect/security) or email [peter@addaxdatascience.com](mailto:peter@addaxdatascience.com). See the [security policy](https://github.com/PetervanLunteren/AddaxAI-Connect/security/policy).
