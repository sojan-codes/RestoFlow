# Restaurant ownership

An owner controls everything in a restaurant, so no single step, person or stolen password should be enough to change who owns it. This page explains the rules. The code is in `backend/apps/access/ownership.py`.

## 1. Basics

- A restaurant can have several owners. They are equal.
- It always keeps at least one owner who can sign in.
- Someone becomes an owner only by accepting, from a verified account with the invited email address. Nobody can be made an owner by someone else alone.
- Ownership belongs to one restaurant. It gives nothing in any other.
- Managers, employees and platform administrators cannot start, confirm or accept any of this for themselves. No role or exception can include these rights.

## 2. How an owner is added, replaced or removed

| | Add an owner | Transfer ownership | Remove an owner, or step down |
|---|---|---|---|
| 1. Confirm password | Yes | Yes | Yes |
| 2. Type the restaurant's name | Yes | Yes | Yes |
| 3. Open a link sent to your own email, within 24 hours | Yes | Yes | Yes |
| 4. The new owner confirms their password and accepts, within 7 days | Yes | Yes | |
| Result | One more owner | The new person replaces you | That person loses all access |

Step 3 is what protects against a stolen session or password: the thief would also need your mailbox.

Until the last step, nothing changes. Every owner is told by email when a change is confirmed and when it takes effect, and any owner can cancel it before that. The person who asked must still be an owner at each step. If someone stops being an owner, whatever they started ends as well.

## 3. The first owner

When an application is approved, the restaurant is created without an owner, and the applicant is invited. Until they accept, nobody can enter it, including the person who approved it. The invitation lasts 14 days, and a reviewer can send it again.

## 4. Recovery

Recovery is for an owner who has lost their account and their mailbox. An owner who only forgot their password should reset it.

**Only a Platform Owner can start a recovery.** Administrators and support staff cannot, and the permission cannot be given to them.

### Before starting

1. Ask the person to create a new account with an email address they control.
2. Verify who they are, in **at least two** of these ways: business registration, government ID, a call to a phone number known from before, in person, or a video call.
3. Check that they really own the business, for example against the original application.
4. Try to reach the current owners yourself.
5. Keep the evidence in a separate, protected file with a reference number. Do not put personal details in the system. It asks only for the reference and the methods.

### What happens

1. The Platform Owner confirms their password, types the restaurant's name, and enters the new email, the methods, the reference, and whether current owners lose their access.
2. All current owners and all Platform Owners are told by email at once.
3. **Nothing can happen for 7 days.** PostgreSQL also refuses a recovery without a waiting time.
4. During that time, any current owner can cancel it by signing in. They need no password, so it is quick. A Platform Owner can cancel it too.
5. After that, the new person has 14 days to accept.

### Safeguards

- It can never make platform staff an owner, including someone who joins the staff during the wait.
- It gives the Platform Owner no access to the restaurant.
- Only one recovery can run at a time, and only for a restaurant that is not suspended.
- It is in the platform's audit log with the name of the Platform Owner, the reference and the methods. The restaurant's own log has it too, without that name.

## 5. Known limits

1. **Owners are equal, so one can remove another.** It needs the steps above, and the removed person is told, but cannot stop it unless they cancel before it is confirmed. Disputes between owners have to be settled outside the system.
2. **The week only helps if an owner reads their email or signs in.** If nobody reacts, the recovery goes ahead. This is why the checks before starting matter most.
3. **Someone with access to an owner's mailbox can take over the account** with a password reset, and then ownership. Two-factor sign-in (Phase 9) will address this.
4. **If an owner cancels a recovery, the platform's log does not show it.** The restaurant's log does, and the platform sees it in the list of recoveries.
5. **There are no screens yet.** These steps exist in the API. The pages come in step 6.
