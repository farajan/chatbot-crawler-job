# Další formáty dokumentů – návrh a plán (v2)

> Stav k 2026-12-19. Navazuje na `document-crawling-plan.md` (v1: jen PDF, necommitnuté). Změny **jen v tomto repu**,
> `chatbot-api` beze změny (pojistka `htmlContent.isBlank()` z #231 nezávisí na formátu).

## 0. Rozhodnutí (všechna potvrzená)

| # | Otázka | Rozhodnutí |
|---|---|---|
| 1 | Které formáty? | **PDF, DOCX, DOC, XLSX, XLS, ODS, ODT, PPTX, RTF, TXT, MD, CSV.** Ne: ODP (0 odkazů v datech), ZIP, XML, JSON, obrázky. |
| 2 | Knihovny? | Jedna osvědčená knihovna na formát, malé, s permisivní licencí (1, „Výběr knihoven“): `pypdfium2` (PDF), `mammoth` + `markdownify` (DOCX), `python-calamine` (**XLSX, XLS i ODS jednou knihovnou**), `python-pptx` (PPTX), `odfdo` (ODT), `striprtf` (RTF), `charset-normalizer` (kódování textu); pro DOC systémový `antiword` (viz 12). **Ne `markitdown`** ani jiné velké frameworky. |
| 3 | Přestavět i kód v1 (PDF)? | **Ano.** PDF se stane jedním z extractorů ve stejné struktuře, jinak by v repu byly dva styly. |
| 4 | Testy? | **Unit testy (pytest) pro čisté části, bez DB a sítě.** Mění rozhodnutí 6 z v1. |
| 5 | Limit textu jednoho dokumentu? | **`MAX_DOCUMENT_CHARACTERS = 200 000`** (asi 50–60 hustých stran PDF), sladěné s `MAX_DOCUMENT_PAGES = 100` a `MAX_DOCUMENT_TABLE_ROWS = 2 000`. Odůvodnění v 1, „Limit podle RAG v `chatbot-api`“. |
| 6 | Kdy nasadit? | Až po vyřešení `PROCESSING_FAILED` z lokálního testu v1 (job `019ccd98-…`, 2026-10-18). Test s API až na pokyn. |
| 7 | Které chyby jsou trvalé? | Trvalá chyba nechá existující záznam zastarat, takže zmizí z chatbota. **Trvalé jen chyby dokumentu** (rozbitý, šifrovaný, bez textu, špatný formát, 404). **Chyby prostředí jsou dočasné** (chybí `antiword`, timeout nebo pád procesu extrakce, `MemoryError`, neočekávaná výjimka). Viz 6 a 12. |
| 8 | Odkaz `.doc`, ale soubor je RTF? | Na českých webech časté („Uložit jako RTF“ s původní příponou). **Rozhoduje obsah souboru, pokud je jednoznačný** (`resolve_format`, 5.4). |
| 9 | Smí dokumenty shodit job? | **Ne, nikdy.** Když se povede procházení webu, job skončí `CRAWLED`. `CRAWLING_FAILED` by znamenal, že API nezpracuje ani HTML stránky a po 3 pokusech přestane web obnovovat. Selhání dokumentů je vidět v logu (ERROR při vysoké chybovosti). Viz 7. **Potvrzeno.** |
| 10 | Víc dokumentů, než je limit? | **Nové dokumenty dopředu** (jeden `sorted`), limit `MAX_DOCUMENTS` 1 000 a čas na dokumenty 2 h. Web se tak pokryje během několika refreshů. **Potvrzeno.** |

## 1. Podklady (research)

**Co je na webech.** Odkazy v HTML stagingové DB (19 webů, 5 048 stránek):

| přípona | odkazů | webů |
|---|---|---|
| pdf | 24 196 | 5 |
| zip | 828 | 3 |
| doc | 261 | 3 |
| xls | 215 | 3 |
| xlsx | 208 | 3 |
| docx | 195 | 2 |
| rtf | 150 | 2 |
| ods, txt | 4 | 2 |
| pptx | 3 | 2 |
| md | 1 | 1 |

Staré DOC/XLS jsou stejně časté jako DOCX/XLSX (české obecní weby), RTF překvapivě časté.

**Ověřeno na vzorových souborech s češtinou:**
- `mammoth.convert_to_html` (DOCX): nadpisy, odstavce i tabulky OK. Obrázky ve výchozím stavu vkládá jako base64
  do HTML, **musí se vypnout**, jinak by text nafoukly.
- `markdownify` (MIT): HTML → markdown u DOCX. Původně `crawl4ai.html2text`, ale jeho import stojí ~2 s na proces extrakce (12).
- `odfdo.Document.to_markdown()` (ODT): čistý markdown. `odfdo` 3.28 vyžaduje `lxml>=4.9.4,<7`, crawler
  má 5.4 → OK.
- `python-calamine` 0.11 (XLSX, XLS, ODS): XLS i s datumy OK, nafouknutý ODS (viz níže) přečte okamžitě jako
  2 × 2. Extrémní XLSX (buňky v `XFD1` i `A1048576`) odmítne chybou „Cell limit exceeded (max 100 000 000)“:
  bezpečné, takový soubor skončí jako trvalá chyba.
- `python-pptx`, `striprtf` (s kódovou stránkou `cp1250`): OK.
- **`chardet` (už v image) určil cp1250 jako Windows-1252 → rozbitá diakritika.** `charset-normalizer`
  (už v image přes `requests`, 3.4.4) určil UTF-8, cp1250 i ISO-8859-2 správně.
- **DOC (původní test, překonán v 12):** `antiword` i `catdoc` na reálném českém DOC z `mestocernosice.cz` (22 stran) zvládly diakritiku.
  `catdoc` dává čisté odstavce, `antiword` zarovnává mezerami podle layoutu. `catdoc` v Ubuntu noble:
  675 kB, závisí jen na `libc6`.
- **Tabulky lžou o své velikosti.** ODS s 8 kB se tváří jako 1024 × 1 048 572 buněk (LibreOffice ukládá
  prázdné formátované řádky jako `number-rows-repeated`); `odfdo` `get_values()` by z něj vyrobilo miliardu buněk.
  XLSX s jedinou buňkou v `XFD1` vrací v `openpyxl` řádky po 16 384 buňkách. Kontrola rozbalené velikosti ZIPu
  tohle neodhalí. **`python-calamine` oba případy řeší sám** (prázdné opakované řádky ořízne, extrémní rozsah
  odmítne), proto ho volíme místo `openpyxl` + `xlrd` + `odfdo` pro tabulky.
- `mammoth` s `convert_image=mammoth.images.img_element(lambda image: {})` obrázky vynechá (ověřeno).
  `crawl4ai.html2text` má `ignore_images`, `body_width`.
- `lxml` 5.4 externí entity ve výchozím stavu nenačítá (ověřeno, XXE nefunguje).
- `catdoc` má `-d utf-8` (výstupní kódování) a `-w` (bez zalamování řádků). `striprtf.rtf_to_text(text,
  encoding, errors)`. `python-pptx`: `shape.has_table`, `slide.notes_slide`. `csv.Sniffer` pozná `;`.

**Výběr knihoven (best practice: jedna malá, udržovaná, permisivní knihovna na formát, žádný velký framework):**

| Formát | Volba | Licence | Proč ne alternativa |
|---|---|---|---|
| PDF | `pypdfium2` 5.15.2 (PDFium z Chromu) | Apache-2.0 / BSD-3 | `pypdf` (i 7.x) rozděluje česká slova („Redak ční“) a je 10–20× pomalejší; `pdfminer.six`/`pdfplumber` 30–70× pomalejší; `PyMuPDF` je AGPL. Viz 12. |
| DOCX | `mammoth` | BSD-2 | `python-docx` nedává HTML ani markdown, převod nadpisů a tabulek bychom psali sami. Markdown výstup `mammoth` je deprecated, proto cesta přes HTML. |
| XLSX, XLS, ODS | `python-calamine` (2,4 MB, Rust) | MIT | Jedna knihovna místo tří (`openpyxl` + `xlrd` + `odfdo`), sama řeší nafouknuté tabulky, nepoužívá Python XML parsery (odpadá `defusedxml`). Používá ji i `pandas` jako engine. |
| PPTX | `python-pptx` | MIT | Standard, jiná rozumná volba není. |
| ODT | `odfdo` | Apache-2.0 | Má `to_markdown()`. `pandoc` by znamenal velký binární balíček v image. |
| RTF | `striprtf` | BSD-3 | `pandoc` (velký). Pro text stačí. |
| DOC | `antiword` (apt, 589 kB) | GPL-2, volaný jako externí program | `catdoc` vypisuje binární smetí a ztrácí text, má neopravené CVE; LibreOffice headless +311 MB a ~300× pomalejší. Viz 12. |
| kódování | `charset-normalizer` | MIT | `chardet` určil češtinu v cp1250 špatně. |

**Zamítnuté frameworky:**
- `markitdown` 0.1.10 s extras docx/pptx/xlsx/xls: ~340 MB závislostí (`onnxruntime` 74 MB, `pandas` 79 MB),
  neumí ODT/ODS/RTF/DOC.
- `docling`, `unstructured`: kvalitní, ale stovky MB až GB (PyTorch, modely). Pro text z běžných dokumentů zbytečné.

Zvolené knihovny dohromady pod 10 MB.

**Limit podle RAG v `chatbot-api`:**
- Kredity uživatele = **počet znaků** obsahu (`SUM(LENGTH(text_content))` v `SourceContent.kt`). Dokument
  s 200 000 znaky spotřebuje 200 000 kreditů.
- API dělí text na chunky po max. 8 000 tokenech podle markdown nadpisů (`CreateSourceContentService`)
  a `content_summary` embedduje jen prvních 8 000 tokenů. Velký dokument tedy není nepoužitelný (hledá se i
  v chuncích), jen drahý.
- **Reálná data (285 PDF z Černošic, lokální test v1):** medián 118 000 znaků, 90 % pod 155 000, maximum 197 000
  (zpravodaj „Černošické listy“, 40–44 stran ≈ 4 500 znaků na stranu). Dohromady 24 milionů znaků.
- HTML stránky na stagingu pro srovnání: medián 15 000, 99 % pod 86 000 znaků.
- Běžné dokumenty zákazníků (ceník, obchodní podmínky, formulář, vyhláška, směrnice, metodika, jedno číslo
  zpravodaje) mají jednotky až nižší stovky tisíc znaků. 200 000 znaků je pokryje celé; výroční zprávy, rozpočty,
  územní plány a katalogy (stovky stran) se uloží zkrácené na první ~50 stran, kde bývá obsah a shrnutí.
- `MAX_DOCUMENT_PAGES = 100` (dřív 300) a `MAX_DOCUMENT_TABLE_ROWS = 2 000` jsou sladěné se stejným řádem
  velikosti: nemá smysl číst 300 stran, když se uloží jen ~50.
- Celkový objem za web hlídají kredity v API (nadlimitní obsah se přeskočí). Archivy starých dokumentů (zpravodaje
  od 2016) jsou spíš otázka kvality odpovědí; viz 11.

## 2. Principy návrhu

1. **Jedna část = jedna zodpovědnost.** Downloader neví nic o formátech, extractor neví nic o HTTP ani DB,
   rozhodnutí o uložení neví nic o souborech.
2. **Funkce vrací výsledek, nemění parametry.** Žádné předávání `stats`/`Counter` nebo indexu do funkcí, které je
   uvnitř upraví. Stav běhu (známé stránky, počty výsledků) mění **jen hlavní smyčka**, viditelně.
3. **Čte se shora dolů.** Veřejná funkce na začátku souboru vypráví postup, pomocné funkce pod ní.
   Krátké funkce (orientačně do ~20 řádků), max. dvě úrovně zanoření, early return.
4. **Data mezi částmi jsou malé `@dataclass(frozen=True)`**: `DocumentLink`, `DownloadedFile`,
   `ExtractedDocument`, `PageContent`, `StorageDecision`.
5. **Závislosti explicitně.** Limity přichází parametrem (`ExtractionLimits`), `get_settings()` se volá jen
   v továrních funkcích (`get_document_crawler_service`), ne hluboko v kódu.
6. **Vyměnitelnost.** Každý extractor je funkce se stejnou signaturou `(Path, ExtractionLimits) -> ExtractedDocument`
   v jedné tabulce. Převod HTML → markdown je na jednom místě (`word.html_to_markdown`), stejně tak dekódování textu.
7. **Znovupoužití místo duplicit:** jedna tabulka formátů (`FORMAT_SPECS`) pro sběr odkazů, kontrolu souboru
   i blokaci v BFS. Extractory mají vlastní tabulku (`EXTRACTORS`), aby sběr odkazů netahal těžké knihovny;
   test hlídá, že obě tabulky obsahují stejné formáty;
   jedna funkce pro markdown tabulky (XLSX, XLS, ODS, CSV, PPTX); `CrawlPageKey` z repozitáře pro index známých
   stránek.

## 3. Tok jednoho dokumentu

```
odkaz na stránce
  → DocumentLink(url, format)                    links.py        podle přípony v URL
  → DownloadedFile(path, size, content_type)     downloader.py   HTTP, robots, SSRF, limit velikosti
  → DocumentFormat (skutečný)                    file_check.py   není HTML? jaký je to soubor? není zip bomba?
  → ExtractedDocument(markdown, title, truncated) extraction/    podle skutečného formátu
  → PageContent(markdown, summary, hash)         page_content.py
  → StorageDecision(CREATE | UPDATE | MARK_SEEN) storage_decision.py
  → CrawlPageService                             DB
```

## 4. Struktura

Nový balíček `app/document/` obsahuje **části zpracování dokumentu**, každou s jednou zodpovědností. Všechny kromě
`downloader.py` jsou čisté (bez sítě a DB) a testují se unit testy. Orchestrace zůstává v `app/service/` jako
ostatní services, výjimky v `app/exception/` podle konvence repa, nastavení v `app/config.py`.

```
app/exception/document_exceptions.py
                        DocumentError(transient), DownloadError, FileCheckError, ExtractionError

app/config.py           + nové env proměnné (limity průchodu 2, vypínač CRAWL_DOCUMENTS)

app/document/
  formats.py            DocumentFormat, FileSignature, tabulka FORMAT_SPECS, format_from_url()
  links.py              DocumentLink, DocumentLinkCollector (sběr + dedup odkazů ze stránek)
  downloader.py         DocumentDownloader.download(url, timeout) → DownloadedFile   (z v1, bez znalosti PDF)
  public_host.py        ensure_public_host(url)   (SSRF ochrana, z v1)
  file_check.py         check_file(file, link_format, max_unpacked_bytes) → DocumentFormat, resolve_format()
  page_content.py       PageContent, to_page_content(document), build_summary(), sha256_hex()
  storage_decision.py   KnownDocuments, StorageDecision, decide_storage(known, url, hash)
  extraction/
    __init__.py         extract_document(path, format, limits) + tabulka EXTRACTORS
    model.py            ExtractionLimits, ExtractedDocument
    text.py             clean_text, shorten, decode_text
    tables.py           TableRows, format_cell, normalize_rows, table_to_markdown, MAX_TABLE_COLUMNS
    pdf.py              extract_pdf, readable_text        pypdfium2
    word.py             extract_docx, html_to_markdown    mammoth → markdownify
    legacy_word.py      extract_doc, tidy_antiword_output antiword
    worker.py           proces extrakce jednoho dokumentu (python -m), protokol JSON
    isolation.py        extract_in_child_process          worker v podprocesu s timeoutem
  child_process.py      run_child_process                 obecný podproces s timeoutem a zabitím skupiny
    opendocument.py     extract_odt                       odfdo
    spreadsheet.py      extract_spreadsheet (XLSX, XLS, ODS)  python-calamine → tables
    presentation.py     extract_pptx                      python-pptx
    rtf.py              extract_rtf                       striprtf
    plain_text.py       extract_plain_text (TXT, MD), extract_csv

app/service/document_crawler_service.py   orchestrace průchodu 2 (přepsaný) + Outcome, DocumentResult, Deadline
```

Smaže se: `app/service/document_downloader.py`, `app/service/document_links.py`, `app/service/pdf_extractor.py`
(obsah se přesune výše).

## 5. Části podrobně

### 5.1 `formats.py`: jediný zdroj pravdy o formátech

```python
class DocumentFormat(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    DOC = "doc"
    XLSX = "xlsx"
    XLS = "xls"
    ODS = "ods"
    ODT = "odt"
    PPTX = "pptx"
    RTF = "rtf"
    TXT = "txt"
    MD = "md"
    CSV = "csv"


class FileSignature(StrEnum):
    """How the first bytes of a file look; the downloaded file must match the format of its link."""
    PDF = "pdf"    # %PDF- within the first 1024 bytes
    ZIP = "zip"    # PK\x03\x04: DOCX, XLSX, PPTX, ODT, ODS
    OLE = "ole"    # D0 CF 11 E0 A1 B1 1A E1: DOC, XLS
    RTF = "rtf"    # {\rtf
    TEXT = "text"  # no NUL bytes: TXT, MD, CSV


@dataclass(frozen=True)
class FormatSpec:
    extensions: tuple[str, ...]
    signature: FileSignature


FORMAT_SPECS: dict[DocumentFormat, FormatSpec] = {
    DocumentFormat.PDF: FormatSpec((".pdf",), FileSignature.PDF),
    DocumentFormat.DOCX: FormatSpec((".docx",), FileSignature.ZIP),
    DocumentFormat.DOC: FormatSpec((".doc",), FileSignature.OLE),
    # … jeden řádek na formát
    DocumentFormat.MD: FormatSpec((".md", ".markdown"), FileSignature.TEXT),
}

DOCUMENT_EXTENSIONS: tuple[str, ...]          # odvozeno z FORMAT_SPECS, používá i BFS blokace


def format_from_url(url: str) -> DocumentFormat | None:
    """Format by the extension of the URL path, or of a query value (download.php?file=cenik.docx)."""
```

- Přidání formátu = řádek v `FORMAT_SPECS` + extractor v `EXTRACTORS` (test ohlídá, že nic nechybí).
- Seznam povolených `Content-Type` **se nezavádí.** Servery posílají Office soubory s desítkami variant MIME typů
  (`application/vnd.ms-excel`, `application/excel`, `application/octet-stream`…). Rozhoduje signatura souboru;
  `Content-Type` slouží jen k odhalení HTML stránky (chybová stránka, login) místo dokumentu, a to jen u souborů
  bez binární signatury: PDF poslané jako `text/html` se přečte.

### 5.2 `links.py`: sběr odkazů

Beze změny chování v1, jen obecně pro všechny formáty:

```python
@dataclass(frozen=True)
class DocumentLink:
    url: str                 # original URL without fragment
    format: DocumentFormat


class DocumentLinkCollector:
    def add_links_from(self, crawl_result) -> None: ...
    def add(self, url: str) -> None: ...          # format_from_url + should_skip_url + is_technical_file + dedup
    @property
    def links(self) -> list[DocumentLink]: ...
```

Collector mění jen svůj vlastní stav, nic, co dostal parametrem.

Technické textové soubory nejsou obsah pro chatbota: `is_technical_file(url)` v `links.py` vyřadí `robots.txt`,
`humans.txt`, `ads.txt`, `app-ads.txt`, `security.txt`, `llms.txt` a cokoli pod `/.well-known/`. **Záměrně ne
v `should_skip_url`**, ta filtruje i HTML stránky a jejich chování se měnit nemá (7).

### 5.3 `downloader.py` + `public_host.py`: stažení

Logika v1 (robots.txt, ruční redirecty, SSRF, streamování do tempfile, limit velikosti) zůstává. Změny:
- **Downloader neví nic o formátech**: žádné `%PDF-`, žádný seznam `Content-Type`, tempfile bez přípony `.pdf`.
- Vrací `DownloadedFile(path, size, content_type)`.
- Timeout je parametr `download(url, timeout_seconds)` a downloader ho sám převede na
  `DownloadError(transient=True)`; orchestrátor nemusí řešit `asyncio.TimeoutError`.
- `_ensure_public_host` se přesune do `public_host.py` (samostatně testovatelné).

### 5.4 `file_check.py`: co jsme vlastně stáhli?

```python
def check_file(file: DownloadedFile, link_format: DocumentFormat, max_unpacked_bytes: int) -> DocumentFormat:
    """Returns the format to extract with; it may differ from the link (a .doc that is really RTF)."""
    head = read_head(file.path)
    signature = detect_signature(head)
    # Servers often send a wrong Content-Type; a binary signature cannot be an HTML page, so only text is judged by it
    if signature in (FileSignature.TEXT, None) and looks_like_html(file.content_type, head):
        raise FileCheckError("server returned an HTML page instead of a document")

    document_format = resolve_format(link_format, signature)
    if signature is FileSignature.ZIP:
        check_unpacked_size(file.path, max_unpacked_bytes)
    return document_format


def resolve_format(link_format: DocumentFormat, signature: FileSignature | None) -> DocumentFormat:
    if signature == FORMAT_SPECS[link_format].signature:
        return link_format
    if signature is FileSignature.PDF:
        return DocumentFormat.PDF
    if signature is FileSignature.RTF:
        return DocumentFormat.RTF
    raise FileCheckError(f"link says {link_format}, file is {signature}")
```

- `detect_signature(head) -> FileSignature | None`: čistá funkce nad bajty. **Pořadí je důležité:** PDF, ZIP,
  OLE, RTF a až nakonec TEXT (RTF je také text bez NUL bajtů).
- `resolve_format` přebije formát odkazu jen tam, kde obsah mluví jednoznačně (PDF a RTF mají vlastní signaturu).
  `.doc`, který je ve skutečnosti DOCX, nebo `.xls`, který je HTML tabulka, se odmítne. Rozlišit DOCX/XLSX/PPTX
  uvnitř ZIPu by znamenalo číst jeho obsah, to je kód navíc pro vzácný případ.
- `check_unpacked_size`: součet `file_size` v `zipfile.ZipFile(path).infolist()` proti limitu. Jsou to velikosti
  deklarované v archivu, ne skutečné. Proti falešným údajům a „nafouknutým“ tabulkám chrání limity při čtení
  (5.5).
- Záměna uvnitř ZIPu (odkaz `.docx`, ve skutečnosti XLSX) se nekontroluje; extractor selže → `ExtractionError`.

### 5.5 `extraction/`: text z dokumentu

**Rozhraní** (`model.py`):

```python
@dataclass(frozen=True)
class ExtractionLimits:
    max_pages: int                  # PDF stránky, PPTX snímky
    max_table_rows: int             # přečtené řádky tabulek v celém dokumentu
    max_characters: int             # celý dokument


@dataclass(frozen=True)
class ExtractedDocument:
    """Text of a document. Extractors return it raw; extract_document returns it cleaned and shortened."""
    markdown: str
    title: str | None
    truncated: bool                 # něco se vynechalo kvůli limitům (jen pro log)
```

**Vstup** (`__init__.py`):

```python
Extractor = Callable[[Path, ExtractionLimits], ExtractedDocument]

EXTRACTORS: dict[DocumentFormat, Extractor] = {
    DocumentFormat.PDF: extract_pdf,
    DocumentFormat.DOCX: extract_docx,
    DocumentFormat.DOC: extract_doc,
    DocumentFormat.XLSX: extract_spreadsheet,
    DocumentFormat.XLS: extract_spreadsheet,
    DocumentFormat.ODS: extract_spreadsheet,
    DocumentFormat.ODT: extract_odt,
    DocumentFormat.PPTX: extract_pptx,
    DocumentFormat.RTF: extract_rtf,
    DocumentFormat.TXT: extract_plain_text,
    DocumentFormat.MD: extract_plain_text,
    DocumentFormat.CSV: extract_csv,
}


def extract_document(path: Path, document_format: DocumentFormat, limits: ExtractionLimits) -> ExtractedDocument:
    extracted = _run_extractor(load_extractor(document_format), path, limits)
    markdown = clean_text(extracted.markdown)
    if not markdown:
        raise ExtractionError("document contains no text")

    shortened = shorten(markdown, limits.max_characters)
    return ExtractedDocument(
        markdown=shortened,
        title=extracted.title,
        truncated=extracted.truncated or shortened != markdown,
    )
```

- `_run_extractor` rozdělí výjimky na dvě skupiny. Extractory tak nemusí mít vlastní `try/except` a zůstanou
  krátké:
  - **chyby prostředí** (`OSError` včetně chybějícího `antiword`, `MemoryError`) → `ExtractionError(transient=True)`;
  - ostatní (knihovna dokument nepřečetla) → `ExtractionError(transient=False)`.
- Čištění a zkrácení se dělá **jednou tady**, ne v každém extractoru. `clean_text` dělá **přesně to, co `_clean`
  ve v1** (odstraní `\x00` a osamocené surrogates, ořízne okraje), nic víc. Jinak by se změnil hash všech už
  uložených PDF a API by je zpracovalo a zaplatilo znovu.
- `shorten` změní jen dokumenty delší než `MAX_DOCUMENT_CHARACTERS`. Takové dokumenty se po nasazení jednou
  aktualizují (nový, kratší obsah); to je záměr.

**Sdílené pomocníky:**
- `text.py`:
  - `clean_text(text)`
  - `shorten(text, max_characters)`
  - `decode_text(data)`: nejdřív striktní UTF-8 (i s BOM), jinak `charset_normalizer.from_bytes(...).best()`,
    jinak `cp1250` s `errors="replace"`.
- `tables.py`:
  - `TableRows(rows: list[list[str]], truncated: bool)`
  - `MAX_TABLE_COLUMNS = 100`: konstanta v kódu, ne env proměnná
  - `format_cell(value)`: `None` → `""`, `500.0` → `"500"`, datum → ISO, text bez okrajových mezer
  - `normalize_rows(rows: Iterable[Sequence[object]], max_rows) -> TableRows`: z **iterátoru** vezme nejvýš
    `max_rows` **přečtených** řádků (`itertools.islice`), každý utne na `MAX_TABLE_COLUMNS`, naformátuje buňky,
    vynechá prázdné řádky a prázdné sloupce na konci. Limit se počítá z přečtených řádků, ne z ponechaných:
    milion prázdných řádků se tak nečte celý.
  - `table_to_markdown(rows)`: první řádek jako hlavička, escapuje `|` a nové řádky v buňkách

**Limity platí při čtení, ne až potom.** Listy se čtou iterátorem (`sheet.iter_rows()` z `python-calamine`),
nikdy celý list najednou. `max_table_rows` je **limit na celý dokument**, ne na list: sešit se 100 listy jinak
přečte 100× víc.

**Extractory (každý krátký, jen „přečti a převeď“):**

| Formát | Funkce | Jak |
|---|---|---|
| PDF | `extract_pdf` | `pypdfium2`: prvních `max_pages` stránek přes `get_text_range()`, `readable_text` (spojí slova rozdělená na konci řádku, `\r\n` → `\n`, bez řídicích a symbolových znaků), titulek z metadat. |
| DOCX | `extract_docx` | `mammoth.convert_to_html(file, convert_image=<vynechat obrázky>)` → `markdownify` (první řádek tabulky jako hlavička, bez escapování). |
| DOC | `extract_doc` | `antiword -m UTF-8.txt -w 0` (seznam argumentů, bez shellu), pak `tidy_antiword_output` (odstraní výplň tabulek mezerami, `[pic]`, řádky jen z `-`/`\|`). Pád na signál a chybějící mapovací soubor → dočasné; ostatní nenulový exit → trvalé. |
| ODT | `extract_odt` | `odfdo.Document(path).to_markdown()`. |
| XLSX, XLS, ODS | `extract_spreadsheet` | `CalamineWorkbook.from_path(path)`, list po listu → `Sheet`. Datumy vrací jako `datetime.date`, nafouknuté tabulky řeší knihovna (viz 1). |
| PPTX | `extract_pptx` | Prvních `max_pages` snímků: `## Snímek N`, text tvarů, tabulky přes `table_to_markdown`, poznámky. |
| RTF | `extract_rtf` | Kódová stránka z hlavičky `\ansicpgNNNN` (default `cp1252`) → `striprtf.rtf_to_text`. |
| TXT, MD | `extract_plain_text` | `decode_text`; MD zůstává markdownem, TXT projde jako text. |
| CSV | `extract_csv` | `decode_text` → `csv.Sniffer` (oddělovače `,`, `;`, tab; fallback `;`) → `normalize_rows` → `table_to_markdown`. |

Tabulkové formáty sdílí jeden výstup:

```python
@dataclass(frozen=True)
class Sheet:
    name: str
    rows: TableRows


def extract_spreadsheet(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    """XLSX, XLS and ODS; python-calamine reads all three."""
    return sheets_to_document(read_sheets(path, limits.max_table_rows))


def read_sheets(path: Path, max_rows: int) -> list[Sheet]:
    """Reads sheets until max_rows rows are read in total."""


def sheets_to_document(sheets: list[Sheet]) -> ExtractedDocument:
    sections = [f"## {sheet.name}\n\n{table_to_markdown(sheet.rows.rows)}" for sheet in sheets if sheet.rows.rows]
    return ExtractedDocument(
        markdown="\n\n".join(sections),
        title=None,
        truncated=any(sheet.rows.truncated for sheet in sheets),
    )
```

Titulek se bere jen u PDF (jako ve v1). Metadata Office souborů bývají nepoužitelná („Microsoft Word - dokument1“).

### 5.6 `page_content.py`: co se uloží

```python
@dataclass(frozen=True)
class PageContent:
    markdown: str
    summary: str
    hash: str


def to_page_content(document: ExtractedDocument) -> PageContent:
    return PageContent(
        markdown=document.markdown,
        summary=build_summary(document.title, document.markdown),   # titulek + prvních 20 000 znaků (z v1)
        hash=sha256_hex(document.markdown),
    )
```

### 5.7 `storage_decision.py`: vytvořit, aktualizovat, nebo jen označit jako viděný?

Pravidla v1 (sekce 4.4 a 4.5 původního plánu) jako **čistá funkce**:

```python
def decide_storage(known: KnownDocuments, url: str, content_hash: str) -> StorageDecision:
    same_content = known.find_by_hash(content_hash)
    if same_content is not None:
        return StorageDecision.mark_seen(same_content.id)   # stejný dokument pod touto nebo jinou URL
    same_url = known.find_by_url(url)
    if same_url is not None:
        return StorageDecision.update(same_url.id)
    return StorageDecision.create()
```

- Hash se hledá první a pro každý hash platí nejstarší záznam (`find_keys_by_job` řadí podle `id`): z více kopií
  jednoho dokumentu zůstane vždy ta samá, ostatní zastarají přes `last_seen_at`. Platí to i pro kopii, jejíž text
  se právě změnil na stejný (např. po opravě fontů PDF).
- `KnownDocuments` je index nad `CrawlPageKey` (z repozitáře, žádný nový typ) podle `normalize_url(url)`
  a podle hashe.
- Porovnání hashe se tím přesune sem. `CrawlPageService.update_document` přestane rozhodovat a vracet `bool`.

### 5.8 `DocumentCrawlerService`: orchestrace

Hlavní smyčka je jediné místo, které mění stav běhu:

```python
async def crawl(self, crawl_job_id: UUID, links: list[DocumentLink]) -> None:
    logger.info("Job %s | found %s document links", crawl_job_id, len(links))
    known = KnownDocuments(await self._crawl_page_service.find_keys(crawl_job_id))
    deadline = Deadline.after(self._settings.total_timeout_seconds)
    outcomes: Counter[Outcome] = Counter()

    # New documents first, so a site with more documents than the limit is fully covered after a few refreshes
    links = sorted(links, key=lambda link: known.find_by_url(link.url) is not None)

    async with self._new_downloader() as downloader:
        for index, link in enumerate(links):
            if index >= self._settings.max_documents or deadline.passed():
                result = await self._keep_fresh(known, link)
            else:
                result = await self._crawl_document(crawl_job_id, link, known, downloader, deadline)

            if result.stored_page is not None:
                known.add(result.stored_page)
            outcomes[result.outcome] += 1
            logger.info("Job %s | document %s -> %s", crawl_job_id, link.url, result.outcome)

    logger.info("Job %s | documents: %s", crawl_job_id, dict(outcomes))
    if has_high_failure_rate(outcomes):
        logger.error("Job %s | most documents failed for a temporary reason: %s", crawl_job_id, dict(outcomes))


async def _crawl_document(self, crawl_job_id, link, known, downloader, deadline) -> DocumentResult:
    try:
        document = await self._fetch(link, downloader, deadline.timeout(self._settings.document_timeout_seconds))
    except DocumentError as error:
        return await self._handle_failure(known, link, error)
    except Exception as error:
        logger.exception("Job %s | unexpected error while processing document %s", crawl_job_id, link.url)
        return await self._handle_failure(known, link, DocumentError(repr(error), transient=True))

    content = to_page_content(document)
    decision = decide_storage(known, link.url, content.hash)
    return await self._store(crawl_job_id, link, content, decision)


async def _fetch(self, link, downloader, deadline) -> ExtractedDocument:
    downloaded = await downloader.download(link.url, deadline.timeout(self._settings.document_timeout_seconds))
    try:
        document_format = check_file(downloaded, link.format, self._settings.max_unpacked_bytes)
        return await extract_in_child_process(downloaded.path, document_format, self._settings.extraction,
                                              deadline.timeout(self._settings.document_timeout_seconds))
    finally:
        downloaded.path.unlink(missing_ok=True)
```

- `DocumentResult(outcome, stored_page: CrawlPageKey | None)`: funkce **vrací**, co se stalo; index `known`
  a počty mění jen smyčka. `stored_page` je vyplněné při CREATE **i** UPDATE, aby index znal nový hash
  (jinak by druhý odkaz se stejným novým obsahem ve stejném běhu vytvořil duplikát).
- `_store` je jeden `match decision.action` se třemi větvemi (create / update / mark seen).
- `_handle_failure`: transient + existující záznam → `mark_as_seen` (pravidlo v1); vrací `DocumentResult`.
- Řazení je stabilní: nové dokumenty dopředu, jinak pořadí z webu. Nevýhoda: změnu obsahu už uloženého dokumentu
  zachytí crawler až v běhu, kdy se na něj dostane řada; mezitím se označuje jako viděný a nezmizí.
- `has_high_failure_rate(outcomes)`: `FAILED_TRANSIENT` je víc než polovina zpracovaných dokumentů (bez
  `SKIPPED_LIMIT`). Počítají se jen dočasné chyby (prostředí, síť, chyba v kódu); 404 a rozbité soubory jsou
  chyba webu, ne naše. **Jen ERROR v logu, job dál končí `CRAWLED`** (rozhodnutí 9).
- `Deadline` (konec časového rozpočtu, `passed()`, `timeout(max_seconds)`), `Outcome`, `DocumentResult`
  a `has_high_failure_rate` jsou malé věci v souboru orchestrátoru; jinde se nepoužívají.
- `self._settings` je `DocumentCrawlSettings` (v souboru orchestrátoru, aby `config.py` nezávisel na `app/document`), sestavený jednou v
  `get_document_crawler_service()` z `get_settings()`.

### 5.9 `crawler_service.py`

- `BLOCKED_ASSET_EXTENSIONS` = média + archivy + **`DOCUMENT_EXTENSIONS` z `formats.py`**. Dnes tam chybí `md`
  a `csv`; BFS by je jinak otevřel v Chromiu a uložil podruhé jako stránku.
- `DocumentLinkCollector` předává `list[DocumentLink]` místo `list[str]`.
- **Dokumenty nesmí ohrozit HTML crawl** (v kódu v1 to dnes neplatí):
  - Sběr odkazů v `process_result` je v `try/except`: při chybě se zaloguje a odkazy z té stránky se přeskočí.
    Dnes by výjimka ukončila celé procházení webu.
  - Volání `DocumentCrawlerService.crawl` je ve vlastním `try/except`: při jakékoli chybě (např. DB v
    `find_keys` nebo v `mark_as_seen` mimo ochranu jednoho dokumentu) se zaloguje a job **i tak** skončí
    `mark_as_crawled`. Dnes by skončil `CRAWLING_FAILED` a API by nezpracovalo ani HTML stránky.
  - Obojí jako dvě malé metody (`_collect_document_links`, `_crawl_documents`), aby `crawl_site` zůstal čitelný.
- **Vypínač** `CRAWL_DOCUMENTS` (default `true`): `crawl_documents = settings.crawl_documents and max_pages > 1`.
  S `false` běží crawler přesně jako dnešní produkce; jde přepnout v ConfigMapě bez nového image.

### 5.10 `CrawlPageService` / domain / repozitář

- `update_document(crawl_page_id, content: PageContent) -> None`: jen zapíše, nerozhoduje (rozhodnutí je v 5.7).
- `create_document(crawl_job_id, url, content: PageContent) -> CrawlPage` a `mark_as_seen` beze změny smyslu.
- Repozitář a `CrawlPage` z v1 beze změny. DB migrace nejsou potřeba.

### 5.11 Konfigurace, závislosti, image

`app/config.py` + README (existující proměnné z v1 zůstávají):

| proměnná | default | účel |
|---|---|---|
| `CRAWL_DOCUMENTS` | `true` | vypínač celého průchodu 2 |
| `MAX_DOCUMENTS` | **1 000** (v1: 200) | dokumentů na běh, sdílí všechny formáty |
| `MAX_DOCUMENT_FAILURES_IN_ROW` | **50** | dočasných chyb po sobě (web nedostupný) → zbytek se nestahuje (12) |
| `DOCUMENTS_TOTAL_TIMEOUT_SECONDS` | **7 200** (2 h, v1: 1 800) | čas na celý průchod 2 |
| `MAX_DOCUMENT_PAGES` | **100** (v1: 300) | stránky PDF **a snímky PPTX**; víc nemá smysl číst, uloží se jen ~50 hustých stran (1) |
| `MAX_DOCUMENT_TABLE_ROWS` | 2 000 | přečtené řádky tabulek v celém dokumentu (XLSX, XLS, ODS, CSV) |
| `MAX_DOCUMENT_CHARACTERS` | **200 000** | text jednoho dokumentu (kredity v API, odůvodnění v 1) |
| `MAX_DOCUMENT_UNPACKED_BYTES` | 104 857 600 (100 MiB) | rozbalená velikost ZIP formátů |

`DOCUMENT_TIMEOUT_SECONDS` platí zvlášť pro stažení a zvlášť pro extrakci (proces extrakce se po něm zabije i s `antiword`), nikdy ne přes 2h limit průchodu. Žádná další proměnná.

**Proč 1 000 dokumentů a 2 h:**
- Lokální test v1 našel na Černošicích 285 PDF už při `MAX_PAGES=100`; produkce prochází až 4 000 stránek.
- Jeden dokument trvá zhruba 5 s (první běh v1: 200 dokumentů za ~18 min), 1 000 dokumentů ≈ 83 min.
- Časový rámec: pod má 8 h (`active-deadline-seconds: 28800` v `chatbot-api`, `application.yaml:105`, produkce
  ho nepřepisuje). Procházení webu v produkci trvá kolem 4 h, s 2 h na dokumenty zbývají 2 h rezerva.
  Samotné procházení webu v crawleru časový limit nemá. Pokud by web procházel přes ~6 h, kryje ho jen pevný limit
  2 h; **logiku „čas podle zbývajícího času jobu“ záměrně nezavádíme** (jednoduchost).

`requirements.txt` (přesné verze se zamknou při implementaci):
`mammoth`, `python-calamine`, `python-pptx`, `odfdo`, `striprtf`, `charset-normalizer` (explicitně,
dnes jen tranzitivně, stejně jako `httpx` ve v1).

`requirements-dev.txt`: `pytest`.

`Dockerfile`:

```dockerfile
RUN apt-get update \
    && apt-get install -y --no-install-recommends antiword tini \
    && rm -rf /var/lib/apt/lists/*
```

`ENTRYPOINT ["/usr/bin/tini", "--"]`: tini jako PID 1 uklidí procesy zabité po timeoutu. Na macOS `antiword` v Homebrew není; testy DOC běží v Dockeru.

## 6. Chyby a výsledky

| Výsledek (`Outcome`) | Kdy | Co s existujícím záznamem |
|---|---|---|
| `CREATED` | nový dokument | – |
| `UPDATED` | stejná URL, nový obsah, který nemá žádný jiný dokument | update obsahu + cleaned sloupců |
| `SEEN` | stejný obsah (podle URL nebo hashe) | `mark_as_seen` |
| `SKIPPED_LIMIT` | vyčerpán `MAX_DOCUMENTS` nebo celkový čas | `mark_as_seen`, pokud existuje |
| `FAILED_TRANSIENT` | timeout, 5xx, 408/425/429, chyba spojení, DNS; **chyby prostředí** při extrakci (chybí `antiword`, timeout, pád nebo zabití procesu extrakce, `MemoryError`); neočekávaná výjimka | `mark_as_seen`, pokud existuje |
| `FAILED_PERMANENT` | 404/410 a ostatní 4xx, robots.txt, velikost, HTML místo dokumentu (status 200), formát nesedí, zip bomba, šifrované, prázdný text, nečitelný text (font PDF bez mapy znaků, který nejde opravit), knihovna dokument nepřečetla | nic (zastará přes `last_seen_at`) |

Hierarchie chyb (`app/exception/document_exceptions.py`): `DocumentError(transient: bool)` → `DownloadError`,
`FileCheckError` (vždy trvalá), `ExtractionError` (transient podle 5.5).

**Proč je HTML místo dokumentu trvalá chyba (jako ve v1):** se statusem 200 jde typicky o smazaný soubor, za který
CMS vrací obecnou stránku, nebo o login. Údržba a ochrana proti botům (Cloudflare) vrací 403/503, ty řeší status.
Kdyby to byla dočasná chyba, smazaný dokument by v chatbotu zůstal navždy.

## 7. Zpětná kompatibilita: HTML crawl musí fungovat jako dnes

Produkce dnes běží na image `0.1.2` (jen HTML). Dokumenty jsou nová funkce **vedle** HTML crawlu a nesmí ho
změnit ani ohrozit.

**Co zůstává beze změny (ověřeno):**
- procházení webu (BFS, filtry, `should_skip_url`, normalizace URL), zpracování HTML stránek
  (`CrawlPageService.process`), hash HTML;
- zápis HTML stránky: nové sloupce `cleaned_markdown_content` a `hash_content_at_cleaning` dostanou `NULL`;
  v DB nemají default, takže je to totéž, co dnes (sloupec chybí v INSERT);
- nerekurzivní job (`MAX_PAGES=1`) dokumenty neřeší;
- `chatbot-api`: pojistka z #231 se týká jen záznamů bez HTML a v produkci už běží.

**Jediná záměrná změna HTML crawlu:** BFS přestane otevírat `.md`, `.markdown` a `.csv` (blokace z
`DOCUMENT_EXTENSIONS`), zpracuje je průchod 2. Na stagingu žádné takové stránky v `crawl_page` nejsou; produkční
DB ověřit dotazem před nasazením.

**Pojistky:**
1. Chyba v dokumentech nikdy neshodí job (5.9, rozhodnutí 9). Selhání jednoho dokumentu se jen zaloguje
   a pokračuje se dál (jako ve v1); selhání celého průchodu 2 se zaloguje a job skončí `CRAWLED`.
2. Vypínač `CRAWL_DOCUMENTS=false` vrátí crawler přesně do dnešního chování, bez nového image.
3. Čas: průchod 2 má pevný limit 2 h; s ~4 h procházení webu zbývají do 8 h limitu podu 2 h rezerva (5.11).

**Záměrné změny chování mimo crawler (ne chyby):**
- Dokumenty spotřebují kredity na obsah. Uživatel blízko limitu může při refreshi narazit na to, že se nové HTML
  stránky nevejdou. Produktové rozhodnutí, případně priorita HTML v API později.
- Chatbot má víc obsahu, odpovědi se mohou změnit.

**Podmínka nasazení:** test se starou verzí (10, krok 9). Stejný web pustit s image `0.1.2` a s novou verzí:
všechny HTML stránky musí vyjít `SEEN` (stejný hash), žádná nesmí přibýt ani se aktualizovat.

## 8. Bezpečnost

- SSRF, robots.txt, limit velikosti a ruční redirecty: beze změny z v1.
- Zip bomba: `check_unpacked_size` před otevřením ZIP formátů (deklarované velikosti). Proti „nafouknutým“ tabulkám
  limity řádků a sloupců při čtení (5.5).
- XML: `python-calamine` parsuje v Rustu (bez Python XML parserů). `python-pptx`, `odfdo` a `mammoth` přes `lxml` 5.4, které externí
  entity ve výchozím stavu nenačítá (ověřeno).
- `antiword`: seznam argumentů bez shellu, soubor je náš tempfile.
- Extrakce běží v samostatném procesu (12): tvrdý timeout, vlastní paměťový limit, prostředí bez hesel k DB.
  Není to bezpečnostní hranice (stejný uživatel), ale pád, zaseknutí nebo vyčerpání paměti zasáhne jen jeden dokument.

## 9. Testy

Unit testy (`tests/`, pytest) jen pro čisté části, bez DB a sítě:

| Test | Co ověřuje |
|---|---|
| `test_formats.py` | `format_from_url`: přípona v cestě, v query (`e_download.php?file=…&original=…`), velká písmena, neznámá přípona; `FORMAT_SPECS` a `EXTRACTORS` mají stejné formáty |
| `test_links.py` | dedup podle `normalize_url`, zachování původní URL, `should_skip_url`, `is_technical_file` (`robots.txt`, `/.well-known/`) |
| `test_failure_rate.py` | `has_high_failure_rate` (`SKIPPED_LIMIT` a trvalé chyby se nepočítají) |
| `test_file_check.py` | `detect_signature` pro všechny rodiny (RTF před TEXT), `resolve_format` (`.doc` s RTF → RTF, `.doc` se ZIP → chyba), HTML místo dokumentu, zip bomba (ZIP vytvořený v testu) |
| `test_pdf.py` | text a titulek fixture PDF, `readable_text` (spojení rozdělených slov, konce řádků, nečitelné znaky), limit stránek, rozbité PDF |
| `test_child_process.py` | výstup, timeout, zabití programů spuštěných dítětem, pád na signál, chybový exit |
| `test_isolation.py` | stejný výsledek jako bez podprocesu, zachování klasifikace chyb, timeout = dočasná, prostředí bez hesel, paměťový limit (Linux) |
| `test_large_tables.py` | ODS s `number-rows-repeated="1048570"` se přečte rychle jako malá tabulka; XLSX s buňkami v `XFD1` a `A1048576` skončí rychle trvalou `ExtractionError`; limit řádků na dokument (soubory vytvořené v testu) |
| `test_public_host.py` | IP literály z v1 smoke testu (`127.0.0.1`, `169.254.169.254`, `::ffff:10.0.0.1`) |
| `test_tables.py` | `format_cell`, `normalize_rows` (prázdné řádky a sloupce, limit), escapování `\|` v `table_to_markdown` |
| `test_text.py` | `decode_text` pro UTF-8, UTF-8 s BOM, cp1250; `clean_text`; `shorten` |
| `test_extractors.py` | každý formát: fixture → text obsahuje „Poplatek za psa činí 500 Kč“ (diakritika!) |
| `test_storage_decision.py` | 4 větve `decide_storage` |

Fixtures v `tests/fixtures/`: malé soubory (jednotky kB) s českým textem, vytvořené jednou v LibreOffice
(DOC a XLS přes „Uložit jako“). Test DOC se přeskočí, když `antiword` není nainstalovaný (běží v Dockeru).

Orchestrace a DB se testují ručně jako ve v1.

## 10. Implementační kroky

Každý krok = jeden commit, po každém funguje celý job.

1. **Přestavba v1 bez změny chování.** Kostra a všechny společné části:
   - `formats.py` (zatím jen PDF), `links.py`, `downloader.py`, `public_host.py`, `file_check.py`
   - `document_exceptions.py`
   - `extraction/` s `model.py` a `text.py` (`clean_text` = `_clean` z v1, **zatím bez `shorten`**) a jen PDF
   - `page_content.py`, `storage_decision.py`, nový `DocumentCrawlerService` (včetně řazení nových dokumentů
     dopředu a ERROR při vysoké chybovosti), úprava `CrawlPageService`
   - **pojistky z 7:** ošetření chyb kolem sběru odkazů a kolem celého průchodu 2, vypínač `CRAWL_DOCUMENTS`
   - **všechny** nové limity a nové defaulty (`MAX_DOCUMENTS` 1 000, 2 h, `MAX_DOCUMENT_PAGES` 100) v `config.py`,
     README a `requirements-dev.txt`. Snížení stran na 100 nemění text PDF z lokálního testu (nejdelší má 44 stran).
   - blokace v BFS odvozená z `DOCUMENT_EXTENSIONS`
   - testy pro tyto části (původně včetně `test_pdf_parity.py`; parita s v1 padla v 12, PDF nebylo nikde nasazené)

   **Kontrola:** lokální běh na jobu `019ccd98-…` dá 285 PDF ve stavu `SEEN` a žádný nový ani aktualizovaný
   záznam.
2. **Limit délky textu** (`shorten`, `MAX_DOCUMENT_CHARACTERS`). Samostatně, protože jako jediný mění hash
   (jen u dokumentů delších než limit, ty se jednou aktualizují).
3. `tables.py` + **TXT, MD, CSV** a `is_technical_file` v `links.py`.
4. **DOCX, ODT**.
5. **XLSX, XLS, ODS** jednou knihovnou (`extract_spreadsheet`, `Sheet`, `sheets_to_document`, `test_large_tables.py`).
6. **PPTX, RTF.**
7. **DOC** + `catdoc` v Dockerfile (v 12 nahrazen `antiword`).

   Od kroku 3 přidává každý krok jen řádky do `FORMAT_SPECS` a `EXTRACTORS`, extractor, jeho testy a závislost
   v `requirements.txt`. Blokace v BFS se upraví sama, protože se odvozuje z tabulky. Job funguje po každém
   commitu.
8. README: přehled podporovaných formátů.
9. Ruční test na `mestocernosice.cz` (má DOC, XLS, XLSX, DOCX, RTF i PDF):
   - text dokumentů v `crawl_page`, druhý běh nevytvoří duplikáty, nové dokumenty se zpracují dřív než uložené
   - job s `MAX_PAGES=1` dokumenty nestahuje, s `CRAWL_DOCUMENTS=false` také ne
   - simulovaná chyba průchodu 2 (např. vyhozená výjimka) → job přesto `CRAWLED`
   - **test se starou verzí (7):** HTML stránky z běhu `0.1.2` a nové verze se shodují (vše `SEEN`)
   - délka průchodu 2 a počet `SKIPPED_LIMIT` v logu

   Pak end-to-end v API a na stagingu změřit, kolik trvá procházení největšího webu + průchod 2.

## 11. Mimo rozsah v2

- ZIP archivy, ODP, EPUB, XML/JSON, obrázky a OCR naskenovaných PDF.
- Odkazy bez přípony (rozhodnutí podle `Content-Type`), odkazy na cizí domény (Google Drive, CDN).
- Název souboru z URL (`original=Metodika_….doc`) jako titulek do summary: levné zlepšení vyhledávání, případně v3.
- Sloupec `content_type` v `crawl_page`, `ETag`/`Last-Modified` při refreshi, upgrade crawl4ai.
- **Archivy starých dokumentů** (Černošice: zpravodaje od 2016, 24 milionů znaků): spotřebují kredity a staré
  informace (ceny, termíny) můžou zhoršit odpovědi chatbota. Řešení (např. preferovat novější dokumenty, vyloučit
  archivní sekce webu) je produktové rozhodnutí, sledovat po nasazení.

## 12. Změny po ručním testu (prosinec 2026)

Ruční test na mestocernosice.cz (99 stránek, 44 dokumentů) ukázal dva problémy kvality. Řešení prověřilo
30 nezávislých researcherů (10 na bod, každý jiným úhlem); nikdo nebyl proti, úpravy jsou zapracované.

1. **DOC: `antiword` místo `catdoc`.** `catdoc` u 4 z 16 DOC vypsal binární smetí a u jednoho ztratil 63 % textu.
   `antiword -m UTF-8.txt -w 0` měl na stejných souborech 100 % slov (proti LibreOffice) a žádné smetí; na 223
   souborech z korpusů Apache POI/Tika přesnost 0,945 proti 0,887. `catdoc` je z image pryč: na Ubuntu noble má
   neopravené CVE-2024-54028 (poškození haldy na cestě pro DOC). Bez záložní varianty (rozhodnutí): `antiword`
   nepřečte velmi krátké DOC (WordDocument stream pod 4 KiB, cca do 250 znaků) a část Word 6/95; ty končí jako
   trvalá chyba. Nevrací záhlaví, zápatí a komentáře.
2. **PDF: `pypdfium2` místo `pypdf`.** `pypdf` (i 7.4.2) dělí česká slova u PDF s nevloženými fonty („Redak ční
   rada Informa čních list ů“). PDFium ne, navíc spojí slova rozdělená na konci řádku (značka U+FFFE) a je
   10–20× rychlejší (40stránkový zpravodaj 0,22 s proti 2,96 s). Shoda textu s v1 padla: PDF nebylo nasazené.
   Vzácně spojí i složeninu na konci řádku („AQUA-CONSULT“ → „AQUACONSULT“, ~1 %).
3. **Extrakce v podprocesu** (`isolation.py`, `worker.py`, `child_process.py`). Vlákno z `asyncio.to_thread` nejde
   zastavit: zaseknutý parser (např. mammoth 220 s na legálním 0,3 MiB DOCX) by držel job až do limitu podu 8 h
   a job by nikdy nebyl CRAWLED. PDFium navíc nesnese souběžná volání a nemá limit na rozbalená data. Proto:
   - jeden krátký proces na dokument (`python -m app.document.extraction.worker`), požadavek a odpověď v JSON;
   - vlastní skupina procesů, po timeoutu se zabije celá (i `antiword`); tini jako PID 1 uklidí zombie;
   - `RLIMIT_DATA` 2 GiB v procesu (jen Linux): bez něj by na cgroup v2 vyčerpání paměti zabilo celý kontejner;
   - prostředí jen `PATH`, `HOME`, `LC_ALL`, `PYTHONPATH`, bez hesel k DB;
   - extraktory se importují až pro svůj formát (`EXTRACTORS` obsahuje jména modulů); `crawl4ai.html2text`
     nahradil `markdownify`, jinak by start procesu stál 2–7 s. Režie je ~0,05–0,3 s na dokument;
   - **timeout, pád i zabití procesu = dočasná chyba** (rozhodnutí): uložená verze zůstane. Opakovaně padající
     dokument stojí nejvýš `DOCUMENT_TIMEOUT_SECONDS` na refresh a je vidět v logu.
   - Zvážená a zamítnutá varianta: `multiprocessing` s forkserverem (~30 ms), v Pythonu 3.12 se ale tiše nenačte
     předem (gh-98552) a výjimky by musely přecházet mezi procesy.
4. Údržba: `pypdfium2` je zafixované; aktualizovat vědomě (cca měsíčně, PDFium dostává bezpečnostní opravy) a počítat
   s tím, že změní text a hash všech PDF.
5. **Pojistka proti výpadku webu.** Při plném testu web přestal odpovídat (TLS spojení zavřené už při navazování)
   a všech 994 dokumentů selhalo dočasnou chybou; průchod by web zkoušel až 2 h. Po `MAX_DOCUMENT_FAILURES_IN_ROW`
   (50) dočasných chybách po sobě se zbylé dokumenty nestahují a jen se označí jako viděné, jako při limitu
   `MAX_DOCUMENTS`. Úspěch i trvalá chyba (např. 404 – server odpovídá) počítadlo nulují. Při výpadku to je ~5 min.
