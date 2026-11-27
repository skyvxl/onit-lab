-- name: GetMessages :many
SELECT *
FROM messages
ORDER BY id DESC;

-- name: SearchMessages :many
SELECT text
FROM messages
WHERE strpos(lower(text), lower(sqlc.arg('term')::text)) > 0
ORDER BY id DESC
LIMIT 50;

-- name: CreateMessage :exec
INSERT INTO messages (
    text
)
VALUES (
    sqlc.arg('text')
);
