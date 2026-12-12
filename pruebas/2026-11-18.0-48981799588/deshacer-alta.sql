-- Deshace alta.sql (Overture 2026-11-18.0, preparado el 2026-12-12): borra solo esas fichas nuevas.
set local xiclana.saltar_vigilancia = 'si';
delete from listings where id in ('overture:dcd67506-cf8a-427b-9dea-a0a8bd52e087', 'overture:34f4cd8f-4a01-43ca-90ab-5308a823a667', 'overture:1079cba7-0b6a-4ad3-95db-d0f47d721448', 'overture:cb1e2e05-1d7b-434c-87f5-8559a23379c2')
  and data->>'fuente_estado' like 'Alta desde Overture Maps el 2026-12-12%';

-- Comprobación: debe salir 0
select count(*) from listings where id in ('overture:dcd67506-cf8a-427b-9dea-a0a8bd52e087', 'overture:34f4cd8f-4a01-43ca-90ab-5308a823a667', 'overture:1079cba7-0b6a-4ad3-95db-d0f47d721448', 'overture:cb1e2e05-1d7b-434c-87f5-8559a23379c2');
