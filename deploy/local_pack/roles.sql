-- Same roles as the developer database. The password is for the compose-internal
-- network only: the database and PostgREST ports are never published.
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create role authenticator login noinherit password 'cn340-local-pack';
grant service_role to authenticator;
