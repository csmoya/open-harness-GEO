# Measuring publication and citation outcomes

Every example runs offline. Keep exports out of version control. The bundled observations refer to fictional Acme Notes.

## Which page received the citation?

```bash
python3 -m geo_harness panel summary example/panel-sample.csv --config example/geo.json
python3 -m geo_harness panel urls example/panel-sample.csv --site example/site
```

Set `expected_page` on an entry in `panel.prompts` or `panel.brand_prompts` to a site path.
For prompt 3 the sample records 12 answers across dates and engines. Five link to the site, all
to a Markdown export guide. None link to the intended encryption guide. R9 flags a snippet
restriction on that guide. Investigate it and repeat the panel before drawing conclusions.

The summary groups by date, engine and variant. Blank values are unobserved. Each rate uses
its own denominator. Wilson intervals describe the recorded rows under independence assumptions.
Repeated answers for a prompt may be correlated. The 30-day reminder is a project convention.

The URL report adds prompt ID and requires a distinct repetition per group. Supply full URLs in
`sources`, separated by semicolons. Each exact URL counts once per answer, preserving case,
query strings and fragments. The report counts answers with recorded sources and those linking
to the site separately. Missing source lists provide no evidence about the destination.
`own_domains` adds aliases for counting domain links. Expected pages use the configured site's
host and normalized static path, ignoring query and fragment. URLs differentiated by query
parameters need separate manual review. With `--site`, the report includes local indexability
and page-specific R9, R10 and R14 findings. A missing target or a disabled check cannot establish
that an engine can access the page.

In addition to the template, the panel accepts Spanish headers `fecha,motor,prompt_id,variante,
repeticion,prompt,menciona,cita,marcas,fuentes,exactitud,notas`. Use ISO dates and 1, 0 or a blank.
For brand prompts use variant `brand` or `marca`, optionally with a language suffix like `marca-es`.

## Import one export at a time

```bash
python3 -m geo_harness metrics pages example/search-export.csv
python3 -m geo_harness metrics daily example/search-daily.csv
python3 -m geo_harness metrics bing-ai example/bing-ai.csv
```

Use comma-separated UTF-8 CSVs with headers. Output is JSON. Dates use YYYY-MM-DD or US month/day/year
with an optional 12-hour timestamp. Counts are integers without thousands separators.

| Mode | Required columns | Meaning |
|---|---|---|
| pages | Page or Top pages, Clicks, Impressions | One row per URL, original keys retained |
| daily | Date, Clicks, Impressions | Property totals for observed dates only |
| bing-ai | Date, Citations, Cited Pages | Total citations and mean of daily cited page counts |

Search exports also accept CTR, Avg. CTR and Position. Spanish headers include Páginas principales,
Clics, Impresiones, Posición and Fecha. Page exports without position work with refresh commands.
Duplicate keys fail, including local normalized paths in refresh inputs. Keep dimensions separate.
Missing rows in either refresh window prevent comparison. Report dates, filters and search surfaces
alongside the file. The CSV alone may omit them. Google AI features overlap the general search
report. Adding them double counts. Bing daily cited pages cannot identify unique URLs across dates.

## Compare publication weeks

```bash
python3 -m geo_harness cohorts example/cohorts.csv --as-of 2026-12-16
```

One row per published URL, grouped by Monday of publication week, language and experiment group.
Keep cohorts separate by source and market. Use the actual publication date. Enter `indexed_d14`
as 1 or 0 from the day-14 observation. Enter impressions and citations for the first 28 days
(publication day through day 27 inclusive) only when measured for that specific page. Do not
derive per-page observations from site-wide reports. A blank is unknown. A zero is a measured absence.

Each measure reports eligible pages old enough at the cutoff, observed pages with data, positive
pages and their fraction among observed pages. A null rate indicates no observations. Reconcile
missing measurements before comparing groups. A first impression is not an indexing timestamp.
