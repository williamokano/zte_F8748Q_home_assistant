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
- [ ] Switch on and off on HAOS with that version
- [ ] Release `v0.1.0` (only when asked)

## Changes from the plan

- No `strings.json`: custom integrations only use `translations/en.json`.
- No `entity.py`: there is one kind of entity, in `switch.py`. `session.py` was added for the HTTP session.

## Learned on the real router

- It serves one user at a time, and a refused page is a "404 Not Found" page with status 200.
  From the same address, a new login ends the older session. From another address, the login is
  accepted, but only the older session gets pages until it logs out. Seen with HAOS and a computer.
- [ ] Unknown: how long an abandoned session blocks others
