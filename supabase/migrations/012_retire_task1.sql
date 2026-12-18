-- DRAFT ONLY: repository proposal; do not apply without a separate database approval.
-- Retire Task 1 prediction and audit writes while preserving every historical row,
-- shared market-data table, and Task 2/3 record.

begin;

do $$
begin
    if not exists (
        select 1
        from pg_constraint
        where conrelid = 'public.predictions'::regclass
          and conname = 'predictions_active_task_check'
    ) then
        -- NOT VALID preserves existing Task 1 records while enforcing the rule
        -- on every newly inserted or updated prediction row.
        alter table public.predictions
            add constraint predictions_active_task_check
            check (task in ('task2', 'task3')) not valid;
    end if;
end
$$;

do $$
begin
    if not exists (
        select 1
        from pg_constraint
        where conrelid = 'public.daily_outcomes'::regclass
          and conname = 'daily_outcomes_retired_task1_label_check'
    ) then
        -- Keep any historical labels but require new/updated outcomes to omit Task 1 labels.
        alter table public.daily_outcomes
            add constraint daily_outcomes_retired_task1_label_check
            check (task1_label is null) not valid;
    end if;
end
$$;

create or replace function public.reject_retired_task1_audit_write()
returns trigger
language plpgsql
set search_path = public
as $$
declare
    parent_task text;
begin
    select task
      into parent_task
      from public.predictions
     where prediction_id = new.prediction_id;

    if parent_task is null then
        raise exception 'prediction audit requires an existing prediction';
    end if;

    if parent_task not in ('task2', 'task3') then
        raise exception 'audit writes are disabled for retired task %', parent_task;
    end if;

    return new;
end;
$$;

drop trigger if exists prediction_audit_active_task_write
    on public.prediction_audit;
create trigger prediction_audit_active_task_write
    before insert or update on public.prediction_audit
    for each row execute function public.reject_retired_task1_audit_write();

comment on constraint predictions_active_task_check on public.predictions is
    'Draft retirement guard: new predictions are limited to Task 2 and Task 3; historical rows are retained.';
comment on function public.reject_retired_task1_audit_write() is
    'Draft retirement guard: prevents audit writes for retired Task 1 predictions; existing audits are retained.';

comment on constraint daily_outcomes_retired_task1_label_check on public.daily_outcomes is
    'Draft retirement guard: new daily outcomes cannot write Task 1 labels; existing labels are retained.';

commit;
