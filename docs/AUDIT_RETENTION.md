# Audit log: retention and archival

**Built:** the retention setting, its two-year minimum, data minimization, and archiving. Archiving has to be started by a person or a scheduler of yours, and has nothing to do until the first records are two years old.

## 1. Policy

- Records stay in the main log for at least **24 months**.
- The Platform Owner can set 24 to 120 months, with `PUT /platform/settings/`. Nobody else can. Each change is recorded.
- The 24-month minimum is enforced by the API and by PostgreSQL. So someone who takes over an Owner's account cannot shorten it to hide what they did.
- No user, administrator or Owner can edit or delete records through the application.
- The legal requirements for Nepal, and for any other country where the platform operates, must be confirmed before launch. They may change these numbers, or set different ones for different kinds of record.

## 2. Personal information

The log keeps what is needed to answer "who did what, and when":

| Kept | Why |
|---|---|
| Account ID of the person acting | Leads to a name only while the account exists |
| ID of the person or thing affected | Same |
| IP address, for platform events only | Investigating attacks on accounts |
| Role, branch and permission names | What changed |

Not kept:

- Names, email addresses and phone numbers
- The browser or device. An earlier version stored it; that column has been removed.
- IP addresses in a restaurant's own events, since they would show an owner where their staff were
- The email address typed in a failed sign-in
- Passwords, tokens, links, cookies and full web addresses

Reasons typed by platform staff for a suspension are stored as written. The screens for this should remind people not to include personal details.

## 3. Archiving

### Goals

- Old records leave the main database but can still be found when needed.
- The application can never do this itself, even if it is taken over.
- Nothing is deleted until a checked copy exists.
- Any change to an archive can be detected.

### Who can do it

Only the database role `rms_archiver`, which the web application does not have. It can read and delete **only records older than 24 months**. That limit is in PostgreSQL itself, in two policies and a trigger, so a wrong setting or a changed command cannot get around it. The application's role keeps `SELECT` and `INSERT`.

### Once, before the first archive

On the Platform Owner's own computer, not on the server:

```
python manage.py make_archive_key --folder keys
```

Put `archive-public.pem` on the server. Keep `archive-private.pem` and its password offline, in two places. Without them no archive can be read, by anyone.

### Every month

```
DATABASE_URL=postgres://rms_archiver:...@host/rms python manage.py archive_audit --folder archive --public-key archive-public.pem
```

For each whole month that is past the retention period, it:

1. checks that the earlier archive is complete and unchanged;
2. writes one file for platform events and one for each restaurant, without IP addresses. Separate files mean one restaurant's history can be provided or erased without opening another's;
3. encrypts each file with a key of its own, which only the private key can open, so the server can write archives but not read them;
4. writes a manifest with the number of records and the SHA-256 of each file, and the hash of the manifest before it. This chain reveals a changed, missing or reordered archive;
5. reads the files again and compares them;
6. deletes exactly those records in one transaction. If the number differs, nothing is deleted;
7. records the event, with the manifest's hash, in the audit log itself.

If any step fails, the records stay where they are, and the next run starts that month again. **Then copy the folder off the server**, to storage that refuses changes for a set time. The command does not do this, because where it goes is still to be decided.

### Reading an archive

On the computer with the private key. A restaurant owner may ask for their own restaurant's archive.

```
python manage.py read_archive --folder archive                     # checks every file, needs no key
python manage.py read_archive --folder archive --file 2026-01-platform.audit --private-key archive-private.pem
```

Reading happens outside the platform, so write down who read what and why.

### Deleting an archive

Archives are deleted when the legal period ends, unless there is a legal hold. Delete the file, and keep its manifest.

## 4. Still to decide

1. The legal retention period, and whether it differs between sign-ins, staff changes and financial records.
2. Where archives are stored, and who pays for it.
3. Who holds the private key, and who can replace it if it is lost.
4. How to handle a request to erase personal data that appears in the log.

There is no legal hold in the software. Until there is, do not run the command while one applies.
