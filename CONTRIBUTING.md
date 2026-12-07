# Contributing

Thanks for helping. This file explains how to get a change merged.

## Before you start

- **Bugs:** open an issue with steps to reproduce, unless it is a security
  problem (see [SECURITY.md](SECURITY.md)).
- **Features:** open an issue first for anything larger than a small fix, so we
  can agree on the approach before you write code. Check the
  [roadmap](docs/ROADMAP.md).
- **Questions:** use GitHub Discussions.

## Making a change

1. Fork, then create a branch from `main`.
2. Set up the environment as described in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
3. Make the change with tests. Test failure cases, not only the happy path.
4. Run `make check` and fix everything it reports.
5. Update documentation that describes the changed behavior, and add an entry
   under "Unreleased" in [CHANGELOG.md](CHANGELOG.md) for user-visible changes.
6. Open a pull request and fill in the template.

## Standards

- **Scope.** One logical change per pull request. Refactors go in their own PR.
- **Dependencies.** Avoid new ones. If you need one, explain in the PR what it
  does, why the standard library or an existing dependency is not enough, and
  check that it is maintained. Pin it through the lockfiles.
- **Python.** Type hints everywhere (mypy strict), ruff formatting, small
  modules grouped by domain. Raise domain errors from `clawstack/errors.py` in
  services; never swallow exceptions.
- **TypeScript.** Strict mode, no `any`, server state through TanStack Query,
  API types from the generated schema.
- **Security.** Permission checks belong in server code. Never log secrets.
  Treat anything a tool fetches as untrusted.
- **Database.** Every schema change has a reviewed Alembic migration with a
  working downgrade.
- **UI.** Every visible control must work. No placeholder data outside tests.
- **Writing.** Short, plain sentences in docs, comments and messages. Comments
  explain why, not what.

## Commits

Write commit messages in the imperative mood with a short summary line and,
when useful, a body explaining the reason for the change.

## License

By contributing you agree that your contributions are licensed under the
[Apache License 2.0](LICENSE).
