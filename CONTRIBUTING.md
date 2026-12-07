# Contributing

Thanks for helping. This page says how to propose a change and what a change must pass before it merges.

**One thing to know first:** `main` deploys to production, and the map is used every day to house families. So changes are small, checked, and switched off until the owner turns them on.

## Ground rules

- **This repo is public.** Never put a secret, a phone number, a person's id or a business figure in code, a commit, an issue, a pull request or a doc.
- **New features ship switched off.** Put the feature behind a named switch (`lib/features.ts`, read from `MAP_FEATURES`) whose default is off.
- **Monday is the source of truth.** The map reads the boards, adds sub-items and posts updates. It does not edit a property or a claim by itself, and nobody changes options that people added by hand on the boards.
- **Nothing goes live from a pull request.** Database migrations, hosting settings, switches and any run against a real outside service wait for the owner's word.
- **Keys go into each service's own settings page**, never into a chat, a commit or a doc.

## Set up

```bash
git clone https://github.com/Novahavens/Interactive-map.git
cd Interactive-map
npm install
cp .env.example .env.local   # keep MONDAY_DRY_RUN=1
npm run dev
```

More in [Development](docs/reference/development.md) and [Configuration](docs/reference/configuration.md). The claims agent has its own setup in [`nearsite-agent/README.md`](nearsite-agent/README.md).

## Make a change

1. **Branch from `main`.** Give the branch a short name that says what it does.
2. **Keep it small.** One purpose per pull request.
3. **Follow the code around you.** TypeScript in the map, Python in `nearsite-agent/`. Match the names, the layout and the comment style of the files you touch.
4. **Add or update tests** for what you changed. Rules go in `tests/unit/`, screens in `tests/browser/`, the agent in `nearsite-agent/tests/`.
5. **Update the docs** in the same pull request: the page under [`docs/`](docs/README.md) that covers the part you changed, and a line in [`CHANGELOG.md`](CHANGELOG.md).

## Check your work

Run these before every push. They need no secrets and send nothing.

```bash
npm run typecheck
npm run test:unit
npm run build

pip install -r nearsite-agent/requirements-dev.txt
bash nearsite-agent/scripts/verify_all.sh      # ends with ALL CHECKS PASSED
```

CI runs the same checks, plus the browser suites, on every pull request. A red check blocks the merge. Fix the cause: do not skip or disable a test to get green.

## Open the pull request

- Open it as a **draft**.
- Say what changed, why, and how you checked it. If it adds a switch, name the switch and say that it is off.
- If it adds a database migration, say whether it has been applied anywhere. The answer should be no.
- Commit messages and pull request text do not name an AI model.
- A pull request merges when the checks are green **and** the owner says so.

## Commit messages

One short line that says what the change does, then a blank line, then the reason if it is not obvious. Start the line with the part you touched, for example `Cockpit: show each home's rank and match score`.

## Reporting a bug or asking for a feature

Open an issue. For a bug, say what you did, what you expected and what happened, with a screenshot if you can. Use fictional names and addresses: never paste a real family's or owner's details.

For a security problem, do not open a public issue with the details. Follow [`SECURITY.md`](SECURITY.md).

## AI agents

Agents working in this repo follow [`AGENTS.md`](AGENTS.md) (the same text as [`CLAUDE.md`](CLAUDE.md)) and start from [Start here](README.md#-start-here) in the README.
