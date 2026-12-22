do $$
begin
  if not exists (select from pg_roles where rolname = 'intake_app') then
    create role intake_app nologin;
  end if;
end $$;

create schema intake;
revoke all on schema intake from public, anon, authenticated, service_role;
grant usage on schema intake to intake_app;

create table intake.conversations (
  id uuid primary key,
  owner_key text not null check (btrim(owner_key) <> ''),
  data jsonb not null check ((data->>'id')::uuid = id and data->>'owner_key' = owner_key)
);
create table intake.turns (
  conversation_id uuid references intake.conversations,
  message_id text not null,
  turn_no bigint not null check (turn_no > 0),
  data jsonb not null,
  primary key (conversation_id, message_id),
  unique (conversation_id, turn_no)
);
create table intake.messages (
  conversation_id uuid,
  turn_no bigint,
  position smallint check (position in (0, 1)),
  data jsonb not null,
  primary key (conversation_id, turn_no, position),
  foreign key (conversation_id, turn_no) references intake.turns (conversation_id, turn_no)
);
create table intake.requests (
  conversation_id uuid,
  message_id text,
  data jsonb not null,
  resolved boolean not null default false,
  primary key (conversation_id, message_id),
  foreign key (conversation_id, message_id) references intake.turns
);
create unique index one_open_request on intake.requests (conversation_id) where not resolved;
create table intake.events (
  conversation_id uuid references intake.conversations,
  event_id text,
  boundary bigint not null check (boundary >= 0),
  data jsonb not null,
  primary key (conversation_id, event_id)
);
revoke all on all tables in schema intake from public, anon, authenticated, service_role;
grant select, insert on all tables in schema intake to intake_app;
grant update(data) on intake.conversations to intake_app;
grant update(resolved) on intake.requests to intake_app;
