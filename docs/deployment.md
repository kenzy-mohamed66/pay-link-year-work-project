# Deployment and rollback

## How a deployment works
`scripts/deploy.sh` is the only way the stack is deployed, by the pipeline and by hand.

1. The running image `paylink-app:current` is kept as `paylink-app:previous`.
2. The new image is built and becomes `paylink-app:current`.
3. The database and RabbitMQ start, then the one-shot `migrate` service runs
   `scripts/migrate.sh`, which applies the new SQL files in `migrations/` (each file
   once; applied files are recorded in `schema_migrations`). The app and the workers
   wait for it, so a plain `docker compose up` also creates the tables.
4. The app and the two workers (`notifications-worker`, `reconciliation-worker`,
   same image) start, and `/health` is checked for up to about a minute.
5. If the check fails, `scripts/rollback.sh` runs automatically and the step still
   ends red, so the failed version is noticed.

On every push the pipeline runs this on a clean GitHub machine, pays one bill with
`scripts/smoke.py`, and tests the rollback. On `main`, the `deploy` job runs it on the
team machine that has Docker and a self-hosted runner. It is switched on with the
repository variable `DEPLOY_ENABLED = true` and uses the secrets `AUTH_SECRET`,
`ADMIN_PHONE` and `ADMIN_PASSWORD`.

## Rollback by hand
```
bash scripts/rollback.sh
```
It puts `paylink-app:previous` back for the app and both workers and checks
`/health`. Data is not touched; events still waiting in RabbitMQ are kept.

## Limits
- Migrations only add things, so the previous image still works after a new one ran.
  A migration that removes or renames a column would need its own rollback.
- Only the application is rolled back, not the database contents. The volume `db_data`
  is kept between deployments.
