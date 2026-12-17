WITH used_regions AS (
    SELECT pe.region_id
    FROM public.polls_entity pe
    JOIN public.polls_poll pp ON pe.poll_id = pp.id
    WHERE pe.id IN (SELECT entry_id FROM public.polls_pollprogress WHERE published != 0)
        AND pp.name != 'Polity'
    UNION
    SELECT b.region_id
    FROM public.polls_answer a
    JOIN public.polls_baseanswerset b ON a.base_answer_set_id = b.id
    JOIN public.polls_answerset s ON s.baseanswerset_ptr_id = b.id
    JOIN public.polls_poll p ON b.poll_id = p.id
    WHERE s.published IS TRUE
        AND p.name != 'Polity'
        AND b.history_parent_id IS NULL
)
SELECT distinct
	grgr.id AS region_id,
       grgr.name AS region_name,
       grgr.description as region_description,
       ST_AsText(grgr.geom) AS gis_region,
       grgr.completed as completed,
       grgrt.region_tag_id,
       grgt.region_tag_name,
       grgt.parent_tag_id,
       grgt."path"
FROM public.gis_regions_gis_region grgr
left join
	(select region_id, gis_tag_id as region_tag_id from public.gis_regions_gis_region_tags) grgrt
	on grgr.id = grgrt.region_id
left join
	(select id as region_tag_id, name as region_tag_name, parent_tag_id, "path" from public.gis_regions_gis_tag) grgt
	on grgrt.region_tag_id = grgt.region_tag_id
WHERE grgr.id IN (SELECT region_id FROM used_regions)
ORDER BY id;