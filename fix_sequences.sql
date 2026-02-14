-- Fix workspaces sequence
SELECT setval('workspaces_id_seq', (SELECT COALESCE(MAX(id), 1) FROM workspaces));

-- Fix users sequence (preventive)
SELECT setval('users_id_seq', (SELECT COALESCE(MAX(id), 1) FROM users));

-- Fix profiles sequence (preventive)
SELECT setval('profiles_id_seq', (SELECT COALESCE(MAX(id), 1) FROM profiles));
