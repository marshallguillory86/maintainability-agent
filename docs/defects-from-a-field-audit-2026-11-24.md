# Defect found in the field, 2026-11-24: no test ever switches accounts on one device

Version 0.1.0 · 2026-11-24 · Filed from a real incident in a private application (web and iOS), at its
product owner's order: *"leave a note … on how to detect this … so it can never happen again."*
Untriaged: give it a D-number in `defect-register-chat-surface.md` and build it test first. The
security side is filed in secure-code-agent as `docs/defects-from-a-field-audit-2026-11-24.md`,
detector `client-store-identity`. That note has the full incident. This one covers MA's part.

---

## What happened, in one paragraph

The app kept each reader's notes, highlights and bookmarks on the device (IndexedDB and localStorage on
the web, SwiftData on iOS). The device stores recorded no account, and sign-out cleared only tokens.
Account B, signing in after account A on the same browser or phone, saw A's private data, and sync
uploaded it into B's account. This was live in production on both platforms. MA graded the repository
well, and its test-effectiveness pillar was satisfied. The suite had strong two-account tests **on
the server**. It had **none** that signed out on a device and signed in as someone else.

## What MA should have said

This is absence-as-evidence (ADR-014). The repository has:

- accounts (sign-in and sign-out routes, a session);
- user-owned client storage (IndexedDB, localStorage, SwiftData `@Model`, UserDefaults, Room);
- a sync path that uploads local records.

Yet no test exercises the identity change on the client. Given that combination, the missing test is
evidence of an untested behaviour with privacy consequences. It should not be scored as neutral.

## How to detect it

1. **Preconditions.** All three must hold, each detected by grep:
   - Accounts: the sign-in and sign-out handlers.
   - Client storage: as in the secure-code-agent detector's step 1.
   - Upload of local records: a POST or PUT whose body comes from a local-store read.
2. **Search the test tree** for a test that does all four of these:
   - signs in as one identity;
   - writes or holds user data;
   - signs out or changes identity;
   - asserts what a second identity sees or sends.

   Signals: two distinct account or user fixtures in one client-side test file (`accountA`/`accountB`,
   `userA`/`userB`, `alice`/`bob`), plus a call to sign-out or identity-change. Server-only tests that
   hit the API with two bearer tokens do **not** count, because they never touch the device store.
3. **If none is found,** emit a test-effectiveness finding: **"No test switches accounts on one
   client: user data held on the device is untested across sign-out"**. Point at the store and sync
   files. Severity high when the stores hold user content.
4. **Remediation prompt, bounded.** "Add a two-account device test: A signs in and writes, A signs
   out, B signs in. Assert that B's views show nothing of A's and that B's sync sends nothing of A's.
   Add a variant with an unsynced edit by A, and one with data written while signed out."

## Fixtures (write these first)

- **A repo that must fire.** A server test with two tokens, client stores, and a sync, but no
  client-side account switch.
- **A repo that must not fire.** The same, plus a client test that signs A out and asserts B's empty
  view and empty upload.
- **A repo with no client storage.** It must not fire.

## Why it matters beyond this repo

Every pass was green: this tool, secure-code-agent, an IDOR audit with its CI lint, and a hostile
audit. Every one of them looked only at the server. A coverage number cannot see this either, because
the code that leaked was well covered. It was simply never run with a second account.
