# Start the Desktop project

Run from `/Users/mohdfaizankhan/Desktop/InternIQ`. Your private `.env` is in this folder, beside `.env.example`. Edit the real `.env` to configure Gemini; never add its key to `.env.example`, a browser setting, or Git. The existing frontend Neon connection is read from the nonempty `DATABASE_URL` in the process environment, root `.env`, root `.env.local`, then `web/.env.local` (later frontend files override earlier frontend files).

Use Python 3.11 and Node 22. With Node 22 on `PATH`:

```sh
.venv/bin/python scripts/run_local.py --check
.venv/bin/python scripts/run_local.py
```

If your default Node has a different version, either select Node 22 in your version manager or run with the official Node npm package:

```sh
npx --yes --package=node@22 -c '.venv/bin/python scripts/run_local.py --check'
npx --yes --package=node@22 -c '.venv/bin/python scripts/run_local.py'
```

Open `http://127.0.0.1:5174/app/profile` once the services are ready. Ctrl+C stops the API, worker and website started by this command. `--api-port` and `--web-port` select different free local ports. The command refuses an occupied port. It never stops an unrelated service.

The launcher overrides old remote engine URLs with the local Python API, gives that API and the Next.js server the same temporary service key, and keeps model credentials on the Python processes. The API and separate worker share `.local-runtime/engine.sqlite3`; model inference uses the selected provider. Hosted providers fail closed on generation failure. `.local-runtime/` is private and ignored by Git.

The website still requires an existing configured Neon workspace database and its approved schema. The launcher does **not** provision Neon, execute a hosted migration, install dependencies, or publish a deployment. `--check` makes no network or database calls and reports configuration presence only. Starting the website does not verify provider access or hosted database permissions; health checks and actual acceptance remain separate.

For this account Gemini inference and the two configured employer feeds have separate actual acceptance receipts. Adzuna is disabled because no account credentials are configured. Greenhouse/Lever cover configured employer boards only. Missing deadlines and unresolved requirements remain reviewable unknowns; they are not silently promoted to eligible applications.

The launcher uses local HTTP bound to loopback for development. Production uses HTTPS and the reviewed deployment configuration, with shared durable storage and a continuously running worker. Do not expose these development ports publicly.
