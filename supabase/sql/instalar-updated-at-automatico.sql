-- Cada vez que se modifica una ficha, Supabase anota la hora en updated_at.
-- Administración usa esa hora para descargar solo las fichas que han cambiado.
-- Ejecutar UNA vez en el SQL Editor del proyecto V3 (pewfqucupmbkgamwvaic).
create or replace function public.xiclana_marcar_updated_at()
returns trigger language plpgsql set search_path = '' as $f$
begin
  new.updated_at := clock_timestamp();
  return new;
end;
$f$;
drop trigger if exists xiclana_updated_at on public.listings;
create trigger xiclana_updated_at before update on public.listings
  for each row execute function public.xiclana_marcar_updated_at();
create index if not exists listings_updated_at_idx on public.listings (updated_at);
select 'Listo: updated_at automático instalado' as resultado;
