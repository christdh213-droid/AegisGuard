# Contributing

This is a portfolio project, so changes are welcome but reviewed carefully. Please open an issue before large changes.

## Ground rules

- **Security properties are the product.** Do not weaken authentication, authorization, consent binding, the audit ledger or bank isolation to make a demo or a test easier.
- **Do not edit `policies/`.** Its recursive hash is pinned in `policies/POLICY_HASH.txt`, and the gateway refuses to start on a mismatch. A deliberate policy change means regenerating the lock on purpose, in its own reviewed commit, with tests.
- **Never commit secrets.** `secrets/`, `*.key`, `*.sqlite3` and `.env` are ignored for a reason. Run `git status` before committing.
- **Keep claims honest.** Simulated components are labeled simulated. Test counts and benchmark numbers come from actual runs.

## Setup

Windows, Python 3.13, Node.js 24 and Chrome are what the project was verified on.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend; npm ci; cd ..
```

## Checks to run before a pull request

```powershell
.\.venv\Scripts\python.exe -m policies.lock
.\.venv\Scripts\python.exe -m pytest
cd frontend
npm run lint        # ESLint plus the plain-language and honesty copy checks (uses ..\.venv, or set AEGIS_PYTHON)
npm run build       # tsc --noEmit, then the production build
```

The browser suite drives real services on isolated ports with throwaway credentials and takes roughly 20 minutes. Run it only through the runner, which never touches your real `secrets/` folder:

```powershell
.\.venv\Scripts\python.exe -m scripts.run_ui_tests
```

## Things that surprise people

- **Wording lives in one dictionary.** All on-screen text comes from `frontend/src/copy/dictionary.ts` (plain wording by default, technical names behind the header toggle). `docs/GLOSSARY.md` is generated from it: run `npm run generate:glossary`, never edit it by hand. `npm run lint` fails on jargon in plain mode and on banned honesty terms in both modes.
- **API types are generated.** After changing operator API models, run `npm run gen:types` in `frontend/` to refresh `src/api/schema.d.ts`.
- **A test reads Git history.** The Evidence screen compares the benchmark report's timestamp with the newest commit that touched `aegisgate/`, `gateway/` or `backend/`, and a test asserts the report is current. If you change those folders, regenerate the report on your final code (`python -m benchmarks.ablation`, a few minutes) in a later commit, or that test will fail, correctly. CI checks out full history for this reason.
- **Ports.** Services use 5173, 8001, 8002 and 8010; the browser tests use 15173 and 18100 to 18102. Nothing falls back to another port.
- **One worker per service.** The gateway serializes decisions on purpose.
