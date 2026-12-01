import os
import re
import json
import time
from datetime import date, datetime, timedelta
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
DEFAULT_SYNOPSIS = "In programmazione nelle sale d'essai dell'area fiorentina."

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.5",
}

CINEMAS = [
    {
        "id": "astra",
        "name": "Cinema Astra",
        "shortName": "Astra",
        "address": "Piazza Cesare Beccaria 9, Firenze",
        "shopUrl": urlunsplit(("https", "stensen.org", "/cinema-astra/", "", "")),
        "followLinkText": ("cinema astra", "programma"),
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

MONTH_MAP = {
    "gen": 1, "feb": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6,
    "lug": 7, "ago": 8, "set": 9, "ott": 10, "nov": 11, "dic": 12,
}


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


def filter_named_awards(raw_awards: str):
    """
    Keeps ONLY awards/nominations that explicitly name a prize (e.g. Oscar, BAFTA, Golden Globe).
    Strips generic OMDb counts like '1 win total', '2 nominations total', '3 wins & 4 nominations total'.
    """
    if not raw_awards:
        return None
    text = str(raw_awards).strip()
    if not text or text.upper() == "N/A":
        return None

    # Split into sentences and remove any generic count-only sentence
    generic_re = re.compile(
        r"^(?:Another\s+)?\d+\s+(?:wins?|nominations?)(?:\s*(?:&|and)\s*\d+\s+(?:wins?|nominations?))?(?:\s+total)?\.?$",
        flags=re.IGNORECASE,
    )
    named_parts = []
    for part in re.split(r"\.\s*", text):
        p = part.strip(" .")
        if not p:
            continue
        if generic_re.match(p):
            continue
        named_parts.append(p)

    if not named_parts:
        return None
    return ". ".join(named_parts)


def call_gemini_text(prompt: str, json_mode: bool = False) -> str:
    global ACTIVE_GEMINI_ENDPOINT
    if not GEMINI_API_KEY:
        return ""

    candidates = [ACTIVE_GEMINI_ENDPOINT] if ACTIVE_GEMINI_ENDPOINT else get_candidate_gemini_models()

    for api_ver, model_name in candidates:
        url = gemini_url(api_ver, f"models/{model_name}:generateContent")
        gen_cfg = {"temperature": 0.1}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }

        for attempt in range(2):
            try:
                status, body = http_request(url, method="POST", payload=payload, timeout=40)
                if status in (429, 503) and attempt == 0:
                    time.sleep(6)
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
                    if not ACTIVE_GEMINI_ENDPOINT:
                        ACTIVE_GEMINI_ENDPOINT = (api_ver, model_name)
                        print(f"[INFO] Modello Gemini selezionato: {api_ver}/{model_name}")
                    return parts[0]["text"].strip()
                else:
                    if ACTIVE_GEMINI_ENDPOINT == (api_ver, model_name):
                        ACTIVE_GEMINI_ENDPOINT = None
                    break
            except Exception:
                if ACTIVE_GEMINI_ENDPOINT == (api_ver, model_name):
                    ACTIVE_GEMINI_ENDPOINT = None
                break

    return ""


def translate_synopsis_to_italian(english_plot: str, title: str) -> str:
    if not english_plot or not GEMINI_API_KEY:
        return english_plot
    prompt = (
        f"Traduci in italiano naturale e scorrevole questa breve sinossi del film '{title}'. "
        "Restituisci SOLO il testo tradotto in 2-3 frasi, senza virgolette né introduzioni:\n\n"
        f"{english_plot[:1200]}"
    )
    translated = call_gemini_text(prompt, json_mode=False)
    return translated.strip(" \"“”") if translated else english_plot


class FallbackHTMLCleaner(HTMLParser):
    """Used only if Playwright is unavailable."""
    SKIP_TAGS = {"script", "style", "svg", "noscript", "footer", "nav"}

    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.skip_depth = 0
        self.lines = []
        self.links = []
        self._cur_href = None
        self._cur_link_text = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        if t in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if t == "a":
            href = amap.get("href", "").strip()
            if href and not href.startswith(("#", "javascript:")):
                self._cur_href = urljoin(self.base_url, href)
                self._cur_link_text = []
        elif t in {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "br", "article", "section"}:
            self.lines.append("\n")
        elif t in {"span", "strong", "b", "em", "time"}:
            self.lines.append(" ")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in self.SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if self.skip_depth == 0 and t == "a" and self._cur_href:
            self.links.append((self._cur_href, " ".join(self._cur_link_text).strip()))
            self._cur_href = None
            self._cur_link_text = []

    def handle_data(self, data):
        if self.skip_depth > 0:
            return
        s = data.strip()
        if s:
            self.lines.append(s + " ")
            if self._cur_href is not None:
                self._cur_link_text.append(s)

    def get_text(self) -> str:
        return "\n".join(
            re.sub(r"\s+", " ", ln).strip()
            for ln in "".join(self.lines).splitlines()
            if len(ln.strip()) > 1
        )


def render_all_cinemas_with_playwright(cinemas: list) -> dict:
    results = {}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[INFO] Playwright non installato, uso fallback HTTP statico.")
        return results

    js_extract = """() => {
        document.querySelectorAll('span, a, strong, time, td, li').forEach(el => {
            el.insertAdjacentText('beforebegin', ' ');
            el.insertAdjacentText('afterend', ' ');
        });
        const links = Array.from(document.querySelectorAll('a[href]')).map(a => ({
            href: a.href,
            text: (a.innerText || '').trim()
        }));
        const ticketLinks = links
            .filter(l => /webtic|liveticket|boxol|18tickets|dice\\.fm/i.test(l.href))
            .slice(0, 15)
            .map(l => `BIGLIETTERIA: ${l.text} -> ${l.href}`);
        return {
            text: document.body ? document.body.innerText : '',
            links: links,
            tickets: ticketLinks.join('\\n')
        };
    }"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            locale="it-IT",
            timezone_id="Europe/Rome",
            user_agent=HTTP_HEADERS["User-Agent"],
            viewport={"width": 1366, "height": 900},
        )
        page = context.new_page()

        for cinema in cinemas:
            collected = []
            visited = set()
            urls = list(cinema.get("scrapeUrls", []))
            follow_tokens = cinema.get("followLinkText")

            i = 0
            while i < len(urls):
                u = urls[i]
                i += 1
                if u in visited:
                    continue
                visited.add(u)
                try:
                    page.goto(u, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(3500)
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
                    page.wait_for_timeout(1000)
                    data = page.evaluate(js_extract)
                    txt = re.sub(r"[ \t]+", " ", data.get("text", ""))
                    txt = "\n".join(ln.strip() for ln in txt.splitlines() if len(ln.strip()) > 1)
                    if data.get("tickets"):
                        txt = data["tickets"] + "\n" + txt
                    if len(txt) > 150:
                        collected.append(f"--- FONTE: {u} ---\n{txt[:32000]}")

                    if follow_tokens and len(visited) == 1:
                        for lk in data.get("links", []):
                            combined = (lk.get("text", "") + " " + lk.get("href", "")).lower()
                            if all(tok in combined for tok in follow_tokens):
                                target = lk.get("href", "")
                                if target.startswith("http") and target not in visited and target not in urls:
                                    urls.insert(i, target)
                                    break
                except Exception as exc:
                    print(f"[WARN] Playwright errore su {u}: {exc}")

            results[cinema["id"]] = "\n\n".join(collected)[:50000]

        browser.close()
    return results


def fetch_fallback_text(cinema: dict) -> str:
    chunks = []
    for url in cinema.get("scrapeUrls", []):
        try:
            st, html = http_request(url, timeout=20)
            if st < 400 and html:
                cleaner = FallbackHTMLCleaner(url)
                cleaner.feed(html)
                txt = cleaner.get_text()
                if len(txt) > 150:
                    chunks.append(txt[:32000])
        except Exception as exc:
            print(f"[WARN] Fallback HTTP fallito su {url}: {exc}")
    return "\n\n".join(chunks)[:50000]


def parse_spazio_alfieri_deterministic(page_text: str, today_rome: date, shop_url: str) -> list:
    shows = []
    cal_idx = page_text.lower().find("calendario / cinema")
    target = page_text[cal_idx:] if cal_idx >= 0 else page_text

    cur_year = today_rome.year
    cur_month = today_rome.month

    header_re = re.compile(
        r"(?:(Gen|Feb|Mar|Apr|Mag|Giu|Lug|Ago|Set|Ott|Nov|Dic)[a-z]*\s+(20\d{2})\s+)?"
        r"(\d{1,2})\s+(?:Lun|Mar|Mer|Gio|Ven|Sab|Dom)\s*@\s*\d{1,2}:\d{2}\s*(?:am|pm)",
        flags=re.IGNORECASE,
    )
    matches = list(header_re.finditer(target))
    for idx, m in enumerate(matches):
        m_name, y_str, d_str = m.group(1), m.group(2), m.group(3)
        if m_name:
            cur_month = MONTH_MAP.get(m_name[:3].lower(), cur_month)
        if y_str:
            cur_year = int(y_str)
        day_num = int(d_str)
        try:
            show_date = date(cur_year, cur_month, day_num)
        except ValueError:
            continue

        if show_date < today_rome:
            continue

        start_pos = m.end()
        end_pos = matches[idx + 1].start() if idx + 1 < len(matches) else min(len(target), start_pos + 600)
        block = target[start_pos:end_pos].split("©")[0].strip()

        for part in re.split(r";|\n", block):
            part = part.strip()
            if not part:
                continue
            tm = re.search(r"^(.*?)[,\s]+(\d{1,2})[.:](\d{2})(.*)$", part)
            if not tm:
                continue
            raw_t = tm.group(1).strip(" ,–-|")
            hh, mm = int(tm.group(2)), int(tm.group(3))
            if not raw_t or not (0 <= hh <= 23 and 0 <= mm <= 59):
                continue
            ver = "V.O. Sott. Ita" if re.search(r"vos|v\.o|sub|sott", part, re.I) else "Italiano"
            shows.append({
                "title": raw_t,
                "date": show_date.strftime("%Y-%m-%d"),
                "time": f"{hh:02d}:{mm:02d}",
                "version": ver,
                "ticketUrl": shop_url,
            })
    return shows


def parse_grotta_deterministic(page_text: str, today_rome: date, shop_url: str) -> list:
    shows = []
    slot_re = re.compile(
        r"(Oggi|(?:Lun|Mar|Mer|Gio|Ven|Sab|Dom)[a-z]*\s*\d{1,2}/\d{1,2})\s*(\d{1,2}:\d{2})\s*·\s*SALA\s*\d+",
        flags=re.IGNORECASE,
    )
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    skip_titles = {
        "programmazione settimanale", "tutti i giorni", "acquisto rapido",
        "seleziona film", "news & eventi", "altri orari"
    }

    for i, ln in enumerate(lines):
        slots = list(slot_re.finditer(ln))
        if not slots:
            continue
        movie_title = None
        for back in range(i - 1, max(-1, i - 5), -1):
            cand = lines[back].strip()
            low = cand.lower()
            if low in skip_titles:
                continue
            if re.match(r"^\d+\s*min\b", low):
                continue
            if slot_re.search(cand):
                break
            if len(cand) >= 2:
                movie_title = cand
                break

        if not movie_title:
            continue

        for sl in slots:
            day_tok = sl.group(1).strip()
            time_tok = sl.group(2).strip()
            if day_tok.lower().startswith("oggi"):
                d_obj = today_rome
            else:
                dm = re.search(r"(\d{1,2})/(\d{1,2})", day_tok)
                if not dm:
                    continue
                dd, mm = int(dm.group(1)), int(dm.group(2))
                yr = today_rome.year
                if mm < today_rome.month - 6:
                    yr += 1
                try:
                    d_obj = date(yr, mm, dd)
                except ValueError:
                    continue

            if d_obj < today_rome:
                continue

            hh, mi = [int(x) for x in time_tok.split(":")]
            ver = "V.O. Sott. Ita" if re.search(r"v\.?\s*o|sub|sott", movie_title, re.I) else "Italiano"
            shows.append({
                "title": movie_title,
                "date": d_obj.strftime("%Y-%m-%d"),
                "time": f"{hh:02d}:{mi:02d}",
                "version": ver,
                "ticketUrl": shop_url,
            })
    return shows


def get_candidate_gemini_models() -> list:
    skip_tokens = ("2.5", "2.0", "1.5", "image", "tts", "audio", "omni", "embedding", "vision", "robotics", "computer-use")
    lite_models = []
    other_flash = []

    try:
        status, body = http_request(gemini_url("v1beta", "models"), timeout=15)
        if status < 400:
            for m in json.loads(body).get("models", []):
                name = m.get("name", "").replace("models/", "")
                methods = m.get("supportedGenerationMethods", [])
                low = name.lower()
                if "generateContent" not in methods or "flash" not in low:
                    continue
                if any(tok in low for tok in skip_tokens):
                    continue
                if "preview" in low or "exp" in low or "latest" in low:
                    continue
                if "lite" in low:
                    lite_models.append(("v1beta", name))
                else:
                    other_flash.append(("v1beta", name))
    except Exception:
        pass

    lite_models.sort(key=lambda p: (0 if "3.5-flash-lite" in p[1] else 1, p[1]))
    ordered = lite_models + other_flash
    if not ordered:
        ordered = [
            ("v1beta", "gemini-3.5-flash-lite"),
            ("v1beta", "gemini-3.6-flash-lite"),
        ]
    return ordered[:4]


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


def build_calendar_reference(today_rome: date) -> str:
    items = []
    for offset in range(16):
        d = today_rome + timedelta(days=offset)
        wd = ITALIAN_WEEKDAYS[d.weekday()]
        items.append(f"{d.strftime('%Y-%m-%d')} = {wd} {d.day:02d}/{d.month:02d}")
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


def extract_showtimes_with_gemini(cinema: dict, page_text: str, today_rome: date) -> list:
    if not GEMINI_API_KEY or not page_text.strip():
        return []

    today_str = today_rome.strftime("%Y-%m-%d")
    cal_ref = build_calendar_reference(today_rome)

    prompt = (
        f"Estrai la programmazione cinematografica per {cinema['name']} ({cinema['address']}).\n"
        f"Data di oggi: {today_str} ({ITALIAN_WEEKDAYS[today_rome.weekday()]}).\n"
        f"Calendario prossimi giorni:\n{cal_ref}\n\n"
        "REGOLE:\n"
        f"- 'Oggi' corrisponde a {today_str}.\n"
        "- Converti date come 'Mar 01/12' o 'Mercoledì 2 dicembre' nel formato YYYY-MM-DD usando il calendario sopra.\n"
        "- Estrai SOLO proiezioni di film con data >= oggi e orario esplicito (HH:MM). Ignora teatro, concerti, libri.\n"
        "- Se il film fa parte di una rassegna (es. 'TI AMO SEAN BAKER 20:30 Un sogno chiamato Florida'), usa il titolo del film ('Un sogno chiamato Florida').\n"
        "- Restituisci SOLO un array JSON con chiavi: "
        '"title", "date" (YYYY-MM-DD), "time" (HH:MM), '
        '"version" ("V.O. Sott. Ita" oppure "Italiano"), '
        f'"ticketUrl" (link biglietti se presente, altrimenti "{cinema["shopUrl"]}").\n\n'
        f"TESTO PAGINA:\n{page_text[:36000]}"
    )

    raw_text = call_gemini_text(prompt, json_mode=True)
    if not raw_text:
        return []
    parsed = parse_json_showtimes(raw_text)
    valid = []
    for raw_item in parsed:
        norm = validate_and_normalize_item(raw_item, today_str, cinema["shopUrl"])
        if norm:
            valid.append(norm)
    return valid


def enrich_movie_metadata(raw_title: str, cache: dict) -> dict:
    clean = clean_italian_title(raw_title)
    key = clean.lower()

    # Reuse cache ONLY if it already has a real synopsis (not the generic fallback)
    if key in cache:
        cached = cache[key]
        cached["awards"] = filter_named_awards(cached.get("awards"))
        if cached.get("synopsis") and cached.get("synopsis") != DEFAULT_SYNOPSIS:
            return cached

    meta = {
        "title": clean,
        "originalTitle": clean,
        "director": "Regia non specificata",
        "year": datetime.now(ROME_TZ).year,
        "duration": 110,
        "country": "Internazionale",
        "imdbRating": None,
        "rottenTomatoes": None,
        "synopsis": DEFAULT_SYNOPSIS,
        "awards": None,
    }

    imdb_id = None
    english_overview = ""
    movie_id = None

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

                    # If Italian synopsis is missing on TMDB, fetch English overview
                    if meta["synopsis"] == DEFAULT_SYNOPSIS:
                        q_en = urlencode({"api_key": TMDB_API_KEY, "language": "en-US"})
                        tmdb_en_url = urlunsplit(("https", "api.themoviedb.org", f"/3/movie/{movie_id}", q_en, ""))
                        st_en, body_en = http_request(tmdb_en_url, timeout=15)
                        if st_en == 200:
                            english_overview = json.loads(body_en).get("overview") or ""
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
                    meta["awards"] = filter_named_awards(omdb.get("Awards"))
                    if not english_overview and omdb.get("Plot") not in (None, "N/A"):
                        english_overview = omdb["Plot"]
        except Exception as exc:
            print(f"[WARN] OMDb errore su '{imdb_id}': {exc}")

    # Guarantee Italian synopsis: translate English overview/plot if Italian TMDB was empty
    if meta["synopsis"] == DEFAULT_SYNOPSIS and english_overview:
        meta["synopsis"] = translate_synopsis_to_italian(english_overview, clean)

    cache[key] = meta
    return meta


def main():
    today_rome = datetime.now(ROME_TZ).date()
    cache = load_json(CACHE_PATH, {})

    if not GEMINI_API_KEY:
        print("[ERROR] GEMINI_API_KEY mancante nei GitHub Secrets.")
        return

    rendered_pages = render_all_cinemas_with_playwright(CINEMAS)

    grouped_movies = {}
    seen_show_ids = set()

    for idx, cinema in enumerate(CINEMAS):
        cid = cinema["id"]
        page_text = rendered_pages.get(cid) or fetch_fallback_text(cinema)
        if not page_text:
            print(f"[WARN] {cinema['name']}: nessun testo scaricato.")
            continue

        shows = []
        if cid == "alfieri":
            shows = parse_spazio_alfieri_deterministic(page_text, today_rome, cinema["shopUrl"])
        elif cid == "grotta":
            shows = parse_grotta_deterministic(page_text, today_rome, cinema["shopUrl"])

        if not shows:
            shows = extract_showtimes_with_gemini(cinema, page_text, today_rome)
            if idx < len(CINEMAS) - 1:
                time.sleep(2)

        print(f"[INFO] {cinema['name']}: estratte {len(shows)} proiezioni valide")

        for item in shows:
            meta = enrich_movie_metadata(item["title"], cache)
            slug = re.sub(r"[^a-z0-9]+", "-", meta["title"].lower()).strip("-") or "film"
            time_compact = item["time"].replace(":", "")
            date_val = item["date"]
            stable_show_id = "-".join([cid, slug, date_val, time_compact])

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
                "cinemaId": cid,
                "date": date_val,
                "time": item["time"],
                "version": item["version"],
                "ticketUrl": item["ticketUrl"],
            })

    if grouped_movies:
        movies_list = []
        for movie in grouped_movies.values():
            movie["showtimes"].sort(key=lambda s: (s["date"], s["time"]))
            movies_list.append(movie)
        movies_list.sort(key=lambda m: (m["showtimes"][0]["date"], m["showtimes"][0]["time"]))

        public_cinemas = [
            {k: v for k, v in c.items() if k not in ("scrapeUrls", "followLinkText")}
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
