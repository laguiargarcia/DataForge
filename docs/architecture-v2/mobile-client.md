---
topic: Mobile-client contract (one front for phone and PC, what works without a network, how the Android phone joins the private network)
read_when: Deciding what the ninho app is on each phone (web on the iPhone, the Capacitor shell on Android, Kotlin later), building the Android shell, asking how a phone reaches the ninho server over the private network, or making a screen work without a network (the local copy, the queue, conflicts)
related_issues: [df-8x0m.23.8, df-8x0m.23.8.1, df-8x0m.23.8.2, df-8x0m.23.8.3, df-8x67l, df-caesf]
code: []
status: pronto
---

# Mobile-client contract

What the ninho app is on each phone, how it reaches the server, and what it does without a network.
The rule behind the offline part is in `README.md`: the phone keeps a local copy of what it shows and a
queue of the changes made meanwhile, and the server stays the only writer of the app database. The
study that this contract follows, with the projects read and the options weighed, is in the notes of
df-8x67l.

## What crosses

**Over the network.** The phone talks only to the ninho server, over HTTPS on the private network
(Tailscale), with the session cookie of the login. On Android the Capacitor shell loads the server's
own pages; no screen is inside the APK.

**What each screen does without a network:**

| Screen | Without a network |
| --- | --- |
| Compras (shopping list) | Reads the local copy; every change goes into the queue. First to be built. |
| Desejos (wishes) | Reads the local copy; every change goes into the queue. |
| Agenda | Reads the local copy only; no change without a network. |
| Finanças | Reads the local copy only. Edits and "aplicar" need the network: the button is off and the screen says why. |
| Login, people, the admin panel | Need the network. |

**On the phone.**

- The screens' files (HTML, JS, CSS) are kept by a service worker, so ninho opens without a network.
  It never keeps answers of the API: data lives only in the local copy. A new version is not
  loaded on its own: the app asks the person first, so an open form is never lost.
- The local copy and the queue live in IndexedDB, one store per person (two people may log in on the
  same phone). Each stored item carries the version of its shape, migrated when the app changes it.
- The app asks the browser to keep this storage (`navigator.storage.persist()`).
- **iPhone:** Safari erases what a site stored after 7 days without use unless the site is installed
  on the home screen. So the iPhone keeps changes without a network only when ninho is installed
  there (df-caesf, the manifest); in plain Safari the screen says so and works only online.

**The queue.**

- One change is one entry: the route, the body, an `op_id` (a UUID made on the phone) and the time
  it was made. Entries are sent in the order they were made, one at a time. A network failure stops
  the send and keeps the entry; the next send starts from it.
- A new item gets its id on the phone (a UUID, the same shape the server already gives items today).
  The server accepts it when no item has that id.
- Every change carries the final value (`comprado: true`, the new text), never an increment, and the
  server keeps the `op_id`s it has applied: a change sent twice, because its answer was lost, is
  applied once.
- The queue is sent when ninho opens, when it comes back to the front (`visibilitychange`), when the
  network returns (`online`) and right after each change. Nothing is sent with the app closed.
- **401** (the session ended): the queue stays as it is and the app asks for the login again.
- **409 or 422** (the server refuses the change): the entry leaves the queue for a list of refused
  changes that the person sees, and the screen reads the server again. No change is ever dropped
  without the person seeing it.

**Conflict.** The server stamps each field with the time it wrote it. A queued change sends, with each
field it changes, the stamp it had when the person changed it. When two people changed different
fields of one item, both changes stay. When both changed the same field, the last change to reach the
server wins, and the server answers with the value that stayed. Deleting wins over editing.

## Owners

- The server owns the data and its stamps, decides every conflict and keeps the `op_id`s it applied.
  Each module does this for its own routes (`server-modules.md`).
- The common part of the screens (`ninho/telas`, "Comum às telas") owns the local copy, the queue and
  its sending, the list of refused changes, and the service worker. A module's screen says only which
  of its data is copied and which of its changes are queued.
- The Android shell (`ninho/celular`) owns joining the private network, and nothing of the data.

## Check

- Tests of the common part, in `ninho/telas`: a change made without a network is kept, sent in order
  when the network returns, sent once when its answer was lost, kept on a 401, and moved to the
  refused list on a 409 or 422.
- Route tests in `tests/ninho/` for each module that queues: an item created with a phone id, the
  same `op_id` sent twice applied once, two people changing different fields both kept, the same
  field decided by the last to arrive, a change to a deleted item refused.
- A browser test (`ninho/telas/e2e`): open Compras, cut the network, add and mark items, reopen the
  page with the network still cut, bring it back, and see the server hold the changes.
- On the phones, once, by hand: on her Android phone, open ninho, turn the network off, reopen it, and
  see the screens come from the service worker inside the shell; the same on the iPhone installed on
  the home screen.

## Left to the implementer

The names of the stores and of the fields, the library over IndexedDB (`idb`, 1.5 kB, is what the
study points to; nothing heavier without Lucas's ok), how the service worker is built (the study
points to `vite-plugin-pwa`), where on the screen the refused list and the "no network" notice sit
(following `ninho/identidade/README.md`), how the server stores the field stamps and the applied
`op_id`s, and how long it keeps them.

## Decision

Lucas, 2026-11-24 (df-8x0m.23.8):

- **One front: the web screens of `ninho/telas`.** The PC has no screen of its own at first; the
  focus is the phone, mainly the Android phone of the other person of the house.
- **The iPhone (Lucas's) opens the web screens in Safari**, as an installable web app. A native
  iPhone app needs the Apple store (US$ 99 a year) or a free signature that expires every 7 days and
  a Mac to build it.
- **Web first, tested on the iPhone, Android later** ("depois que estiver bom verificamos o que
  precisa ser feito pra rodar no android"): Lucas did not have the Android phone at hand to test.

Lucas, 2026-12-10 (df-8x0m.23.8.1):

- **Android: a Capacitor shell over the same web screens**, built as an APK and installed by hand (no
  store on Android). The shell is df-8x0m.23.8.3.
- **Pure Kotlin later, for the native experience** (df-8x0m.23.8.2). Why not Kotlin now: the shell is
  thin and the API contract is the same, so moving later costs about what Kotlin costs today; a
  Capacitor project is a real Android project that takes native Kotlin pieces (a widget, background
  work, a notification) without rewriting the screens; Kotlin now means two code bases for good (the
  iPhone stays web), the offline queue written twice and the Android SDK in CI from the start.

Lucas, 2026-12-11 and 2026-12-12 (df-8x0m.23.8.3):

- **The shell does both things to join the private network.** When ninho opens, it asks the
  Tailscale app to connect (`com.tailscale.ipn.CONNECT_VPN`, read in the manifest of
  tailscale-android: an exported activity, with the broadcast as a fallback); with the network
  already up, the request changes nothing. And Android's always-on VPN for Tailscale, which she turns
  on once from the system's VPN screen that the shell opens, keeps the network up if a later
  Tailscale version drops the request.
- **The shell loads the server's screens over the private network**, not a copy inside the APK: each
  deploy reaches the phone with no new APK, and the login is the same one.

Lucas, 2026-12-14 (df-8x0m.23.8.1): **approved by use.** She installed the APK and uses ninho on her
Android phone over the private network with no complaint. The connect request with Tailscale off was
not tested on its own.

Lucas, 2026-12-14 (df-8x0m.23.8, after the study df-8x67l):

- **Conflict by field, with the server's stamp**: different fields changed by the two of them both
  stay; the same field, the last to reach the server wins. This refines "the last write wins, by
  item" of the earlier study (df-b4d2).
- **What goes into the queue**: the shopping list first, then the wishes; the calendar is read-only
  without a network; finance edits and "aplicar" need the network.
- **iPhone**: changes without a network only with ninho installed on the home screen; in plain Safari,
  a notice.
