# Security policy

The property map shows owner contacts and can add options to real housing claims, so we take reports seriously.

## Reporting a vulnerability

**Please do not post the details in a public issue, pull request or discussion.**

1. If the repository's **Security** tab shows a **Report a vulnerability** button, use it. The report stays private.
2. If it does not, open an issue titled *Security contact requested*. Put **no details** in it. A maintainer will reply with a private way to send the report.

A useful report says:

- what you found and where (a route, a page, a file),
- how to reproduce it, step by step,
- what someone could do with it.

Please do not test against real claims, real owners or the production boards. The component previews under `/dev/*` and the test suites run on made-up data.

## What to expect

- We will confirm that we received the report.
- We will tell you whether we can reproduce it, and what we plan to do.
- We will tell you when it is fixed. If you want credit, say so and we will name you in the changelog.

## Supported versions

Only the code on `main` is deployed and supported. There are no release branches.

## How the project is protected

What is exposed and what protects it, item by item, is in [Security and access](docs/reference/security.md). In short:

- Only the server holds secrets. The browser talks to `/api/*`.
- Database writes go through functions that check a server-side key.
- Webhooks are signature-checked or carry a key.
- Every outward step of the claims agent passes a safety gate, and the committed settings keep every live switch off. CI fails if a switch is committed on.

## If a secret leaks

If you find a key, a token or a password in this repository or its history, treat it as a vulnerability and report it as above. Do not use it.
