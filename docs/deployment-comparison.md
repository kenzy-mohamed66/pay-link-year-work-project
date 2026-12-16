# Deployment comparison: local, virtual machine, managed containers

PayLink today runs as `docker compose` (app + PostgreSQL). The same files run on all
three options below. Prices are public on-demand rates for AWS us-east-1, Linux,
checked in December 2026; check the AWS calculator before relying on them.

| | Local (team laptop, self-hosted runner) | Cloud A: one virtual machine (EC2 t3.small) | Cloud B: managed containers (ECS on Fargate + managed PostgreSQL) |
|---|---|---|---|
| Cost per month | No cloud bill. Costs a laptop that stays on, and the team's time. | About 15 USD for the machine (0.0208 USD/hour), plus disk and traffic. | About 18 USD for the app at 0.5 vCPU and 1 GB (0.04048 USD per vCPU-hour, 0.004445 USD per GB-hour), plus a separate bill for the managed database. |
| Scaling | None. One machine. | Bigger machine by hand; the compose file stays the same. | Add copies of the app with one setting. |
| Availability | Down when the laptop sleeps, is closed or loses its network. | Down if the machine fails, until it is replaced. Backups are our job. | The service restarts failed copies; the managed database offers backups and failover. |
| Deployment | Our `scripts/deploy.sh` on the runner. Fast, no setup cost. | The same script over SSH. About one hour to set up. | A new pipeline step and extra setup (registry, task definition, network). Roughly a day. |
| Main risks | One machine and one person's laptop. A self-hosted runner runs code from the repository, so the repository must be private. | Open ports and updates are our job. One machine is a single point of failure. | Costs grow with use and are harder to predict. More services to learn and configure. |

## What limits scaling in our code
- Every money movement takes one database-wide lock, so more copies of the app do not
  raise the number of payments per second. The database lock is the limit, not the
  server size.
- Each copy of the app starts its own retry timer. The per-payment lock keeps this safe,
  but it repeats work.
- Rollback restores the previous application image only. The database is not rolled back.

## Choice
Local deployment for development and the demo. For a first real launch, one virtual
machine is enough and cheapest to run: it uses the same compose file and the same
deploy script. Managed containers make sense only after the wallet lock is replaced
(for example one lock per wallet) and the team needs automatic recovery and scaling.
