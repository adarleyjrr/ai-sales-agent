-- Keep the existing column-level grant. Only the resolution flag is writable.
create function intake.sync_request_resolution() returns trigger
language plpgsql set search_path = pg_catalog as $$
begin
  new.data := jsonb_set(new.data, '{resolution_state}',
    to_jsonb(case when new.resolved then 'resolved'::text else 'open'::text end));
  return new;
end
$$;

create trigger sync_request_resolution before insert or update of resolved on intake.requests
for each row execute function intake.sync_request_resolution();

update intake.requests set resolved = resolved
where data->>'resolution_state' is distinct from
  case when resolved then 'resolved' else 'open' end;

alter table intake.requests add constraint request_resolution_matches
check ((data->>'resolution_state') is not distinct from
  case when resolved then 'resolved' else 'open' end);
