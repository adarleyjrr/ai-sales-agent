# Dedicated development database

Use Supabase CLI 3.2.0 (verify the release checksum), Docker and a private SSH alias. Set HOST and DIR to the server and a new project directory. Keep credentials locally. Use only synthetic data.

On the server, check `ss -ltn` and `docker ps --format '{{.Ports}}'` for free ports 54520–54524 (shadow, API, PostgreSQL, Studio, mail). Check that project ai-sales-agent and its bridge are unused before initial creation. In DIR run

```sh
mkdir -p supabase/migrations
docker network create --driver bridge --opt com.docker.network.bridge.host_binding_ipv4=127.0.0.1 ai-sales-agent-local
docker network inspect ai-sales-agent-local --format '{{json .Options}}'
```

From the checkout sync only these paths. For an initial config-only start omit the second line until the database is ready.

```sh
scp supabase/config.toml "$HOST:$DIR/supabase/"
scp supabase/migrations/*.sql "$HOST:$DIR/supabase/migrations/"
```

On the server in DIR, with the pinned CLI on PATH, start PostgreSQL only. Keep status output private. Never capture raw status in reports.

```sh
supabase db start --network-id ai-sales-agent-local
docker port supabase_db_ai-sales-agent
docker inspect --format '{{.State.Health.Status}}' supabase_db_ai-sales-agent
supabase migration up --local
```

Require only 5432/tcp published to 127.0.0.1:54522. Stop the project if any binding is public. For the isolated suite create an empty intake_test database on the same instance and apply the same SQL with psql and ON_ERROR_STOP. As administrator provision a dedicated login inheriting intake_app using a private random password. Never use the admin credentials in the application. Keep the two connection URLs in ignored private configuration and forward with

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:55432:127.0.0.1:54522 "$HOST"
```

`make integration` opens this tunnel itself using INTAKE_SSH_HOST from private .env, or reuses one already open.

`supabase migration up` updates only the development database. Apply each new migration to `intake_test` first, from the checkout, with

```sh
ssh "$HOST" 'docker exec -i supabase_db_ai-sales-agent psql -U postgres -d intake_test -v ON_ERROR_STOP=1 --single-transaction' < supabase/migrations/NEW_MIGRATION.sql
```

Use the forwarded loopback port and different database names for DATABASE_URL and TEST_DATABASE_URL. Run the [validation guide](../specs/001-conversational-intake/quickstart.md). To verify persistence, record synthetic state, prompts, ordered messages and row counts privately, stop the app and tunnel, run `supabase stop` in DIR with backups enabled, then repeat startup, binding checks and forwarding. Never reset the database or remove volumes. Restart the app, compare both conversations and replay the original IDs. Expect identical results and no new rows.
