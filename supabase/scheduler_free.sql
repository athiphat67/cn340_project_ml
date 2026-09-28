-- Prediction-only free schedule while the Oanor feed is returning HTTP 429.
-- Apply after enabling pg_cron, pg_net, and Vault and storing the existing
-- Vercel FETCH_ENDPOINT_SECRET in Vault as cn340_fetch_endpoint_secret.
-- The command stores only a Vault lookup, never the credential itself.

do $guard$
begin
    if not exists (
        select 1 from vault.decrypted_secrets
        where name = 'cn340_fetch_endpoint_secret'
          and length(decrypted_secret) > 0
    ) then
        raise exception 'Missing cn340_fetch_endpoint_secret in Supabase Vault';
    end if;
end;
$guard$;

select cron.schedule(
    'cn340-predictions',
    '* 8,10 * * mon-fri', -- UTC: 15:00-15:59 and 17:00-17:59 Asia/Bangkok
    $job$
    select net.http_post(
        url := 'https://cn340-project-ml-git-feature-data-live-fetcher-richgithub.vercel.app/api/predict',
        headers := jsonb_build_object(
            'Content-Type', 'application/json',
            'X-Fetch-Secret', (
                select decrypted_secret
                from vault.decrypted_secrets
                where name = 'cn340_fetch_endpoint_secret'
            )
        ),
        body := '{}'::jsonb,
        timeout_milliseconds := 30000
    ) as request_id
    where (
        (now() at time zone 'Asia/Bangkok')::time >= time '15:46'
        and (now() at time zone 'Asia/Bangkok')::time < time '16:00'
    ) or (
        (now() at time zone 'Asia/Bangkok')::time >= time '17:00'
        and (now() at time zone 'Asia/Bangkok')::time < time '17:10'
    );
    $job$
);
