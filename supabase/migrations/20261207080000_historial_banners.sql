-- Historial de anuncios publicados y subida de logotipos desde Administración.
-- 1) Cada vez que un espacio publicitario se publica (estado «Activo») o se
--    cambia su contenido estando activo, se guarda una copia en
--    advertising_history. Así se pueden volver a publicar más adelante.
-- 2) Carpeta pública «anuncios» en Supabase Storage para subir logotipos
--    desde Administración (dentro del plan gratuito: 1 GB).

create table if not exists public.advertising_history (
  id bigint generated always as identity primary key,
  slot_id smallint not null,
  listing_id text,
  listing_name text not null default '',
  phone text not null default '',
  location text not null default '',
  promotion text not null default '',
  hook_text text not null default '',
  image_url text not null default '',
  target_url text not null default '',
  starts_at date,
  ends_at date,
  published_at timestamptz not null default now(),
  published_by uuid
);

comment on table public.advertising_history is
  'Copia de cada anuncio publicado en los espacios 1-3, para poder volver a publicarlo desde Administración.';

create index if not exists advertising_history_slot_idx on public.advertising_history (slot_id, published_at desc);

alter table public.advertising_history enable row level security;
revoke all on table public.advertising_history from anon, authenticated;
grant select, delete on table public.advertising_history to authenticated;

drop policy if exists "Xiclana admin can read advertising history" on public.advertising_history;
create policy "Xiclana admin can read advertising history"
on public.advertising_history for select to authenticated
using ((select auth.uid()) = '2ebd10a1-fbae-454b-a12b-e1692f1eed17'::uuid);

drop policy if exists "Xiclana admin can delete advertising history" on public.advertising_history;
create policy "Xiclana admin can delete advertising history"
on public.advertising_history for delete to authenticated
using ((select auth.uid()) = '2ebd10a1-fbae-454b-a12b-e1692f1eed17'::uuid);

-- Guarda la copia automáticamente (la función se ejecuta con permisos propios).
create or replace function public.guardar_historial_anuncio()
returns trigger
language plpgsql
security definer
set search_path = ''
as $function$
declare
  ultimo public.advertising_history%rowtype;
begin
  if new.status <> 'active' or coalesce(new.listing_name, '') = '' then
    return new;
  end if;

  select * into ultimo
  from public.advertising_history h
  where h.slot_id = new.slot_id
  order by h.published_at desc, h.id desc
  limit 1;

  if found
     and ultimo.listing_name = new.listing_name
     and ultimo.hook_text = new.hook_text
     and ultimo.promotion = new.promotion
     and ultimo.image_url = new.image_url
     and ultimo.target_url = new.target_url
     and ultimo.phone = new.phone
     and ultimo.location = new.location
     and ultimo.starts_at is not distinct from new.starts_at
     and ultimo.ends_at is not distinct from new.ends_at then
    return new;
  end if;

  insert into public.advertising_history
    (slot_id, listing_id, listing_name, phone, location, promotion, hook_text,
     image_url, target_url, starts_at, ends_at, published_by)
  values
    (new.slot_id, new.listing_id, new.listing_name, new.phone, new.location, new.promotion,
     new.hook_text, new.image_url, new.target_url, new.starts_at, new.ends_at, new.updated_by);
  return new;
end;
$function$;

revoke all on function public.guardar_historial_anuncio() from public, anon, authenticated;

drop trigger if exists advertising_slots_historial on public.advertising_slots;
create trigger advertising_slots_historial
after insert or update on public.advertising_slots
for each row execute function public.guardar_historial_anuncio();

-- Los anuncios que ya están publicados entran en el historial desde hoy.
insert into public.advertising_history
  (slot_id, listing_id, listing_name, phone, location, promotion, hook_text,
   image_url, target_url, starts_at, ends_at, published_at, published_by)
select s.slot_id, s.listing_id, s.listing_name, s.phone, s.location, s.promotion, s.hook_text,
       s.image_url, s.target_url, s.starts_at, s.ends_at, s.updated_at, s.updated_by
from public.advertising_slots s
where s.status = 'active' and s.listing_name <> ''
  and not exists (select 1 from public.advertising_history h where h.slot_id = s.slot_id);

-- Carpeta pública para los logotipos de los anunciantes (máx. 2 MB por imagen).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('anuncios', 'anuncios', true, 2097152, array['image/png', 'image/webp', 'image/jpeg', 'image/svg+xml'])
on conflict (id) do update set public = true, file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "Xiclana admin can upload ad images" on storage.objects;
create policy "Xiclana admin can upload ad images"
on storage.objects for insert to authenticated
with check (bucket_id = 'anuncios' and (select auth.uid()) = '2ebd10a1-fbae-454b-a12b-e1692f1eed17'::uuid);

drop policy if exists "Xiclana admin can manage ad images" on storage.objects;
create policy "Xiclana admin can manage ad images"
on storage.objects for select to authenticated
using (bucket_id = 'anuncios' and (select auth.uid()) = '2ebd10a1-fbae-454b-a12b-e1692f1eed17'::uuid);

drop policy if exists "Xiclana admin can delete ad images" on storage.objects;
create policy "Xiclana admin can delete ad images"
on storage.objects for delete to authenticated
using (bucket_id = 'anuncios' and (select auth.uid()) = '2ebd10a1-fbae-454b-a12b-e1692f1eed17'::uuid);
