SELECT
    petg.entry_id AS entry_id,
    pet.name AS entry_tag,
    petg.entrytag_id AS entrytag_id,
    pet.parent_tag_id AS parent_tag_id,
    pet.level AS level,
    pet."path" as path,
    pet.approved as approved
FROM
    polls_entity_tags petg
JOIN
    polls_entitytag pet ON petg.entrytag_id = pet.id
WHERE
    petg.entry_id IN (
        SELECT pe.id
        FROM public.polls_entity pe
        JOIN public.polls_poll pp ON pe.poll_id = pp.id
        WHERE pe.id IN (SELECT entry_id FROM public.polls_pollprogress WHERE published != 0)
            AND pp.name != 'Polity'
    )
ORDER BY
    petg.entry_id;
