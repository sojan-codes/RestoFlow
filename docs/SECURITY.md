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
| Joining another restaurant's live events | Server chooses the groups after checking membership | Phase 3 |
| Background jobs, exports and caches | Every job and cache key carries the restaurant ID and opens the tenant context | With each feature |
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

1. **Branches are separated by the application, not by PostgreSQL.** Row-level security covers restaurants only. An endpoint that forgets the branch filter could show one branch's data to an employee of another branch in the *same* restaurant. Each branch-level endpoint needs its own test.
2. **Links between branches are not checked.** The database stops links between restaurants, but not, for example, an order at one branch pointing to a table at another. Tables that need this should include `branch_id` in their composite keys, starting in Phase 2.
3. **An attacker who can run any SQL is not stopped.** They could set the restaurant themselves. Queries must always use parameters. No raw SQL with user input exists today.
4. **The development role owns the tables**, so it could switch the protection off. Production needs a separate role for the running app (section 5).
5. **Suspension is enforced in the API.** Background jobs and WebSockets must check it themselves when they are built.
6. **Restaurant names, slugs, status and currency can be read by any backend code.** This is by design, but nothing private may be added to that table.
7. **Sign-in does not exist yet.** The tests start sessions directly, so login itself is untested.

## 2. Accounts and permissions

| Risk | Control | Status |
|---|---|---|
| Endpoint left open by mistake | Sign-in required by default; a test lists every public route | Built |
| Stolen password database | Argon2 hashing, common-password check, 10-character minimum | Built |
| Two accounts for one email in different case | Database constraint | Built |
| Managers raising their own access | Rules in [PERMISSIONS.md](PERMISSIONS.md), section 5 | Phase 1 |
| Password guessing | Limits per account and per address, without letting an attacker lock someone out for good | Phase 1 |
| Finding out which emails are registered | Same replies and similar timing for sign-in and reset | Phase 1 |
| Takeover of a platform account | Two-factor sign-in for platform staff and restaurant owners | Phase 9; must be done before real restaurants join |
| Platform staff misusing access | Limited, logged support grants | Phase 6. Until then they have no access to operational data. |

## 3. Web application

| Risk | Control | Status |
|---|---|---|
| Forged requests from another site | CSRF tokens, `SameSite` cookies | Settings built; used from Phase 1 |
| Another site opening a WebSocket | Origin check | Built |
| Script injection through names, notes, reviews or chat | React escapes text; no raw HTML; website sections store structured data, not HTML | Ongoing |
| Injected script doing harm anyway | HttpOnly session cookie; Content Security Policy | Cookie built; policy Phase 9 |
| Harmful uploads | Check the real file type, limit size, re-encode images, reject SVG, random file names | Phase 2 |
| Unencrypted traffic | HTTPS redirect, secure cookies and HSTS in production settings | Built, not yet deployed |
| Error messages revealing internals | Generic errors; debug off in production | Built for the health endpoint; rest Phase 1 |

## 4. Ordering and payments

| Risk | Control | Status |
|---|---|---|
| Fake "payment successful" redirect or screenshot | Only the server's own check with the provider counts | Phase 4 |
| Callback sent twice, or two at once | Row lock, unique provider reference, checked status changes | Phase 4 |
| Paying less than the bill | Compare amount and currency with our record | Phase 4 |
| One payment reused for another bill | Reference unique and tied to one payment | Phase 4 |
| Changed prices from the browser | Server calculates every price | Phase 3 |
| Provider keys leaking | Encrypted in the database with a key kept outside it; never returned by the API or logged | Phase 4 |
| Fake orders from a photographed QR code | Staff can require approval for a table's first order, replace its QR code, and close the session; request limits | Phase 3 |

Card numbers never enter the system.

## 5. Operations

- Secrets come from environment variables. `.env` and `.local/` are in `.gitignore`.
- In production, use one database role for migrations and another, with fewer rights, for the running app. Development uses one role for both.
- Backups will be encrypted, and restoring one will be tested, before launch (Phase 9).
- Check dependencies for known vulnerabilities in every release. On 2026-12-18 `npm audit` found none, and `pip-audit` found one, in `pip` 26.1.2 itself. Upgrading `pip` fixes it, so the setup steps now do that.
- The audit log must not contain passwords, tokens or payment secrets.
- The reverse proxy must set `X-Forwarded-Proto` itself and discard any value from the client. Production settings trust it.

## 6. Before real restaurants use it

- All Phase 1 isolation and permission tests pass.
- Two-factor sign-in, Content Security Policy and request limits are in place.
- Backup and restore have been rehearsed.
- Someone other than the authors has reviewed security.
- Legal duties for customer data, tax and invoices are confirmed for the launch country.
