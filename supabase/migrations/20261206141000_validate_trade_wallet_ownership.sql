-- Ensure a trade request can only reference wallet addresses owned by that member.
create or replace function public.validate_member_trade_request_wallet_ownership()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $function$
begin
  if new.destination_wallet_address_id is not null
     and not exists (
       select 1 from public.member_wallet_addresses
        where id = new.destination_wallet_address_id
          and user_id = new.user_id
     ) then
    raise exception 'Adresse de réception non détenue par ce membre';
  end if;

  if new.source_wallet_address_id is not null
     and not exists (
       select 1 from public.member_wallet_addresses
        where id = new.source_wallet_address_id
          and user_id = new.user_id
     ) then
    raise exception 'Adresse de provenance non détenue par ce membre';
  end if;

  return new;
end;
$function$;

drop trigger if exists validate_trade_request_wallet_ownership
  on public.member_trade_requests;

create trigger validate_trade_request_wallet_ownership
before insert or update of user_id, destination_wallet_address_id, source_wallet_address_id
on public.member_trade_requests
for each row execute function public.validate_member_trade_request_wallet_ownership();

revoke all on function public.validate_member_trade_request_wallet_ownership() from public, anon, authenticated;
