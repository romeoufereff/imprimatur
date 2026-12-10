# Provenance — ACME Deck System

**Authored, not extracted.** No brand artefact was probed; every token below is a design decision made by whoever wrote this pack. Treat it as a starting point to be replaced by a real brand, not as a record of one.

| token | hex |
|---|---|
| `acme-primary` | #416180 |
| `acme-primary-mid` | #597ea3 |
| `acme-accent` | #749dc4 |
| `acme-deep` | #1d2d3d |
| `acme-support-1` | #5d5d60 |
| `acme-support-2` | #98989b |
| `acme-ink` | #1d1f20 |
| `acme-body` | #424244 |
| `acme-muted` | #5d5d60 |
| `acme-muted-soft` | #7a7a7d |
| `acme-rule` | #d4d4d7 |
| `acme-tint` | #f5f5f8 |
| `acme-surface` | #e9e9ea |
| `acme-white` | #ffffff |

Dropped as noise during probing: 0 colour cluster(s).

## Probe notes

- Pack was authored, not extracted. Every value here is a design decision, so the usual question 'is this really the brand's?' is answered by whoever wrote it, not by a source file.
- `templateRoles` (added 2026-12-08) is authored too: cover `01-cover`; breathers are the big-idea, section-break, pull-quote and big-stat shapes (`03-divider`, `04-statement`, `05-big-number`, `22-quote`, `27-filled-divider`, `28-thesis-spotlight`, `29-edge-blur`); closing `25-close`. Without it plan_check.py guessed breathers from filenames, and in a live run an agent edited this pack to add the list.
