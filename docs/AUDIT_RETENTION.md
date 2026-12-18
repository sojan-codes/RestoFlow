# Audit log: retention and archival

**Built:** the retention setting, its two-year minimum, and data minimization.
**Designed only:** archival. Nothing is moved or deleted automatically today, and nothing will need to be until the first records are two years old.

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

## 3. Archival design

### Goals

- Old records leave the main database but can still be found when needed.
- The application can never do this itself, even if it is taken over.
- Nothing is deleted until a verified copy exists elsewhere.
- Any change to an archive can be detected.

### Roles

A third database role, `rms_archiver`, is used only by the archival job, on a separate machine or account from the web server. It can read and delete **only records older than the retention period**:

- a policy `TO rms_archiver` for `SELECT` and `DELETE`, with a condition on `created_at`;
- the append-only trigger makes an exception only for that role, only for `DELETE`, and never below the 24-month minimum, whatever the setting says.

The web application's role keeps `SELECT` and `INSERT`, as now.

### Monthly job

1. **Select** one full month that is past the retention period. Skip anything under a legal hold.
2. **Export** it to compressed files, one for platform events and one for each restaurant. Separate files mean one restaurant's history can be provided or erased without opening another's.
3. **Reduce** personal data further: remove IP addresses, unless an investigation needs them.
4. **Encrypt** with a public key. The private key is kept offline by the Platform Owner, so the server can write archives but not read them.
5. **Describe** the files in a manifest: period, number of records, SHA-256 of each file, and the hash of the previous manifest. This chain reveals a changed, missing or reordered archive. Sign the manifest.
6. **Store** the files off-site, in storage that refuses changes for a set time.
7. **Verify** by downloading them again and comparing hashes and record counts.
8. **Delete** exactly those records from the main log, in one transaction, and check the number deleted against the manifest. If it differs, undo everything.
9. **Record** the event in the audit log: period, number of records and manifest hash.

If any step fails, the records stay where they are and the job runs again later.

### Reading an archive

This needs the Platform Owner's offline key and a written reason, and is itself recorded. A restaurant owner may ask for their own restaurant's archive.

### Deleting an archive

Archives are deleted when the legal period ends, unless under a legal hold. Each deletion is recorded.

## 4. Still to decide

1. The legal retention period, and whether it differs between sign-ins, staff changes and financial records.
2. Where archives are stored, and who pays for it.
3. Who holds the private key, and who can replace it if it is lost.
4. How to handle a request to erase personal data that appears in the log.

The job should be built in Phase 9, before launch. That leaves at least two years before it first has work to do.
