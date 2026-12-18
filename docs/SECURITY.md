# Security risks and controls

Status: **Built** means it is in the code and tested. **Planned** gives the phase.

## 1. Biggest risk: one restaurant reaching another's data

| How it could happen | Control | Status |
|---|---|---|
| Changing an ID in a URL | Membership check on every tenant request; 404 for outsiders | Phase 1 |
| A query without a restaurant filter | Row-level security returns nothing from other restaurants | Design tested; Phase 1 |
| Linking to another restaurant's row by ID | Lookups limited to the tenant, plus composite foreign keys | Design tested; Phase 1 |
| The tenant setting left over on a reused connection | Setting lasts only for the transaction | Design tested; Phase 1 |
| Joining another restaurant's live events | Server chooses the groups after checking membership | Phase 3 |
| Background jobs, exports and caches | Every job and cache key carries the restaurant ID and opens the tenant context | With each feature |
| A new table added without protection | Test that inspects every tenant table | Phase 1 |
| Database role that skips row-level security | Dev role created without superuser or `BYPASSRLS`; start-up check | Role built; check Phase 1 |

### What was tested

On 2026-12-18 we tried the design on PostgreSQL 18.4, in a temporary database, with the project's own database role:

| Attempt | Result |
|---|---|
| Read everything as restaurant A, with no filter | Only A's rows |
| Read with no restaurant set | No rows |
| Add a row belonging to B while acting as A | Refused |
| Change B's row while acting as A | 0 rows changed |
| Link A's row to B's row, ordinary foreign key | **Allowed. This is the gap.** |
| Link A's row to B's row, composite foreign key | Refused |

This proves the PostgreSQL design, not application code, which does not exist yet. The same attempts become permanent automated tests in Phase 1.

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
