---
topic: Mobile-client contract (one front for phone and PC, what works without a network, how the Android phone joins the private network)
read_when: Deciding what the ninho app is on each phone (web on the iPhone, the Capacitor shell on Android, Kotlin later), building the Android shell, or asking how a phone reaches the ninho server over the private network
related_issues: [df-8x0m.23.8, df-8x0m.23.8.1, df-8x0m.23.8.2, df-8x0m.23.8.3, df-8x67l, df-caesf]
code: []
status: pronto
---

# Mobile-client contract

Written in parts. Only the decision on what the app is on each phone is here so far
(df-8x0m.23.8.1). What crosses between the phone and the server, what works without a network, the
owners, the check and what is left to the implementer come with df-8x0m.23.8, after the study of
offline copies and queues (df-8x67l). The rule that is already decided, the local copy and a queue
of changes with the server as the only writer, lives in `README.md`.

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
- **Still to test on her phone: opening ninho over the private network.** It decides what the shell
  does to join the network: if Android's always-on VPN keeps Tailscale up, the shell does nothing;
  if not, the shell asks the Tailscale app to connect when it opens (the
  `com.tailscale.ipn.CONNECT_VPN` broadcast, not checked at the source yet). The result goes here.
