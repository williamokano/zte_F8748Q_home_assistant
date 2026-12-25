# Instructions for agents

A Home Assistant integration that exposes the WiFi networks of a ZTE F8748Q router. It is
only a bridge: schedules, timers and guest logic belong in the user's automations.

## Layout

- `custom_components/zte_f8748q/api/`: the client. It must not import Home Assistant.
- `coordinator.py`: refreshes, and the only path for changes. It refuses unselected networks.
- `config_flow.py`: login, network selection, options and new login after a refusal.
- `tests/fake_router.py`: the simulated router.

The protocol was worked out in https://github.com/williamokano/zte_F8748Q_cli. Its `AGENTS.md`
describes how the router works: read it before adding a request, and try new ones there first.

## The real router

It is someone's working internet connection.

- Ask the owner before anything that logs in to it, and again before each change.
- Never send a refused login again: the router locks. `Client` guards this.
- It serves one user at a time. From the same address, a new login ends the older session. While
  another address is logged in, a login is accepted but every page is refused, also after the other
  logs out. `GET /` then shows a form that ends the other session (`login_preempt`). Only
  use that for switches, never for reading. Log in rarely, do all work of a refresh in one session,
  and always log out.
- Tests must only connect to `127.0.0.1`. `test_real_networks_are_blocked` guards this.
- The fake router only repeats what was seen on the real one. Change the fake first when the
  real one behaves differently.
- Add to `TESTED` in `api/models.py` and the table in `README.md` only what was tried live.

Never log form values, passwords or tokens. Never put real network names, addresses or serial
numbers in code, tests or documents.

## Before you finish

```sh
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
```

Commit and push only when asked, with Conventional Commits and no co-author lines.
