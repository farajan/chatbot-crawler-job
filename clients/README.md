# Client rules

One YAML file per client whose crawl needs exceptions. The crawl job's `user_id` picks the file; a client without
a file gets the defaults (every linked document, up to `MAX_DOCUMENTS`). The files are part of the Docker image,
so a change takes a new release. A file that cannot be read is logged and the crawl runs with the defaults;
`tests/test_client_loader.py` loads every file here, so a broken file fails the tests first.

The rules apply to linked documents only (PDF, Office, …), not to HTML pages.

Code: `app/client/` reads the files, `app/document/link_filter.py` applies the rules.

```yaml
user_ids:            # required; a client has a different user on staging and on production
  - 019d595a-...     # staging
  - 019d359b-...     # production

documents:
  max_documents: 2000          # instead of MAX_DOCUMENTS
  exclude_pages:               # documents linked only from these pages are skipped
    - "example.com/archive/*"
  recent_pages:                # on these pages, only documents from the last `years` years
    - pages:
        - "example.com/council/minutes*"
      years: 2
    - pages:
        - "example.com/water*"
      years: 2
      keep_undated: true       # a document without a year is kept (price lists); default: skipped (archives)
  exclude:                     # documents whose URL or link text matches are always skipped
    - "*/drawings/*"
    - "*výkres*"
  include:                     # documents whose URL or link text matches are always downloaded; wins over all
    - "*annual*report*"
```

## Patterns

- Shell-style wildcards (`*`, `?`, `[abc]`) matched against `host + path + ?query`, lowercased and URL-decoded,
  without `https://` and `www.`: `mestocernosice.cz/mesto/pruzkumy*`. A pattern that starts with the scheme or
  `www.` works too, they are stripped.
- `*` matches `/` too: `example.com/archive*` covers every page below `/archive`.
- `exclude` and `include` are matched against the document URL and against each text of its links (lowercased):
  a drawing is often `539139_2.2_HLV.pdf` linked as "Hlavní výkres".
- Page patterns are matched against the pages where the crawler found the link. A document linked from several
  pages is skipped only when every one of them excludes it.

## Recent pages

The year is read from the document's file name, its query values (`download.php?original=zapis_2026.pdf`) and the
texts of its links; numeric ids (`file=2031`) are not years. `years: 2` on 2026-12-22 keeps documents with 2025 or
later. A document without any year is skipped (in an archive of minutes, the year is what tells a current one
apart), unless the rule has `keep_undated: true` (price lists, rules: the undated one is the current one).

A global age rule does not work: valid regulations carry old years in their names (a decree 5/2005).

## What happens to stored documents

A document the rules leave out is not marked as seen, so a version stored by an earlier crawl goes stale like a
document that disappeared from the site: chatbot-api's stale cron marks its source as not fresh.

## Finding the rules

The log of a crawl says how many document links the rules skipped, and for which reason
(`client rules skipped … document links`). To pick the rules, group the found links by the page that links them
and look at what the big groups are: archives, other municipalities, drawings.
