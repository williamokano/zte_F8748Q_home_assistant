# v0.1: switches for WiFi networks

- [x] Client in `api/` and a fake router, with tests
- [x] Live read check, with several sessions in a row
- [x] Config flow, options, new login after a refusal, coordinator, switches, diagnostics
- [x] Manifest, HACS file, icon, CI, release workflow, README
- [x] hassfest passes
- [x] HACS action passes
- [x] Live switch check on AP3: off, on, and off during another login (all restored)
- [x] Installed on HAOS and reads the router
- [ ] Switch and restart on HAOS, with the lost session fix
- [ ] Release `v0.1.0` (only when asked)

## Changes from the plan

- No `strings.json`: custom integrations only use `translations/en.json`.
- No `entity.py`: there is one kind of entity, in `switch.py`. `session.py` was added for the HTTP session.

## Learned on the real router

- Any other login silently ends the session. The next page is then a "404 Not Found" page with
  status 200 and no token. The client starts over with a new session.
- [ ] Unknown: what logged in at the same moment as the first switch on HAOS
