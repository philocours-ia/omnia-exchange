drop policy if exists profiles_update_own on public.profiles;
grant update (membership_status, updated_at) on public.profiles to authenticated;
drop function if exists public.admin_set_membership_status(uuid,text);

alter table public.member_external_platforms
  drop constraint if exists member_external_platforms_platform_url_check;
alter table public.member_external_platforms
  add constraint member_external_platforms_platform_url_check
  check (
    char_length(trim(platform_url)) between 8 and 500
    and platform_url ~* '^https://[^[:space:]]+$'
    and platform_url !~* '^https://[^/?#]*@'
  );
