# Crawl dokumentů (PDF) odkazovaných z webu – zadání a analýza

> Stav k 2026-10-17. Dokument je předávka pro implementaci v tomto repu (`chatbot-crawler-job`) a malou úpravu
> v `chatbot-api` (Kotlin/Spring Boot, `/Users/janfara/IdeaProjects/chatbot-api-3/chatbot-api`).

## 0. Rozhodnutí

| # | Otázka | Rozhodnutí |
|---|---|---|
| 1 | Stahování PDF: crawl4ai 0.9.5 `PDFContentScrapingStrategy`, nebo vlastní? | **Vlastní downloader** (`httpx` + `pypdf`). crawl4ai zůstává na 0.8.0, upgrade je samostatný úkol. |
| 2 | Změna jen v crawleru? | **Ne, i malá pojistka v API** (`CleanCrawlPageService`, sekce 6). |
| 3 | Jaká URL se ukládá u dokumentu? | **Původní URL** (bez fragmentu). Deduplikace a párování mezi běhy podle `normalize_url` (sekce 4.4). |
| 4 | Nerekurzivní job (`MAX_PAGES=1`)? | **Dokumenty se nestahují.** |
| 5 | Limity (4.3)? | Defaulty v kódu stačí, do ConfigMapy se nepřidávají. |
| 6 | Testy? | **Žádné** automatické testy (ani pytest, ani IT v API). Ověření ručně (sekce 8). |

## 1. Cíl

Crawler job dnes ukládá do tabulky `crawl_page` jen HTML stránky. Cílem je, aby **stahoval i dokumenty, na které
stránky webu odkazují** (`<a href="…/cenik.pdf">`), vytáhl z nich text a uložil je do `crawl_page` jako další
záznamy. Navazující zpracování v API (cleaning, `source_url`, embeddingy) s nimi pak pracuje stejně jako se stránkami.

- **Rozsah v1: jen PDF.** DOCX/XLSX/PPTX později, viz sekce 9.
- **DB migrace nejsou potřeba.** Všechny potřebné sloupce v `crawl_page` už existují.

## 2. Jak to funguje dnes

### 2.1 Spuštění z API

- `chatbot-api`: `CallCrawlMsService` → `K8sCrawlerJobConnector` vytvoří K8s Job s tímto image. Env proměnné:
  - `CRAWL_JOB_ID`
  - `MAX_DEPTH`: 5, nebo 1 když není `recursively`
  - `MAX_PAGES`: 4000, nebo 1 když není `recursively`
  - `DB_PASSWORD` a další z ConfigMapy `chatbot-crawler-job-config`
- Prostředky podu: 8Gi RAM a 4 CPU. `backoffLimit(0)`, tedy žádné opakování.
  `activeDeadlineSeconds: 28800` (8 h).
- **Pozor:** API hlídá jen joby zaseknuté v `PENDING` (`ProcessStuckPendingCrawlJobsCommandHandler`). Když K8s pod
  zabije kvůli deadline, job zůstane navždy v `CRAWLING`. Průchod 2 proto musí mít vlastní časový rozpočet (4.3).
- Refresh (`RefreshCrawlJobService`) přepne **stejný** `crawl_job` zpět na `PENDING` a spustí job znovu, takže
  záznamy v `crawl_page` se mezi běhy párují v rámci jednoho `crawl_job_id`.

### 2.2 Tento job (crawl4ai 0.8.0 + Playwright Chromium)

- `app/main.py` → `CrawlerService.crawl_site()` (`app/service/crawler_service.py`)
- Načte `crawl_job` ve stavu `PENDING` a přepne ho na `CRAWLING`.
- `BFSDeepCrawlStrategy` s filter chainem (`_build_filter_chain`):
  1. `DomainFilter`: jen host seedu a jeho varianta s/bez `www.`
  2. `SkipFilter(should_skip_url)`: `should_skip_url` z `app/service/url_utils.py` vyřadí login, search, feed, print a podobně;
     `SkipFilter(client.skip_page)` vyřadí stránky, které klient z `app/clients/` crawlovat nechce
  3. `URLPatternFilter([BLOCKED_ASSET_REGEX], reverse=True)` blokuje obrázky, video, audio, archivy **a dokumenty**
     (`pdf, doc, docx, …`). **Kvůli tomu se dnes dokumenty vůbec nedostanou do fronty.**
- `CrawlerRunConfig`: `stream=True`, `check_robots_txt=True`, `user_agent="ChattyHubBot/1.0 …"`,
  `exclude_external_links=False`, `DefaultMarkdownGenerator` s `PruningContentFilter`.
- `process_result`:
  - `is_root` je `True` pro **první** streamovaný výsledek.
  - `hash_content` = SHA-256 normalizovaného HTML (bez `<script>`/`<style>`).
  - `markdown_content` = `raw_markdown`, `content_summary` = `fit_markdown`.
- `CrawlPageService.process` (`app/service/crawl_page_service.py`):
  - prázdný markdown přeskočí, aplikuje `should_skip_url`
  - `normalize_url` **převede celou URL na malá písmena, dekóduje ji (`unquote`)**, vynutí https, odstraní `www.`
    a parametry jako `token`, `t`, `ver`, `sort` atd.
  - pokud záznam neexistuje a stejný hash už v jobu je, přeskočí ho jako duplikát; jinak INSERT
  - pokud existuje a hash je stejný, `mark_as_seen` (aktualizuje `last_seen_at`); jinak `update`
- Na konci `CRAWLED`. Při výjimce `CRAWLING_FAILED` a exit 1.

### 2.3 Schéma `crawl_page` (migrace v `chatbot-api`: V48, V61, V68)

| sloupec | typ | pozn. |
|---|---|---|
| `id` | UUID | uuid7 |
| `crawl_job_id` | UUID | FK |
| `url` | TEXT | dnes normalizovaná URL; **žádný unikátní index**, API podle ní nic nehledá |
| `is_root` | BOOLEAN | unikátní index `(is_root, crawl_job_id) WHERE is_root` → v jobu smí být jen jeden root |
| `html_content` | TEXT NOT NULL | |
| `markdown_content` | TEXT NOT NULL | |
| `content_summary` | TEXT NULL | |
| `hash_content` | TEXT NOT NULL | |
| `cleaned_markdown_content` | TEXT NULL | zapisuje API (HtmlCleaner) |
| `hash_content_at_cleaning` | TEXT NULL | zapisuje API; `hash_content`, ze kterého cleaned vznikl |
| `version`, `first_seen_at`, `last_seen_at`, `last_changed_at`, `created_at`, `updated_at` | | |

Job dnes `cleaned_markdown_content` ani `hash_content_at_cleaning` nezapisuje a jeho UPDATE je nemění.

### 2.4 Zpracování v API po `CRAWLED` (crony)

1. **`CRAWLED → HTML_CLEANING → HTML_CLEANED`**: `CleanCrawlPageService.clean(crawlPageId)`:
   - `cleaned_markdown_content != null && hash_content_at_cleaning == hash_content` → **přeskočí**
     (`CrawlPageCleaningView.isCleanedForCurrentContent`).
   - `markdown_content` začíná `"Crawl4AI Error:"` → uloží ho jako cleaned.
   - Jinak pošle `html_content` do HtmlCleaneru; při selhání (3 pokusy) použije `markdown_content`.
2. **`HTML_CLEANED → PROCESSING → DONE`** (`ProcessCrawledCrawlJobService`):
   - Root nad limitem obsahu → `CONTENT_SIZE_EXCEEDED`; chybějící root → `NO_CONTENT`.
   - Ne-root stránky se zpracují **podle `created_at`**. Dokumenty se vloží po HTML stránkách, takže kvótu
     velikosti obsahu uživatele spotřebují až po nich.
   - `content = cleanedMarkdownContent ?: markdownContent`; chybové a nadlimitní se přeskočí.
   - Nový `source_url`: `url = crawl_page.url`, `content_summary` (oříznutý na 8000 tokenů) + **embedding summary**,
     `content_hash`. Existující: `markFresh()` a `RefreshSourceUrlService` (mění jen content, **summary ne**).
3. **RAG** (`ChatRagModeLlm`) hledá dvěma cestami: podle embeddingů chunků a podle
   `source_url.content_summary_embedding` (dotaz má `content_summary_embedding IS NOT NULL`). **Dokument bez
   summary by byl dohledatelný jen přes chunky.**
4. **Stale:** `crawl_page` s `last_seen_at` starším než refresh interval → `source_url.fresh = false`.

## 3. Proč ne crawl4ai pro PDF

- **Chromium v Playwrightu PDF nestáhne, ale otevře ve vlastním prohlížeči PDF.** Ověřeno s 0.8.0 na
  `https://pdfobject.com/pdf/sample.pdf`: `success=True`, HTML = `<embed type="application/pdf">`, markdown prázdný.
- `BrowserConfig(accept_downloads=True)` zachytí jen downloady s `Content-Disposition: attachment`, handler běží
  přes `asyncio.create_task` a crawler na něj nečeká (race).
- `BFSDeepCrawlStrategy` klonuje **jednu** `CrawlerRunConfig`; `PDFCrawlerStrategy` je strategie celé instance
  `AsyncWebCrawler`. Míchat stránky a PDF v jednom deep crawlu nejde v žádné verzi.
- `PDFContentScrapingStrategy` (0.9.3+) je tenká vrstva nad `requests` + `pypdf`, vyžaduje upgrade 0.8.0 → 0.9.5
  (riziko pro BFS), neznámý User-Agent a nepozná typ podle `Content-Type`.
- **Rozhodnutí:** vlastní downloader. Z crawl4ai 0.8.0 se použije jen `crawl4ai.utils.RobotsParser`
  (`await RobotsParser().can_fetch(url, user_agent)`, cache v SQLite pod `~/.crawl4ai/robots`).
- Upgrade crawl4ai kvůli security fixům (SSRF opravy v 0.8.8–0.9.5) je samostatný úkol mimo tento plán.

## 4. Navržené řešení: dva průchody v jednom běhu jobu

### 4.1 Průchod 1: BFS stránek + sběr odkazů

- Logika crawlu beze změny. `BLOCKED_ASSET_REGEX` **zůstává**, BFS dokumenty procházet nemá.
- **Pokud `settings.max_pages <= 1`, odkazy se nesbírají a průchod 2 se neprovede** (nerekurzivní job).
- V `process_result` z `result.links["internal"]` posbírat odkazy na dokumenty:
  - `link["href"]` je absolutní URL.
  - Detekce podle přípony `.pdf` v cestě (case-insensitive), nebo v hodnotě query parametru
    (`download.php?file=cenik.pdf`).
  - Odkazy bez přípony (`download.php?id=5`) v1 nepokrývá (museli bychom posílat request na každý odkaz).
  - Kandidáty filtrovat přes `should_skip_url`.
  - Kolekce `dict[normalize_url(href) → href bez fragmentu]`, první výskyt vyhrává. Hodnota je **původní URL**,
    normalizovaná nemusí jít stáhnout (malá písmena, odstraněný `token` apod.).
- Žádné requesty navíc, odkazy už ve výsledku jsou.
- Samostatný modul `app/service/document_links.py` (detekce + dedup), aby šel testovat bez crawleru.

### 4.2 Průchod 2: stažení a extrakce PDF

Po skončení BFS, před `mark_as_crawled`. Nový service `app/service/document_crawler_service.py`, volaný
z `CrawlerService.crawl_site`.

**Downloader** (`app/service/document_downloader.py`, `httpx.AsyncClient`):
- `User-Agent` = stejný jako pro BFS (konstantu přesunout do jednoho místa, např. `app/config.py`).
- `robots.txt`: `RobotsParser.can_fetch(url, USER_AGENT)` před stažením.
- **Ochrana proti SSRF:** job běží v clusteru s přístupem do DB a URL i redirecty pochází z cizího webu.
  - jen schéma `http`/`https`
  - redirecty **ručně** (`follow_redirects=False`), max 5 kroků
  - pro každý krok (i první) resolve hostu (`socket.getaddrinfo` přes `loop.getaddrinfo`) a odmítnout, pokud
    některá adresa není veřejná (`ipaddress`: `is_private`, `is_loopback`, `is_link_local`, `is_reserved`,
    `is_multicast`, `is_unspecified`; pozor i na IPv4-mapped IPv6)
  - redirect na jinou veřejnou doménu (CDN, S3) je povolený; doménu výchozího odkazu omezuje už průchod 1
  - zbytkové riziko DNS rebindingu (resolve vs. connect) pro v1 akceptujeme
- `GET` se streamem:
  - status 200, jinak chyba (rozlišit 404/410 od 5xx, viz 4.5)
  - `Content-Type` `application/pdf`, nebo `application/octet-stream` / chybějící + první bajty `%PDF-`
  - `Content-Length` nad limit → zahodit hned; při streamu přerušit po překročení `MAX_DOCUMENT_BYTES`
  - zápis do `tempfile` (ne celé do paměti), po zpracování smazat
  - timeout na celý dokument (`DOCUMENT_TIMEOUT_SECONDS`)

**Extrakce** (`app/service/pdf_extractor.py`, `pypdf`):
- Spouštět přes `asyncio.to_thread` (CPU-bound, neblokovat event loop).
- Šifrované PDF: zkusit `decrypt("")`, jinak přeskočit.
- Max `MAX_DOCUMENT_PAGES` stránek (nad limit přeskočit celé, nebo vzít prvních N; v1: prvních N + warning).
- Text stránek spojit `"\n\n"`, oříznout bílé znaky. Prázdný text (sken bez OCR) → přeskočit.
- Titulek z `reader.metadata.title`, pokud existuje.

**Zpracování:** sekvenčně (pod sdílí paměť s Chromiem, které už v tu chvíli neběží, ale stejně netřeba víc).

### 4.3 Limity (nové env proměnné v `app/config.py`, doplnit do README)

| proměnná | default | účel |
|---|---|---|
| `MAX_DOCUMENTS` | 200 | max počet stažených dokumentů na běh |
| `MAX_DOCUMENT_BYTES` | 26214400 (25 MiB) | max velikost jednoho PDF |
| `MAX_DOCUMENT_PAGES` | 300 | max počet stránek k extrakci |
| `DOCUMENT_TIMEOUT_SECONDS` | 60 | stažení jednoho dokumentu |
| `DOCUMENTS_TOTAL_TIMEOUT_SECONDS` | 1800 | celý průchod 2; po vypršení se zbytek přeskočí a job skončí `CRAWLED` |

API tyto proměnné neposílá, platí defaulty (případně je lze dát do ConfigMapy).

### 4.4 Uložení do `crawl_page`

| sloupec | hodnota |
|---|---|
| `url` | **původní URL** (href bez fragmentu) |
| `is_root` | `False` **vždy** |
| `html_content` | `""` (NOT NULL, prázdný string projde) |
| `markdown_content` | text z PDF |
| `content_summary` | titulek (pokud je) + prvních ~20 000 znaků textu. **Nesmí být `None`**, jinak dokument chybí v summary vyhledávání RAG (2.4/3). API summary ořízne na 8000 tokenů. |
| `hash_content` | SHA-256 **textu dokumentu** |
| `cleaned_markdown_content` | = `markdown_content` |
| `hash_content_at_cleaning` | = `hash_content` |

Cleaned sloupce se nastavují při INSERT i při UPDATE dokumentu, aby API cleaning přeskočilo
(`isCleanedForCurrentContent`). HTML stránky je dál nechávají beze změny.

**Párování s existujícími záznamy.** Protože se ukládá původní URL, nelze použít `find_by_job_and_url` s přesnou
shodou (stejný dokument může mít mezi běhy jinou variantu URL: `www.`, `http`, tracking parametry, velikost
písmen). Postup:
1. Na začátku průchodu 2 načíst `id, url, hash_content` všech záznamů jobu a postavit
   `dict[normalize_url(url) → záznam]` (max jednotky tisíc řádků, levné).
2. Pro každý stažený dokument:
   - **shoda klíče** `normalize_url(href)`: hash stejný → `mark_as_seen`; jinak update obsahu + cleaned sloupců.
     `url` se při update nemění (`source_url.url` se po vytvoření stejně nepřepisuje).
   - **bez shody klíče, ale stejný hash už v jobu je** → `mark_as_seen` toho záznamu (stejný dokument pod jinou
     URL, např. změněný query parametr). **Ne přeskočit**: jinak by starý záznam nebyl viděný, zastaral by a nový
     by se neuložil, takže by dokument z chatbota zmizel.
   - jinak INSERT.

Proč původní URL ničemu nevadí:
- API podle `crawl_page.url` ani `source_url.url` nic nehledá, `source_url` je navázaný přes `crawl_page_id`.
  URL se jen zobrazuje (UI, zdroje v odpovědích), a tam je původní (funkční) odkaz naopak lepší.
- V `crawl_page` není unikátní index na `url`.
- HTML stránky dál ukládají normalizovanou URL; kolize klíčů dokument × HTML stránka je prakticky vyloučená
  (různé přípony).

### 4.5 Chyby

Selhání jednoho dokumentu nesmí shodit job; zalogovat a pokračovat.

- **Dočasné chyby** (timeout, 5xx, chyba spojení, vyčerpaný `DOCUMENTS_TOTAL_TIMEOUT_SECONDS` nebo
  `MAX_DOCUMENTS`): pokud záznam existuje (shoda klíče), **`mark_as_seen`** a ponechat starý obsah. Odkaz na webu
  pořád je, dokument nemá zastarat.
- **Trvalé chyby** (404/410, zakázáno v robots.txt, nad limit velikosti, šifrované, není PDF, prázdný text):
  nic nedělat. Existující záznam přirozeně zastará přes `last_seen_at`.

## 5. Úskalí

### 5.1 `is_root`
Dokumenty se zpracují až po BFS, root už existuje. Přesto **explicitně** `is_root=False` (unikátní index).

### 5.2 Seed URL je sama PDF
Filtry se na hloubce 0 neaplikují, Chromium vrátí prázdný markdown a job skončí bez rootu (API → `NO_CONTENT`).
V1 nepodporuje, jen zalogovat.

### 5.3 Deduplikace podle hashe
Hash dokumentu se počítá z textu, hash stránky z HTML; jmenné prostory se nepotkají. Stejné PDF pod dvěma URL se
uloží jednou (4.4).

### 5.4 Původní URL s podepsaným odkazem
Pokud web odkazuje na podepsanou/expirující URL (`?token=…&expires=…`), uloží se do `source_url` a odkaz v UI
časem přestane fungovat. Párování přes hash (4.4) zajistí, že dokument nezastará. Pro v1 akceptujeme.

### 5.5 Limity a paměť
Stream do tempfile, sekvenční zpracování, limity z 4.3. Velká PDF spotřebují kvótu obsahu uživatele, API je
zpracuje až po HTML stránkách a nadlimitní přeskočí.

### 5.6 Refresh
Při každém refreshi se PDF stahují znovu. Optimalizace přes `ETag`/`Last-Modified` později.
`content_summary` v `source_url` se při refreshi v API neaktualizuje (platí i pro HTML, mimo rozsah).

### 5.7 Odkazy, které takhle nenajdeme
Jen `<a href>` s příponou `.pdf`. Dokumenty v `<iframe>`, `<embed>`, `<object>`, za JS tlačítky nebo na URL bez
přípony v1 nepokryje.

## 6. Úprava v API (`chatbot-api`)

Pojistka, aby se dokument nikdy neposlal do HtmlCleaneru s prázdným HTML (např. kdyby API v budoucnu vynulovalo
`hash_content_at_cleaning`, viz komentář ve V68 „NULL = clean again“). Bez ní by se uložil prázdný
`cleaned_markdown_content` a `cleanedMarkdownContent ?: markdownContent` by vzal prázdný string.

`CleanCrawlPageService.clean`, hned za kontrolu `isCleanedForCurrentContent`:

```kotlin
// Documents (e.g. PDF) have no HTML; the crawler stores the extracted text as markdown
if (view.htmlContent.isBlank()) {
	setCrawlPageCleanedMarkdownService.set(crawlPageId, view.markdownContent, view.hashContent)
	return
}
```

- Pořadí nasazení je jedno: crawler předvyplňuje cleaned sloupce, takže funguje i se starým API; pojistka v API
  nic nemění pro HTML stránky.

## 7. Implementační kroky

**Crawler (`chatbot-crawler-job`):**
1. `requirements.txt`: `pypdf[crypto]==6.21.1` (extra kvůli AES šifrovaným PDF) a explicitně `httpx==0.28.1`
   (dřív jen tranzitivně). crawl4ai zůstává `0.8.0`.
2. `app/config.py`: proměnné z 4.3 + konstanta `USER_AGENT`. README: tabulka env proměnných.
3. `app/service/document_links.py`: detekce `.pdf` odkazů, dedup `normalize_url → původní URL`.
4. `app/service/document_downloader.py`: httpx, robots, SSRF ochrana, ruční redirecty, limity, tempfile.
5. `app/service/pdf_extractor.py`: pypdf, šifrování, limit stránek, titulek.
6. `CrawlPage` (`app/domin/crawl_page.py`): `cleaned_markdown_content: str | None = None`,
   `hash_content_at_cleaning: str | None = None` (na konec dataclassy kvůli defaultům) a metoda `update_document`.
7. `CrawlPageRepository`:
   - `create`: zapisuje i oba cleaned sloupce (HTML stránky posílají `None`, chování beze změny)
   - `update_document`: UPDATE obsahu **včetně** cleaned sloupců (stávající `update` je dál nemění)
   - `find_all_keys_by_job(crawl_job_id)` → `id, url, hash_content`
   - `find_by_id`, `find_by_job_and_hash`
8. `CrawlPageService.process_document(...)`: párování a pravidla ze 4.4 a 4.5.
9. `app/service/document_crawler_service.py`: orchestrace průchodu 2 (limity, časový rozpočet, logování).
10. `CrawlerService.crawl_site`: sběr odkazů v `process_result` (jen když `max_pages > 1`), volání průchodu 2
    před `mark_as_crawled`.
11. ~~`BrowserConfig(user_agent=USER_AGENT)`~~ **zatím ne**: změnilo by chování BFS (robots.txt by se začal
    vyhodnocovat pro náš UA a některé weby by se přestaly crawlovat). Průchod 2 robots kontroluje pro náš UA.
12. Logování: počet nalezených, stažených, uložených, aktualizovaných, viděných, přeskočených a chybných dokumentů.

**API (`chatbot-api`):**
13. Pojistka v `CleanCrawlPageService` (sekce 6).

## 8. Testování

- Automatické testy se nepíšou (rozhodnutí 6). Smoke test bez DB proběhl: detekce odkazů a dedup, blokace
  `127.0.0.1`, `169.254.169.254`, `::ffff:10.0.0.1`, `localhost`, odmítnutí HTML a 404, stažení a extrakce
  `https://pdfobject.com/pdf/sample.pdf`.
- **Lokálně:** `.env.localhost` s `CRAWL_JOB_ID` a lokální DB `chatbot-api`, job ve stavu `PENDING`,
  `python -m app.main`, nízké `MAX_PAGES` (ale > 1).
- Testovací PDF: `https://pdfobject.com/pdf/sample.pdf`. `w3.org` vrací Cloudflare challenge, nepoužívat.
- **DB:**
  - PDF v `crawl_page`: `is_root=false`, původní URL, neprázdný `markdown_content` a `content_summary`,
    `cleaned_markdown_content = markdown_content`, `hash_content_at_cleaning = hash_content`
  - opakovaný běh nevytvoří duplikát, jen aktualizuje `last_seen_at`
  - HTML stránky mají cleaned sloupce nedotčené
  - job s `MAX_PAGES=1` žádné PDF neuloží
- **End-to-end v API:** po `CRAWLED` proběhne cleaning (PDF přeskočeno) a processing; PDF má `source_url`
  s obsahem a `content_summary_embedding`.

## 9. Mimo rozsah v1

- **DOCX/XLSX/PPTX**: vlastní downloader je připravený, stačí další extractor (např. `markitdown`) a přípony
  v `document_links`.
- **OCR** naskenovaných PDF.
- **Odkazy přímo na cizí domény** (CDN, Google Drive): průchod 1 bere jen `links["internal"]`; případně allowlist.
  Redirect z vlastní domény na CDN funguje už teď.
- **Odkazy bez přípony**: HEAD/GET a rozhodnutí podle `Content-Type`.
- **Sloupec `content_type`** (HTML/PDF) v `crawl_page` pro UI a ladění: migrace v `chatbot-api` + JPA entita.
- **Upgrade crawl4ai** na 0.9.x (security fixy).
- **Zaseknuté joby v `CRAWLING`** (deadline podu): watchdog v API.
- `ETag`/`Last-Modified` při refreshi.

## 10. Odkazy

- crawl4ai deep crawling: https://docs.crawl4ai.com/core/deep-crawling/
- pypdf: https://pypdf.readthedocs.io/
- httpx: https://www.python-httpx.org/
- Relevantní kód v API (`com.chatbotapi`):
  - `application/module/crawl/job/service/CallCrawlMsService.kt`
  - `adapter/out/crawlerjob/K8sCrawlerJobConnector.kt`
  - `application/module/crawl/page/service/CleanCrawlPageService.kt`
  - `application/module/crawl/page/service/ProcessCrawledCrawlPageService.kt`
  - `application/module/crawl/job/service/ProcessCrawledCrawlJobService.kt`
  - `application/module/sources/url/service/CreateSourceUrlService.kt`
  - `application/module/chat/llm/ChatRagModeLlm.kt`
  - `domain/crawl/page/entity/CrawlPage.kt`
  - `domain/sources/content/entity/SourceContent.kt` (summary similarity dotaz)
