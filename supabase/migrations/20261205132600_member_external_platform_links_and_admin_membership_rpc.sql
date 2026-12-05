create table if not exists public.member_external_platforms (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  platform_name text not null check (char_length(trim(platform_name)) between 1 and 80),
  platform_url text not null check (
    char_length(trim(platform_url)) between 8 and 500
    and platform_url ~* '^https://[^[:space:]]+$'
  ),
  label text null check (label is null or char_length(label) <= 100),
  created_at timestamptz not null default now()
);

alter table public.member_external_platforms enable row level security;
revoke all on table public.member_external_platforms from anon, authenticated;
grant select, insert, delete on table public.member_external_platforms to authenticated;

create policy external_platforms_select_own on public.member_external_platforms
  for select to authenticated using (user_id = (select auth.uid()));
create policy external_platforms_insert_own on public.member_external_platforms
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy external_platforms_delete_own on public.member_external_platforms
  for delete to authenticated using (user_id = (select auth.uid()));

create or replace function public.admin_set_membership_status(p_user_id uuid, p_status text)
returns table(member_id uuid, membership_status text)
language plpgsql security definer set search_path = pg_catalog
as $function$
begin
  if not private.is_omnia_admin() then
    raise exception 'Accès réservé à l’administrateur OMNIA';
  end if;
  if p_status is null or p_status not in ('inactive','active','suspended') then
    raise exception 'Statut d’adhésion invalide';
  end if;
  return query
    update public.profiles p
       set membership_status = p_status,
           updated_at = pg_catalog.now()
     where p.id = p_user_id and p.role = 'client'
    returning p.id,p.membership_status;
  if not found then
    raise exception 'Compte Client introuvable';
  end if;
end;
$function$;
revoke all on function public.admin_set_membership_status(uuid,text) from public,anon;
grant execute on function public.admin_set_membership_status(uuid,text) to authenticated;
