-- Deshace completar.sql (Overture 2026-11-18.0, 2026-12-12): vacía los campos rellenados y quita la nota.
update listings l set
  data = (l.data || x.reset) || jsonb_build_object('fuentes_datos', x.rest),
  updated_at = now()
from (
  select id,
    (select coalesce(jsonb_object_agg(c, to_jsonb(''::text)), '{}'::jsonb)
       from jsonb_array_elements(data->'fuentes_datos') e, jsonb_array_elements_text(e->'campos') c
      where e->>'fuente'='Overture Maps' and e->>'version'='2026-11-18.0' and e->>'fecha'='2026-12-12') reset,
    (select coalesce(jsonb_agg(e), '[]'::jsonb)
       from jsonb_array_elements(data->'fuentes_datos') e
      where not (e->>'fuente'='Overture Maps' and e->>'version'='2026-11-18.0' and e->>'fecha'='2026-12-12')) rest
  from listings
  where data->'fuentes_datos' @> '[{"fuente":"Overture Maps","version":"2026-11-18.0","fecha":"2026-12-12"}]'
    and not (id like 'overture:%' and data->>'fuente_estado' like 'Alta desde Overture Maps el 2026-12-12%')
) x
where l.id=x.id;

-- Comprobación: debe salir 0 (sin contar las altas de este mes)
select count(*) from listings where data->'fuentes_datos' @> '[{"fuente":"Overture Maps","version":"2026-11-18.0","fecha":"2026-12-12"}]'
  and not (id like 'overture:%' and data->>'fuente_estado' like 'Alta desde Overture Maps el 2026-12-12%');
