-- Private proof images attached to each member's external crypto address.
alter table public.member_wallet_addresses
  add column if not exists screenshot_path text,
  add column if not exists purpose text not null default 'both'
    check (purpose in ('source','receive','both'));

alter table public.member_trade_requests
  add column if not exists source_wallet_address_id uuid
    references public.member_wallet_addresses(id) on delete set null;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'member-wallet-proofs',
  'member-wallet-proofs',
  false,
  5242880,
  array['image/png','image/jpeg','image/webp']
)
on conflict (id) do update
set public = false,
    file_size_limit = 5242880,
    allowed_mime_types = array['image/png','image/jpeg','image/webp'];

drop policy if exists member_wallet_proofs_insert_own on storage.objects;
create policy member_wallet_proofs_insert_own
on storage.objects for insert to authenticated
with check (
  bucket_id = 'member-wallet-proofs'
  and (storage.foldername(name))[1] = (select auth.uid())::text
);

drop policy if exists member_wallet_proofs_select_owner_or_admin on storage.objects;
create policy member_wallet_proofs_select_owner_or_admin
on storage.objects for select to authenticated
using (
  bucket_id = 'member-wallet-proofs'
  and (
    (storage.foldername(name))[1] = (select auth.uid())::text
    or (select private.is_omnia_admin())
  )
);

drop policy if exists member_wallet_proofs_delete_own on storage.objects;
create policy member_wallet_proofs_delete_own
on storage.objects for delete to authenticated
using (
  bucket_id = 'member-wallet-proofs'
  and (storage.foldername(name))[1] = (select auth.uid())::text
);
