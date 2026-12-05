create or replace function public.admin_set_membership_status(p_user_id uuid,p_status text)
returns table(member_id uuid,membership_status text)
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
