# Security risks and controls

Status: **Built** means it is in the code and tested. **Planned** gives the phase.

## 1. Biggest risk: one restaurant reaching another's data

| How it could happen | Control | Status |
|---|---|---|
| Changing an ID in a URL | Membership check on every tenant request; 404 for outsiders | Built |
| A query without a restaurant filter | Automatic filter; row-level security underneath | Built |
| Linking to another restaurant's row by ID | Composite foreign keys | Built |
| The tenant setting left over on a reused connection | Setting lasts only for the transaction, and is cleared early inside longer ones | Built |
| A failed request leaving partial changes | The request's transaction is rolled back | Built |
| An employee reaching another branch of their own restaurant | Branch check in the application only (see limits below) | Built |
| Joining another restaurant's live events | Server chooses the groups after checking membership | Built |
| Background jobs, exports and caches | Every job and cache key carries the restaurant ID and opens the tenant context | Built |
| A new table added without protection | Test that inspects every tenant table | Built |
| Database role that skips row-level security | Checked on every new connection; the app refuses to run | Built |

### What is tested

Automated tests try these against real PostgreSQL, using the same kind of role as the app:

| Attempt | Result |
|---|---|
| Read everything as restaurant A, with no filter | Only A's rows |
| Read with no restaurant set | No rows |
| Add a row belonging to B while acting as A | Refused |
| Change B's row while acting as A | 0 rows changed |
| Move a row from A to B | Refused |
| Link A's row to B's row | Refused by the composite foreign key. An ordinary one allows it. |
| Delete a restaurant | 0 rows deleted |
| Open A's restaurant, branch list or branch as someone from B | 404, identical to one that does not exist |
| Open a branch as an employee not assigned to it | 403 |
| Use a badly written endpoint that forgets to filter, or trusts an ID in the request | Only A's rows are read or changed |
| Alternate, parallel and interleaved requests for A and B, including on one connection | No mixing |

On 2026-12-18 we also removed 18 protections one at a time. At least one test failed each time, so the tests do notice when a protection is missing.

### Known limits

1. **Branches are separated by the application, not by PostgreSQL.** Every endpoint must name a permission, and the base views check it at the right branch, but lists across branches must limit themselves. Row-level security covers restaurants only. An endpoint that forgets the branch filter could show one branch's data to an employee of another branch in the *same* restaurant. Each branch-level endpoint needs its own test.
2. **A model can allow a link between two branches** by naming it in `may_cross_branches`. PostgreSQL refuses all others, and no model does so today.
3. **An attacker who can run any SQL is not stopped.** They could set the restaurant themselves. Queries must always use parameters. Raw SQL exists only in the tenant context and the attempt counter, and both use parameters.
4. **The development role owns the tables**, so it could switch the protection off. Production must use the separate roles in [DEPLOYMENT.md](DEPLOYMENT.md). We tested those on 2026-12-18: the app works, and its role was refused every attempt to weaken the protection, including that of the audit log.
5. **Suspension is enforced in the API, in WebSockets and in the email jobs.** A new job must check it itself. The export job runs for suspended restaurants on purpose.
6. **Restaurant names, slugs, status and currency can be read by any backend code.** This is by design, but nothing private may be added to that table.
7. **WebSockets between processes need Redis.** Tried with two processes on one machine, and behind the real proxy, but not yet on several machines.

## 2. Accounts and permissions

| Risk | Control | Status |
|---|---|---|
| Endpoint left open by mistake | Sign-in required by default; a test lists every public route | Built |
| Stolen password database | Argon2 hashing, common-password check, 10-character minimum | Built |
| Two accounts for one email in different case | Database constraint | Built |
| Taking over a restaurant with a stolen session or password | Ownership changes also need a link from the owner's mailbox and a new owner who accepts; every owner is told | Built |
| The platform taking over a restaurant | Recovery only by a Platform Owner, with two proofs of identity, a 7-day wait, notices to all owners, and never for platform staff | Built |
| Guessing the password in a stolen session | 5 attempts in 15 minutes, recorded | Built |
| Approving one's own application | Refused, except for a Platform Owner | Built |
| Fake or mass applications | Email must be confirmed first; 3 a day per email and 5 an hour per address | Built |
| Managers raising their own or a friend's access | Rules in [PERMISSIONS.md](PERMISSIONS.md), section 5, checked under a lock | Built |
| Managers undoing an owner's decision | Suspensions and overrides remember that an owner made them | Built |
| Adding someone to a restaurant without their knowledge | They must accept, from the invited account | Built |
| Finding out who has an account by inviting them | Same answer either way | Built |
| Using invitations to send unwanted email | 100 per restaurant a day, 3 per recipient an hour | Built |
| Password guessing | 10 attempts per account and 100 per address every 15 minutes, counted before the password is checked | Built |
| Locking someone out by failing on purpose | Browsers that signed in before have their own count; blocks end after 15 minutes | Built |
| Finding out which emails are registered | Same answers and same amount of work for sign-in, registration and reset | Built |
| Stolen or guessed reset links | Work once, for one hour, and end when the person signs in. Never stored, logged by us, or sent to a server in a URL. | Built |
| Links in emails pointing to an attacker's site | Address comes from settings, not from the request | Built |
| Preparing an account for someone else's email | Password is chosen only after the email is confirmed | Built |
| Flooding someone with emails | 3 per recipient and 20 per address each hour | Built |
| Stolen session | Ends after 12 hours, on sign-out, on password reset and on deactivation | Built |
| Session ID planted before sign-in | Replaced on sign-in | Built |
| Takeover of a platform account | Two-factor sign-in, which platform staff and restaurant owners must use. Anyone else can. | Built |
| Platform staff gaining more power | Only the Owner assigns permissions; limits per role are fixed in code; checked on every request | Built |
| Losing or hijacking the Platform Owner role | Owners are managed only on the server, never through the API | Built |
| Platform staff misusing access | No access to operational data without a grant. Grants only allow looking, end by themselves, and each page opened is logged where the owner sees it. | Built |
| Someone hiding what they did | Audit log that the app cannot change, saved together with each change | Built |

### Known limits of sign-in

1. **Two-factor codes can be phished.** A fake page can ask for the code and use it within a minute. Passkeys would prevent that and are not built.
   Codes work once, secrets are stored encrypted, recovery codes only as a hash. Live sockets of an owner without a second factor are not closed, but carry no data.
2. **A large attack from many addresses is slowed, not stopped.** Each account is protected, but nobody is alerted.
3. **An unattended device stays signed in** for up to 12 hours. There is no shorter limit for inactivity.
4. **Nobody is alerted about sign-ins.** They are in the audit log, but someone has to look. People do get an email when their password or second factor changes.
5. **People cannot change their email, or see their sessions.** Changing the password signs out every other device.
6. **A stranger can use up someone's 3 emails per hour.** The links in those emails still work for the real person.
7. **No email has gone through a real mail server.** They are sent by SMTP in the browser tests, to a small server inside the tests.
8. **An email job interrupted midway is not repeated.** The person has to ask again.

### Audit log

Recorded: registration, sign-in, failed and blocked sign-in, sign-out, password reset, refused access by a signed-in person, every change to platform staff and settings, and restaurant suspension and reinstatement. Inside a restaurant: invitations, joining, every change to roles, members and overrides, and refused attempts. Also: approval and rejection of applications, every step of an ownership change or recovery, and every request, creation, download and deletion of an export.

Never recorded: passwords, tokens, links, cookies, full web addresses, or the email typed in a failed sign-in, because people sometimes type a password there.

Known limits:

1. **The table's owner and database administrators can still remove the protection.** The app cannot, if production uses separate roles. Only a copy sent to another system would reveal such tampering, and there is none yet.
2. **Someone who controls the app server could add false records,** though not change existing ones.
3. **Refusals are recorded up to 100 per person per hour,** so nobody can fill the log. Later ones in that hour are not recorded.
4. **Visitors who are not signed in are not recorded when refused,** except for failed sign-ins.
5. **Password reset requests are not recorded,** only completed resets.
6. **Reading the audit log is not itself recorded.**
7. **Free text can contain anything.** The reason for a suspension is stored as typed.
8. **Archives have to be copied off the server by hand.** See [AUDIT_RETENTION.md](AUDIT_RETENTION.md).

### Roles inside a restaurant

Known limits:

1. **A manager can still harm their own branch.** Within their limits they can remove or suspend employees. The audit log shows it, but nobody is alerted.
2. **Access given by a manager stays when the manager leaves.** The owner has to review it.
3. **Ownership has limits of its own,** listed in [OWNERSHIP.md](OWNERSHIP.md), section 5.
4. **Every endpoint names its permission,** and a test fails if one does not. Whether a permission is sensible for a role is still for the owner to judge.
5. **Everyone with `staff.view` sees the email addresses** of staff at their branches.

### Data export

| Risk | Control | Status |
|---|---|---|
| Another restaurant's data in an export | Tenant filter, row-level security, and a check of every row while writing | Built |
| A manager or stranger exporting | Owners only, with a recent password | Built |
| Someone losing ownership in between | Checked when asking, when the job runs, and at each download | Built |
| A leaked or forgotten file | Encrypted with its own key, random name, never served directly, deleted after 24 hours | Built |
| A link to the file being passed on | There is no link: downloading needs the right session and password | Built |

Known limits:

1. **Once downloaded, we cannot protect the file.** It contains staff names and email addresses. The owner is responsible for it.
2. **The key and the file are both ours.** Someone who controls both the database and the file storage can read an export during its 24 hours.
3. **An export is built in memory.** That is fine for today's small data, but must change before orders are exported.
4. **Deletion depends on the job worker,** with the daily cleanup as a second chance. Downloads stop at the right time regardless.

### Public pages and pictures

| Risk | Control | Status |
|---|---|---|
| A public page showing private data | Public views name each field, and run in the restaurant's tenant context | Built |
| Listing a restaurant that does not want it | Owners choose to be listed. A suspended restaurant has no public page. | Built |
| A harmful or revealing upload | Only pictures, at most 8 MB, always drawn anew without their metadata | Built |
| A script on a restaurant's page | Sections are plain text and IDs, checked by kind. Colours must be colours. | Built |
| A misused QR code | It only opens ordering at one table, and can be replaced | Built |

### Ordering

| Risk | Control | Status |
|---|---|---|
| A guest choosing their own price | The server works out every price from the menu. Prices sent by a browser are ignored. | Built |
| One guest acting for another, or at another table | A random secret per person, kept as a hash, in a cookie that scripts cannot read. It works for one visit. | Built |
| Ordering twice by accident | A key per order (decision D28), and a lock on the visit | Built |
| Pranks from far away | Pickup needs an account and is limited to 10 starts an hour | Built |
| Sockets that stay open after access ends | Checked at every change of access and once a minute | Built |
| A live message giving something away | Messages carry only a type, an ID and a version | Built |

Known limits:

1. **A photo of a table's QR code lets someone join from elsewhere** while the code is valid. Staff see the order and the name, can cancel it, and can replace the code.
2. **People at one table see each other's names and dishes.** That is the point of ordering together, but someone who joins a visit that was not closed sees it too. Staff should end visits when guests leave.

### Money

| Risk | Control | Status |
|---|---|---|
| A forged "paid" message or return address | Ignored. The server asks the provider and compares amount and currency. | Built |
| Counting a payment twice | One lock and one state change, tested with six checks at once; a key per request | Built |
| Two people paying the same part | Payments under way are set aside from what is left | Built |
| Pretend money taken for real | Marked in the database and on every screen and receipt; off unless the server and the owner allow it | Built |
| Staff hiding money | Refunds, cancelled bills and unpaid visits are in the audit log with a reason; payment history cannot be changed | Built |
| Guessing coupon codes | 30 tries an hour from one address, and one answer for nearly every refusal | Built |

Known limits:

1. **Tax and invoice rules are not checked by the software.** Each restaurant sets its own rates. Whether the receipts meet Nepal's rules has to be confirmed by an accountant.
2. **Recording cash or a card payment is trusted.** The software cannot see the till or the terminal. Closing the day compares the counted cash with the books, and corrections are in the audit log.
3. **No real payment provider has been connected**, so that part is proven only against the simulated one.

### Staff and pay

- Nobody can set or pay their own salary, except that owners are not on the payroll at all.
- The audit log says that someone's pay was changed, but not the amount, because more people can read the log than the payroll.
- Everyone who works at a branch can see the names of their colleagues there, and nothing more about them.

### Guests, chat and support

| Risk | Control | Status |
|---|---|---|
| Invented reviews | Only someone with an account who took part in a visit where something was served, once per visit, and never someone who works there | Built |
| A restaurant hiding bad reviews to look better | Hidden reviews still count in the rating, and hiding is in the audit log | Built |
| Spending the same points twice | The customer's row is locked; the ledger cannot be changed | Built |
| Points from pretend money | Bills with a simulated payment earn nothing | Built |
| Reading someone else's chat on a shared computer | A secret in a cookie, and for people with an account also their sign-in | Built |
| Flooding the chat | Limits per conversation and per address | Built |
| The chatbot making things up | It only repeats the restaurant's own data and rules. No language model. | Built |
| Staff remarks reaching a guest | The team chat has its own table | Built |
| Platform staff looking around | See the grants in [PERMISSIONS.md](PERMISSIONS.md), section 2 | Built |

Known limits:

1. **Points that were used before a refund are gone.** A refund takes back what a bill earned, but not below zero. So someone can earn points, spend them, and then get their money back. Staff decide about each refund, and it is in the audit log.
2. **A guest without an account loses the conversation** when they clear their cookies.

### Every endpoint

`tests/test_every_endpoint.py` reads the list of endpoints from the code and tries each one as a visitor, as another restaurant's owner, as a member without permissions, and as a manager of another branch. It also checks that the named permission, and no other, opens it. New endpoints are covered without anyone adding them.

### Applications

Known limits:

1. **Reviewers must check the applicant themselves.** The system proves only the email address.
2. **Rejected applications are kept** with the applicant's contact details. How long is still to be decided.
3. **Anyone with the link from the email can see the application's status.**

## 3. Web application

| Risk | Control | Status |
|---|---|---|
| Forged requests from another site | CSRF tokens on every change, also before sign-in; `SameSite` cookies; a test checks every route | Built |
| Another site opening a WebSocket | Origin check | Built |
| Script injection through names, notes, reviews or chat | React escapes text; no raw HTML; website sections store structured data, not HTML | Ongoing |
| Injected script doing harm anyway | HttpOnly session cookie; Content Security Policy that allows scripts only from the site itself | Built, tried behind the proxy |
| Harmful uploads | Check the real file type, limit size, re-encode images, reject SVG, random file names | Built |
| Unencrypted traffic | HTTPS redirect, secure cookies and HSTS in production settings | Built, tried behind the proxy |
| Error messages revealing internals | One error format with generic messages; debug off in production | Built |
| Subdomain planting a cookie | `__Host-` cookie names in production | Built, tried behind the proxy |
| Logs giving something away | No cookies, tokens or passwords. The proxy shortens addresses that hold a table code, a receipt or a payment; a browser test looks for them. | Built, tried behind the proxy |

## 4. Ordering and payments

| Risk | Control | Status |
|---|---|---|
| Fake "payment successful" redirect or screenshot | Only the server's own check with the provider counts | Built |
| Callback sent twice, or two at once | Row lock, unique provider reference, checked status changes | Built |
| Paying less than the bill | Compare amount and currency with our record | Built |
| One payment reused for another bill | Reference unique and tied to one payment | Built |
| Changed prices from the browser | Server calculates every price | Built |
| Provider keys leaking | Encrypted in the database with a key kept outside it; never returned by the API or logged | Planned, together with the first real provider. The simulated one has no keys. |
| Fake orders from a photographed QR code | Staff see every order with a name, and can cancel it, close the visit and replace the code; request limits. Nobody has to approve the first order of a table. | Built |

Card numbers never enter the system.

## 5. Operations

- Secrets come from environment variables. `.env` and `.local/` are in `.gitignore`.
- In production, use one database role for migrations and another, with fewer rights, for the running app. [DEPLOYMENT.md](DEPLOYMENT.md) has the exact commands.
- `scripts/backup.py` makes backups, checks them and restores them, and `scripts/rehearse.py` tries that out. Backups are not encrypted by it: [INSTALL.md](INSTALL.md) shows how to encrypt the copy that leaves the server.
- Check dependencies for known vulnerabilities in every release. On 2026-12-18 `npm audit` found none, and `pip-audit` found one, in `pip` 26.1.2 itself. Upgrading `pip` fixes it, so the setup steps now do that. `pip-audit` found none after the job queue was added.
- The audit log must not contain passwords, tokens or payment secrets.
- The reverse proxy must set `X-Forwarded-Proto` itself and discard any value from the client. Production settings trust it.

## 6. Before real restaurants use it

- All Phase 1 isolation and permission tests pass.
- Two-factor sign-in, Content Security Policy and request limits are in place. *(Built.)*
- Backup and restore have been rehearsed. *(In a test cluster. Do it once on the real server.)*
- The containers in `deploy/` have run on a test server. *(Not yet. What runs inside them has, with `--production` in the browser tests.)*
- Archives and backups are copied to another place.
- Someone other than the authors has reviewed security.
- Legal duties for customer data, tax and invoices are confirmed for the launch country.
