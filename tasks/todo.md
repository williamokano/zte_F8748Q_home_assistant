# v0.1: switches for WiFi networks

- [x] Client in `api/` and a fake router, with tests
- [x] Live read check, with several sessions in a row
- [x] Config flow, options, new login after a refusal, coordinator, switches, diagnostics
- [x] Manifest, HACS file, icon, CI, release workflow, README
- [x] hassfest passes
- [x] HACS action passes
- [x] Live switch check on AP3: off, on, and off during another login (all restored)
- [x] Installed on HAOS and reads the router
- [x] Restart on HAOS keeps the switch and its state
- [x] Polling every 30 minutes, configurable or off, and the last state is kept while the router is in use
- [x] Switching takes over from another user, reading never does
- [x] Switch on and off on HAOS with that version
- [ ] Switch on HAOS while logged in to the router page, which should take over, also while logged in to the web page
- [ ] Release `v0.1.0` (only when asked)

## Changes from the plan

- No `strings.json`: custom integrations only use `translations/en.json`.
- No `entity.py`: there is one kind of entity, in `switch.py`. `session.py` was added for the HTTP session.

## Learned on the real router

- It serves one user at a time, and a refused page is a "404 Not Found" page with status 200.
  From the same address, a new login ends the older session. From another address, the login is
  accepted, but only the older session gets pages until it logs out. Seen with HAOS and a computer.
- While refused, `GET /` shows a form with the other session: `login_preempt` with its
  `preempt_sessid` and `action=preempt` ends it. The page also has `action=preempt_cancel`, not used.
- [ ] Unknown: how long an abandoned session blocks others
