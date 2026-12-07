# Live engine release candidate

This branch captures the production source observed on 2026-12-07. It is not yet certified for installation. `deploy/live-schema.sql` is a schema-only snapshot of 106 tables, with production sequence counters removed. No patient rows, login credentials, browser sessions, private configuration, or backup archives are included. Historical transfer runs must not be seeded. The installer and isolated installation tests must be completed before merging into main.
