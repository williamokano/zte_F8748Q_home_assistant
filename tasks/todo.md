# v0.1: switches for WiFi networks

- [x] Client in `api/` and a fake router, with tests
- [ ] Live read check: compare the list with `zte_F8748Q_cli wifi list --json` (ask first)
- [x] Config flow, options, new login after a refusal, coordinator, switches, diagnostics
- [x] Manifest, HACS file, icon, CI, release workflow, README
- [x] hassfest passes
- [ ] HACS action passes (needs a push, and topics on the GitHub repository)
- [ ] Live switch check on one network, then restore it (ask first)
- [ ] Try it on HAOS through the Marketplace, including a restart
- [ ] Release `v0.1.0` (only when asked)

## Changes from the plan

- No `strings.json`: custom integrations only use `translations/en.json`.
- No `entity.py`: there is one kind of entity, in `switch.py`. `session.py` was added for the HTTP session.
