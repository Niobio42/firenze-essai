import os
import re
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlunsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
OMDB_API_KEY = os.getenv("OMDB_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

DATA_PATH = "public/data/programmazione.json"
CACHE_PATH = "scripts/cache_film.json"

ROME_TZ = ZoneInfo("Europe/Rome")
ACTIVE_GEMINI_ENDPOINT = None  # tuple: (api_version, model_name)

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.5",
}

# Verified live URLs for Florence independent cinemas (Note: Stensen viale Don Minzoni has suspended screenings for building works; Astra hosts Stensen's programming)
CINEMAS = [
    {
        "id": "astra",
        "name": "Cinema Astra",
        "shortName": "Astra",
        "address": "Piazza Cesare Beccaria 9, Firenze",
        "shopUrl": urlunsplit(("https", "stensen.org", "/cinema-astra/", "", "")),
        "followProgramLink": "cinema-astra",
        "scrapeUrls": [
            urlunsplit(("https", "stensen.org", "/", "", "")),
        ],
    },
    {
        "id": "compagnia",
        "name": "Cinema La Compagnia",
        "shortName": "La Compagnia",
        "address": "Via Cavour 50/r, Firenze",
        "shopUrl": urlunsplit(("https", "www.cinemalacompagnia.it", "/", "", "")),
        "scrapeUrls": [
            urlunsplit(("https", "www.cinemalacompagnia.it", "/programma/", "", "")),
            urlunsplit(("https", "www.cinemalacompagnia.it", "/", "", "")),
        ],
    },
    {
        "id": "alfieri",
        "name": "Spazio Alfieri",
        "shortName": "Spazio Alfieri",
        "address": "Via dell'Ulivo 8, Firenze",
        "shopUrl": urlunsplit(("https", "www.spazioalfieri.it", "/", "", "")),
        "scrapeUrls": [
            urlunsplit(("https", "www.spazioalfieri.it", "/", "", "")),
        ],
    },
    {
        "id": "fiorella",
        "name": "Cinema Fiorella",
        "shortName": "Fiorella",
        "address": "Via Gabriele D'Annunzio 21, Firenze",
        "shopUrl": urlunsplit(("https", "www.cinemap.it", "/firenze/cinema/fiorella-atelier-firenze", "", "")),
        "scrapeUrls": [
            urlunsplit(("https", "www.cinemap.it", "/firenze/cinema/fiorella-atelier-firenze", "", "")),
        ],
    },
    {
        "id": "castello",
        "name": "Cinema Castello",
        "shortName": "Castello",
        "address": "Via Reginaldo Giuliani 374, Firenze",
        "shopUrl": urlunsplit(("https", "www.cinemacastello.it", "/", "", "")),
        "scrapeUrls": [
            urlunsplit(("https", "www.cinemacastello.it", "/", "", "")),
        ],
    },
    {
        "id": "grotta",
        "name": "Multisala Grotta",
        "shortName": "Grotta (Sesto)",
        "address": "Via Antonio Gramsci 387, Sesto Fiorentino",
        "shopUrl": urlunsplit(("https", "www.grotta.it", "/programmazione/", "", "")),
        "scrapeUrls": [
            urlunsplit(("https", "www.grotta.it", "/programmazione/", "", "")),
        ],
    },
]

ITALIAN_WEEKDAYS = [
    "Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"
]


class CinemaHTMLCleaner(HTMLParser):
    """Extracts readable text, spacing inline tags properly, plus JSON-LD, ticketing iframes, and program links."""

    SKIP_TAGS = {"script", "style", "svg", "noscript", "footer", "nav"}
    BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "br", "article", "section", "header", "td", "th"}
    INLINE_SEP_TAGS = {"span", "strong", "b", "em", "i", "time", "small", "label"}
    TICKET_TOKENS = ("webtic", "liveticket", "boxol", "18tickets", "dice.fm", "acquista", "bigliett", "ticket")

    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.skip_depth = 0
        self.in_ld_json = False
        self.ld_buffer = []
        self.pending_ticket_href = None
        self.discovered_links = []
        self.lines = []
        self.extras = []

    def handle_starttag(self, tag, attrs):
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag_l == "script" and "ld+json" in attr_map.get("type", "").lower():
            self.in_ld_json = True
            self.ld_buffer = []
            return

        if tag_l in self.SKIP_TAGS:
            self.skip_depth += 1
            return

        if self.skip_depth > 0:
            return

        if tag_l == "iframe":
            src = attr_map.get("src", "").strip()
            if src:
                full_src = urljoin(self.base_url, src)
                if any(tok in full_src.lower() for tok in self.TICKET_TOKENS):
                    self.extras.append(f"LINK BIGLIETTERIA: {full_src}")

        elif tag_l == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                full_href = urljoin(self.base_url, href)
                self.discovered_links.append(full_href)
                if any(tok in full_href.lower() for tok in self.TICKET_TOKENS):
                    self.pending_ticket_href = full_href
            self.lines.append(" ")

        elif tag_l in self.BLOCK_TAGS:
            self.lines.append("\n")

        elif tag_l in self.INLINE_SEP_TAGS:
            self.lines.append(" | ")

    def handle_endtag(self, tag):
        tag_l = tag.lower()
        if self.in_ld_json and tag_l == "script":
            self.in_ld_json = False
            raw_ld = "".join(self.ld_buffer).strip()
            if raw_ld:
                self.extras.append("JSON-LD:\n" + raw_ld[:8000])
            return

        if tag_l in self.SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return

        if self.skip_depth == 0:
            if tag_l == "a" and self.pending_ticket_href:
                self.lines.append(f" [BIGLIETTI: {self.pending_ticket_href}] ")
                self.pending_ticket_href = None
            elif tag_l in self.INLINE_SEP_TAGS:
                self.lines.append(" ")

    def handle_data(self, data):
        if self.in_ld_json:
            self.ld_buffer.append(data)
            return
        if self.skip_depth > 0:
            return
        stripped = data.strip()
        if stripped:
            self.lines.append(stripped + " ")

    def get_clean_content(self) -> str:
        raw = "".join(self.lines)
        compact_lines = []
        for ln in raw.splitlines():
            # Clean redundant pipe separators while keeping tokens clearly separated
            c = re.sub(r"(?:\s*\|\s*)+", " | ", ln)
            c = re.sub(r"\s+", " ", c).strip(" |")
            if len(c) > 1:
                compact_lines.append(c)
        body = "\n".join(compact_lines)
        prefix = "\n".join(self.extras)
        return (prefix + "\n" + body).strip() if prefix else body


def http_request(url: str, method: str = "GET", payload: dict = None, timeout: int = 25):
    headers = dict(HTTP_HEADERS)
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    req = Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            status = resp.getcode()
            charset = resp.headers.get_content_charset() or "utf-8"
            text = resp.read().decode(charset, errors="replace")
            return status, text
    except HTTPError as err:
        err_body = ""
        try:
            err_body = err.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return err.code, err_body
    except URLError as err:
        raise RuntimeError(f"Errore di rete ({err.reason})") from err


def gemini_url(api_ver: str, path: str) -> str:
    return urlunsplit((
        "https",
        "generativelanguage.googleapis.com",
        f"/{api_ver}/{path.lstrip('/')}",
        urlencode({"key": GEMINI_API_KEY}),
        "",
    ))


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"[WARN] Impossibile leggere {path}: {exc}")
    return default


def clean_italian_title(raw_title: str) -> str:
    title = re.sub(
        r"\((?:v\.?\s*o\.?\s*s?\.?|sott\.?\s*ita.*?|ita|vos|restaurat[oa].*?|4k|versione.*?|a seguire)\)",
        "",
        raw_title,
        flags=re.IGNORECASE,
    )
    # Remove event prefixes like "“Lavorare Stanca” – Sorry We Missed You" or "Rassegna: Titolo"
    for sep in (":", "–", " - ", "|"):
        if sep in title:
            left, right = title.split(sep, 1)
            if any(k in left.lower() for k in (
                "rassegna", "omaggio", "anteprima", "evento", "ciclo",
                "matinée", "lavorare stanca", "ecce pizze", "buio in sala", "ti amo"
            )):
                title = right
            elif any(k in right.lower() for k in ("ospiti in sala", "un mondo da a(ni)mare", "anteprima")):
                title = left
    return re.sub(r"\s+", " ", title).strip(" -–—•:|“”\"")


def fetch_clean_cinema_text(cinema: dict) -> str:
    chunks = []
    seen_urls = set()
    urls_to_visit = list(cinema.get("scrapeUrls", []))
    follow_kw = cinema.get("followProgramLink")

    idx = 0
    while idx < len(urls_to_visit):
        url = urls_to_visit[idx]
        idx += 1
        if url in seen_urls:
            continue
        seen_urls.add(url)
        try:
            status, html = http_request(url, timeout=20)
            if status >= 400 or not html:
                continue
            parser = CinemaHTMLCleaner(url)
            parser.feed(html)
            cleaned = parser.get_clean_content()

            # Automatically follow weekly program post link if present (e.g. stensen.org -> cinema-astra-il-programma-della-settimana)
            if follow_kw and len(seen_urls) == 1:
                for link in parser.discovered_links:
                    low_l = link.lower()
                    if follow_kw in low_l and ("programma" in low_l or "settimana" in low_l):
                        if link not in seen_urls and link not in urls_to_visit:
                            urls_to_visit.insert(idx, link)
                            break

            if len(cleaned) > 200:
                # Keep full page up to 35k chars so schedules in the bottom half (like stensen.org) are never cut off!
                chunks.append(f"--- FONTE: {url} ---\n{cleaned[:35000]}")
        except Exception as exc:
            print(f"[WARN] Connessione fallita su {url}: {exc}")

    return "\n\n".join(chunks)[:55000]


def get_candidate_gemini_models() -> list:
    """Prioritize full reasoning Flash models over '-lite' models so tricky Italian date formats are parsed accurately."""
    skip_tokens = ("image", "tts", "audio", "omni", "embedding", "vision", "robotics", "computer-use")
    full_flash = []
    lite_flash = []
    preview_flash = []

    for api_ver in ("v1beta", "v1"):
        try:
            status, body = http_request(gemini_url(api_ver, "models"), timeout=15)
            if status >= 400:
                continue
            models = json.loads(body).get("models", [])
            for m in models:
                name = m.get("name", "").replace("models/", "")
                methods = m.get("supportedGenerationMethods", [])
                low = name.lower()
                if "generateContent" not in methods or "flash" not in low:
                    continue
                if any(tok in low for tok in skip_tokens):
                    continue
                pair = (api_ver, name)
                if "preview" in low or "exp" in low:
                    preview_flash.append(pair)
                elif "lite" in low:
                    lite_flash.append(pair)
                else:
                    full_flash.append(pair)
        except Exception as exc:
            print(f"[WARN] Lista modelli ({api_ver}) non riuscita: {exc}")

    def prefer_stable_generations(pairs):
        # Put proven 2.5 / 2.0 / 3.5 full flash ahead of brand-new overloaded endpoints
        def sort_key(p):
            api_v, nm = p
            v_Bonus = 0 if api_v == "v1beta" else 1
            if "2.5-flash" in nm:
                gen_rank = 0
            elif "3.5-flash" in nm:
                gen_rank = 1
            elif "2.0-flash" in nm:
                gen_rank = 2
            else:
                gen_rank = 3
            return (v_Bonus, gen_rank, nm)
        return sorted(pairs, key=sort_key)

    ordered = (
        prefer_stable_generations(full_flash)
        + prefer_stable_generations(lite_flash)
        + list(reversed(preview_flash))
    )

    deduped = []
    seen = set()
    for item in ordered:
        if item not in seen:
            seen.add(item)
            deduped.append(item)

    if not deduped:
        deduped = [
            ("v1beta", "gemini-2.5-flash"),
            ("v1beta", "gemini-2.0-flash"),
        ]
    return deduped


def parse_json_showtimes(raw_text: str) -> list:
    cleaned = raw_text.strip()
    if "```" in cleaned:
        match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL)
        if match:
            cleaned = match.group(1).strip()

    data = None
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        arr_match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
        if arr_match:
            try:
                data = json.loads(arr_match.group(0))
            except json.JSONDecodeError:
                data = None

    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for val in data.values():
            if isinstance(val, list):
                return val
    return []


def build_calendar_reference(today_rome) -> str:
    items = []
    for offset in range(16):
        d = today_rome + timedelta(days=offset)
        wd = ITALIAN_WEEKDAYS[d.weekday()]
        items.append(
            f"{d.strftime('%Y-%m-%d')} ({wd} {d.day:02d}/{d.month:02d}, anche scritto {d.month:02d}.{d.day:02d}.{d.year})"
        )
    return "\n".join(items)


def validate_and_normalize_item(item: dict, today_str: str, default_shop: str):
    if not isinstance(item, dict):
        return None
    title = str(item.get("title") or "").strip()
    date_str = str(item.get("date") or "").strip()
    time_str = str(item.get("time") or "").strip().replace(".", ":")

    if not title or len(title) < 2:
        return None
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        return None
    if date_str < today_str:
        return None

    m_time = re.match(r"^(\d{1,2}):(\d{2})$", time_str)
    if not m_time:
        return None
    hh, mm = int(m_time.group(1)), int(m_time.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    norm_time = f"{hh:02d}:{mm:02d}"

    ver_raw = str(item.get("version") or "Italiano").strip()
    version = "V.O. Sott. Ita" if re.search(r"v\.?\s*o|vos|orig|sub|sott", ver_raw, re.I) else "Italiano"

    ticket_url = str(item.get("ticketUrl") or "").strip()
    if not ticket_url.startswith("http"):
        ticket_url = default_shop

    return {
        "title": title,
        "date": date_str,
        "time": norm_time,
        "version": version,
        "ticketUrl": ticket_url,
    }


def extract_showtimes_with_gemini(cinema: dict, page_text: str, today_rome) -> list:
    global ACTIVE_GEMINI_ENDPOINT
    if not GEMINI_API_KEY or not page_text.strip():
        return []

    today_str = today_rome.strftime("%Y-%m-%d")
    cal_ref = build_calendar_reference(today_rome)

    prompt = (
        f"Sei un estrattore rigoroso della programmazione cinematografica per {cinema['name']} ({cinema['address']}).\n"
        f"OGGI a Firenze è: {today_str} ({ITALIAN_WEEKDAYS[today_rome.weekday()]}).\n\n"
        f"TABELLA DI CONVERSIONE DATE (prossimi 16 giorni):\n{cal_ref}\n\n"
        "ISTRUZIONI FONDAMENTALI SUI FORMATI DEI CINEMA FIORENTINI:\n"
        f"1. Se trovi la parola 'Oggi' seguita da un orario (es. 'Oggi | 19:00' o 'Oggi19:00'), usa la data {today_str}.\n"
        "2. Se trovi abbreviazioni come 'Mar 01/12 | 21:15', 'Mer 02/12 | 19:00', 'Gio 10/12', convertile usando la tabella sopra in YYYY-MM-DD.\n"
        "3. ATTENZIONE a Spazio Alfieri: nella sezione 'Calendario / Cinema' i numeri '01 Mar @ 12:51 pm' indicano Giorno 01 Martedì (l'ora in am/pm è solo il timestamp di pubblicazione del post, IGNORALA!). Gli orari veri dei film sono scritti nel testo subito dopo in formato 24h col punto, separati da punto e virgola, es: 'Il canto della foresta, 15.45 (ita); Sorry We Missed You, 17.30 (ita); La ballata del re delle api, 21.15 (vos)'. Estrai SOLO i film che hanno un orario numerico esplicito.\n"
        "4. ATTENZIONE a Cinema Astra / Stensen: nella griglia settimanale i blocchi ripetuti 'CINEMA ASTRA: IL PROGRAMMA DELLA SETTIMANA' corrispondono in ordine ai giorni della settimana corrente (da Lunedì a Domenica) o alle date indicate. Se un evento è una rassegna (es. 'TI AMO SEAN BAKER | 20:30 | Un sogno chiamato Florida'), il titolo del film è 'Un sogno chiamato Florida'.\n"
        "5. Estrai SOLO proiezioni cinematografiche con data >= oggi e con orario esplicito. Ignora teatro, concerti, presentazioni libri.\n"
        "6. Restituisci ESCLUSIVAMENTE un array JSON di oggetti con queste chiavi:\n"
        '   - "title": titolo del film\n'
        '   - "date": "YYYY-MM-DD"\n'
        '   - "time": "HH:MM" (formato 24h)\n'
        '   - "version": "V.O. Sott. Ita" (se vos / versione originale / sott. ita) oppure "Italiano"\n'
        f'   - "ticketUrl": link diretto acquisto se presente, altrimenti "{cinema["shopUrl"]}"\n\n'
        f"TESTO PAGINA:\n{page_text}"
    )

    candidates = [ACTIVE_GEMINI_ENDPOINT] if ACTIVE_GEMINI_ENDPOINT else get_candidate_gemini_models()

    for idx, (api_ver, model_name) in enumerate(candidates):
        url = gemini_url(api_ver, f"models/{model_name}:generateContent")
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        if api_ver == "v1beta":
            payload["generationConfig"] = {
                "responseMimeType": "application/json",
                "temperature": 0.1,
            }
        else:
            payload["generationConfig"] = {"temperature": 0.1}

        for attempt in range(2):
            try:
                status, body = http_request(url, method="POST", payload=payload, timeout=45)
                if status == 429 and attempt == 0:
                    print(f"[INFO] Rate limit su {model_name}, attendo 12s e riprovo...")
                    time.sleep(12)
                    continue
                if 200 <= status < 300:
                    resp_json = json.loads(body)
                    parts = (
                        resp_json.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [])
                    )
                    if not parts or "text" not in parts[0]:
                        break
                    parsed = parse_json_showtimes(parts[0]["text"])
                    if not ACTIVE_GEMINI_ENDPOINT:
                        ACTIVE_GEMINI_ENDPOINT = (api_ver, model_name)
                        print(f"[INFO] Modello Gemini attivo selezionato: {api_ver}/{model_name}")
                    valid = []
                    for raw_item in parsed:
                        norm = validate_and_normalize_item(raw_item, today_str, cinema["shopUrl"])
                        if norm:
                            valid.append(norm)
                    return valid
                else:
                    msg = body.replace("\n", " ")[:160]
                    print(f"[WARN] {api_ver}/{model_name} HTTP {status}: {msg}")
                    if ACTIVE_GEMINI_ENDPOINT == (api_ver, model_name):
                        ACTIVE_GEMINI_ENDPOINT = None
                    break
            except Exception as exc:
                print(f"[WARN] Eccezione Gemini ({api_ver}/{model_name}) su {cinema['id']}: {exc}")
                if ACTIVE_GEMINI_ENDPOINT == (api_ver, model_name):
                    ACTIVE_GEMINI_ENDPOINT = None
                break

        if idx < len(candidates) - 1:
            time.sleep(1)

    return []


def enrich_movie_metadata(raw_title: str, cache: dict) -> dict:
    clean = clean_italian_title(raw_title)
    key = clean.lower()
    if key in cache:
        return cache[key]

    meta = {
        "title": clean,
        "originalTitle": clean,
        "director": "Regia non specificata",
        "year": datetime.now(ROME_TZ).year,
        "duration": 110,
        "country": "Internazionale",
        "imdbRating": None,
        "rottenTomatoes": None,
        "synopsis": "In programmazione nelle sale d'essai dell'area fiorentina.",
        "awards": None,
    }

    imdb_id = None
    if TMDB_API_KEY:
        try:
            q_search = urlencode({"api_key": TMDB_API_KEY, "query": clean, "language": "it-IT"})
            tmdb_search_url = urlunsplit(("https", "api.themoviedb.org", "/3/search/movie", q_search, ""))
            status, body = http_request(tmdb_search_url, timeout=15)
            if status == 200:
                s = json.loads(body)
                if s.get("results"):
                    movie_id = s["results"][0]["id"]
                    q_det = urlencode({
                        "api_key": TMDB_API_KEY,
                        "language": "it-IT",
                        "append_to_response": "credits,external_ids",
                    })
                    tmdb_det_url = urlunsplit(("https", "api.themoviedb.org", f"/3/movie/{movie_id}", q_det, ""))
                    st_det, body_det = http_request(tmdb_det_url, timeout=15)
                    if st_det == 200:
                        det = json.loads(body_det)
                        if det.get("overview"):
                            meta["synopsis"] = det["overview"]
                        if det.get("original_title"):
                            meta["originalTitle"] = det["original_title"]
                        if det.get("runtime"):
                            meta["duration"] = det["runtime"]
                        if det.get("release_date"):
                            meta["year"] = int(det["release_date"][:4])
                        countries = [c.get("name") for c in det.get("production_countries", []) if c.get("name")]
                        if countries:
                            meta["country"] = " / ".join(countries[:2])
                        directors = [
                            c["name"]
                            for c in det.get("credits", {}).get("crew", [])
                            if c.get("job") == "Director"
                        ]
                        if directors:
                            meta["director"] = ", ".join(directors)
                        imdb_id = det.get("external_ids", {}).get("imdb_id")
        except Exception as exc:
            print(f"[WARN] TMDB errore su '{clean}': {exc}")

    if OMDB_API_KEY and imdb_id:
        try:
            q_omdb = urlencode({"apikey": OMDB_API_KEY, "i": imdb_id})
            omdb_url = urlunsplit(("https", "www.omdbapi.com", "/", q_omdb, ""))
            st_omdb, body_omdb = http_request(omdb_url, timeout=15)
            if st_omdb == 200:
                omdb = json.loads(body_omdb)
                if omdb.get("Response") == "True":
                    if omdb.get("imdbRating") not in (None, "N/A"):
                        meta["imdbRating"] = omdb["imdbRating"]
                    for rating in omdb.get("Ratings", []):
                        if rating.get("Source") == "Rotten Tomatoes":
                            meta["rottenTomatoes"] = rating.get("Value")
                    if omdb.get("Awards") not in (None, "N/A"):
                        meta["awards"] = omdb["Awards"]
        except Exception as exc:
            print(f"[WARN] OMDb errore su '{imdb_id}': {exc}")

    cache[key] = meta
    return meta


def main():
    today_rome = datetime.now(ROME_TZ).date()
    cache = load_json(CACHE_PATH, {})

    if not GEMINI_API_KEY:
        print("[ERROR] GEMINI_API_KEY mancante nei GitHub Secrets.")
        return

    grouped_movies = {}
    seen_show_ids = set()

    for idx, cinema in enumerate(CINEMAS):
        page_text = fetch_clean_cinema_text(cinema)
        if not page_text:
            print(f"[WARN] {cinema['name']}: nessun testo scaricato dalle pagine configurate.")
            continue

        shows = extract_showtimes_with_gemini(cinema, page_text, today_rome)
        print(f"[INFO] {cinema['name']}: estratte {len(shows)} proiezioni valide")

        for item in shows:
            meta = enrich_movie_metadata(item["title"], cache)
            slug = re.sub(r"[^a-z0-9]+", "-", meta["title"].lower()).strip("-") or "film"
            time_compact = item["time"].replace(":", "")
            cinema_id = cinema["id"]
            date_val = item["date"]
            stable_show_id = "-".join([cinema_id, slug, date_val, time_compact])

            if stable_show_id in seen_show_ids:
                continue
            seen_show_ids.add(stable_show_id)

            if slug not in grouped_movies:
                grouped_movies[slug] = {
                    "id": slug,
                    **meta,
                    "showtimes": [],
                }

            grouped_movies[slug]["showtimes"].append({
                "id": stable_show_id,
                "cinemaId": cinema_id,
                "date": date_val,
                "time": item["time"],
                "version": item["version"],
                "ticketUrl": item["ticketUrl"],
            })

        if idx < len(CINEMAS) - 1:
            time.sleep(4)

    if grouped_movies:
        movies_list = []
        for movie in grouped_movies.values():
            movie["showtimes"].sort(key=lambda s: (s["date"], s["time"]))
            movies_list.append(movie)
        movies_list.sort(key=lambda m: (m["showtimes"][0]["date"], m["showtimes"][0]["time"]))

        public_cinemas = [
            {k: v for k, v in c.items() if k not in ("scrapeUrls", "followProgramLink")}
            for c in CINEMAS
        ]
        output = {
            "lastUpdated": datetime.now(ROME_TZ).isoformat(),
            "cinemas": public_cinemas,
            "movies": movies_list,
        }
        os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        with open(DATA_PATH, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)
        print(f"[SUCCESS] Salvati {len(movies_list)} film e {len(seen_show_ids)} proiezioni totali.")
    else:
        print("[WARN] Nessuna proiezione estratta; il file programmazione.json esistente non è stato sovrascritto.")


if __name__ == "__main__":
    main()
