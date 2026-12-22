# Which models build the deck — strongest, recommended mix, or the user's own pick

By default the strongest model does everything. At intake the user picks one of three
(`imprimatur next --set-models …`), and `imprimatur next` then prints the model with every role it
starts. Open this file only on a deck with the mix or an own pick.

| Choice | Command | What it does |
|---|---|---|
| strongest | `--set-models strongest` | every role on the session's model; the default, also when nobody answers |
| recommended mix | `--set-models mix` | the tiers below |
| own pick | `--set-models custom --model motion=middle --model simple-slides=top` | the user's model for each kind of work they name; the rest as recommended |

The last two apply only where the agent can start a role on a model of its own. Elsewhere they are
refused, and on the sequential runner every role runs in the one session as it always did. Tier names
are the engine's; the model behind each is in the agent's adapter (`adapters/<agent>/adapter.json` →
`tiers`). With the user, use the model names; `--model` takes either.

The session running the pipeline keeps the model set in the user's app. No choice here changes it, so
do not offer it as one: say that it should be the strongest.

## The recommended mix

| Tier | Roles | Slides |
|---|---|---|
| top | source extract, narrative, art direction, all motion, motion critic, blind critic | a custom drawing; a process that forks or has more than 7 parts; a slide whose visual the plan does not say |
| middle | design critic | charts, simple processes, rows and columns, several figures, more than 6 items, text the brief does not count, a text slide the art direction draws on |
| light | brand audit, exports | text only or one big number, counted, nothing drawn |

The slide's tier comes from the locked plan (`visual`, template), its brief's Structure, Visual and
Density lines, and its art-direction entry. Unsure means the higher tier. It is fixed when the design
step starts: what a designer logs later does not change it.

## The user's own pick

| Kind of work (`--model <this>=<model>`) | Covers | Recommended |
|---|---|---|
| `story` | source extract, narrative, art direction | top |
| `simple-slides` | the slides of the light tier above | light |
| `dense-slides` | the slides of the middle tier: charts, tables, simple processes, dense text | middle |
| `drawn-slides` | the slides of the top tier: custom drawings | top |
| `motion` | the motion director, first pass and fixes | top |
| `critics` | design, blind and motion critic | middle for the design critic, top for the other two |
| `audit-export` | brand audit, exports | light |

A command states the whole pick: a later one replaces it, so repeat the groups that stay. Follow the
pick even where you would advise against it. Advice to give once, not a block: keep the critics and
motion as recommended, because a weaker critic passes weaker slides. Other combinations than the
recommended one are not measured.

## Your part

- **Pass the model on every spawn**, as `next` prints it. A spawn without one runs on the session's
  model, and the choice silently does not apply.
- **Chunks** are split by model: neighbouring slides on one model may share a designer, slides on
  different models never do. Take the chunks `next` names.
- **A revision or review round is one fresh designer per model**, not one for the whole round: each
  gets the numbered items of its own slides. A round that touches one model is still one designer.
- **A slide that fails its fix round moves up one tier**, from a picked model too; one at the top has
  nowhere to go. The blind re-check moves its slides itself. For a finding of the design critic or the
  brand audit that is still open after the round, run
  `imprimatur models --up N --why "<what is still wrong>"`, then spawn the next designer on the tier
  `next` prints. The cap of two revision rounds stays.
- **A designer that cannot get its checks green** is let go after three refused stops (where the stop
  gate runs), and its failing slides move up; `next` names them. Spawn one fresh designer for each.
  Where no stop gate runs and a designer reports that it is stuck, use `--up`.

## What really ran

`imprimatur models` lists the kinds of work with their models (the user's marked), every slide's tier
with the reason, and what ran. Where the role-stop hook runs, each role's model goes on record beside
the tier it was due, and `next` prints `MISMATCH` when they differ. A mismatch means the spawn left
out the model, or a setting outside the pipeline forces one model on every role. Fix the next spawns;
do not redo finished work for it. Say in the hand-over that the choice did not fully apply.

## What the recommended mix saved

One run of a ten-slide motion deck cost $22.68 with the mix and $24.01 with every role on the top
tier: about 6 % less, and a gap that small could be chance. The mix itself saved about $1.50; the
other differences between the two runs nearly cancelled out. Three of the ten slides moved up a tier,
and the slides took two fix rounds instead of one; every slide passed. All motion ran on the top tier.
