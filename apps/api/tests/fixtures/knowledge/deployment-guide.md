# Deployment guide

## When to deploy

Production deploys happen Monday to Thursday between 9 am and 3 pm. There are no
deploys on Fridays, weekends or the day before a public holiday.

## Requirements

Every deploy needs a merged pull request with one approving review and a green
CI run. Database migrations must be backwards compatible with the previous
release so that a rollback does not require a down migration.

## Rollback

If error rates rise above two percent within fifteen minutes of a deploy, the
on-call engineer rolls back with the `release revert` command and opens an
incident.
