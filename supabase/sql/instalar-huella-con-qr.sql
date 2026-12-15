-- Código QR en las fichas (14-dic-2026): la «huella» del catálogo incluye ahora los
-- campos q (imagen del QR) y qe (enlace del QR), además de l (logotipo).
-- Así, cuando una ficha recibe o pierde su QR, los navegadores que guardan copia
-- del catálogo lo notan y la vuelven a descargar.
-- Ejecutar UNA vez en el SQL Editor del proyecto V3 (pewfqucupmbkgamwvaic).
-- Solo cambia esta función de lectura; no toca ninguna ficha.
-- Sustituye a instalar-huella-con-logo.sql (ya incluye el logotipo).
-- Para deshacer: deshacer-huella-con-qr.sql
create or replace function public.xiclana_huella_catalogo()
returns text
language sql
stable
security invoker
set search_path = ''
as $function$
  select md5(coalesce(string_agg(
    l.id || '|' || coalesce(l.verified_at::text, '') || '|' ||
    (select coalesce(jsonb_object_agg(k, l.data->k), '{}'::jsonb)::text
       from unnest(array['n','t','c','a','p','e','w','h','r','d','s','f','m','l','q','qe','lat','lon',
                         'contactos_alternativos','estado_verificacion','_xiclana_deleted']) k
      where l.data ? k),
    E'\n' order by l.id), ''))
  from public.listings l
  where l.is_published and not l.is_deleted;
$function$;

revoke all on function public.xiclana_huella_catalogo() from public;
grant execute on function public.xiclana_huella_catalogo() to anon, authenticated;
