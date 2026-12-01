import os
import re
import json
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")
OMDB_API_KEY = os.getenv("OMDB_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

DATA_PATH = "public/data/programmazione.json"
CACHE_PATH = "scripts/cache_film.json"

ACTIVE_GEMINI_MODEL = None

CINEMAS = [
    {
        "id": "astra",
        "name": "Cinema Astra",
        "shortName": "Astra",
        "address": "Piazza Cesare Beccaria 9, Firenze",
        "shopUrl": "https://stensen.org/cinema-astra/",
        "scrapeUrl": "https://stensen.org/cinema-astra/"
    },
    {
        "id": "compagnia",
        "name": "Cinema La Compagnia",
        "shortName": "La Compagnia",
        "address": "Via Cavour 50/r, Firenze",
        "shopUrl": "https://www.cinemalacompagnia.it/",
        "scrapeUrl": "https://www.cinemalacompagnia.it/programma/"
    },
    {
        "id": "alfieri",
        "name": "Spazio Alfieri",
        "shortName": "Spazio Alfieri",
        "address": "Via dell'Ulivo 8, Firenze",
        "shopUrl": "https://www.spazioalfieri.it/",
        "scrapeUrl": "https://www.spazioalfieri.it/"
    },
    {
        "id": "fiorella",
        "name": "Cinema Fiorella",
        "shortName": "Fiorella",
        "address": "Via Gabriele D'Annunzio 21, Firenze",
        "shopUrl": "https://www.cinemap.it/firenze/cinema/fiorella-atelier-firenze",
        "scrapeUrl": "https://www.cinemap.it/firenze/cinema/fiorella-atelier-firenze"
    },
    {
        "id": "stensen",
        "name": "Fondazione Stensen",
        "shortName": "Stensen",
        "address": "Viale Don Giovanni Minzoni 25/c, Firenze",
        "shopUrl": "https://stensen.org/",
        "scrapeUrl": "https://stensen.org/cinema-stensen/"
    },
    {
        "id": "castello",
        "name": "Cinema Castello",
        "shortName": "Castello",
        "address": "Via Reginaldo Giuliani 374, Firenze",
        "shopUrl": "https://www.cinemacastello.it/",
        "scrapeUrl": "https://www.cinemacastello.it/"
    },
    {
        "id": "grotta",
        "name": "Multisala Grotta",
        "shortName": "Grotta (Sesto)",
        "address": "Via Antonio Gramsci 387, Sesto Fiorentino",
        "shopUrl": "https://www.grotta.it/programmazione/",
        "scrapeUrl": "https://www.grotta.it/programmazione/"
    }
]


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def clean_italian_title(raw_title: str) -> str:
    title = re.sub(r"\((v\.?o\.?s?\.?|sott\.?\s*ita|restaurato.*?)\)", "", raw_title, flags=re.I)
    if ":" in title and any(k in title.lower() for k in ["rassegna", "omaggio", "anteprima", "evento"]):
        title = title.split(":", 1)[1]
    return title.strip(" -–•")


def get_working_gemini_model() -> str:
    global ACTIVE_GEMINI_MODEL
    if ACTIVE_GEMINI_MODEL:
        return ACTIVE_GEMINI_MODEL
    try:
        r = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}",
            timeout=15
        )
        r.raise_for_status()
        models = r.json().get("models", [])
        for m in models:
            name = m.get("name", "")
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" in methods and "flash" in name.lower():
                ACTIVE_GEMINI_MODEL = name.replace("models/", "")
                print(f"[INFO] Uso modello Gemini: {ACTIVE_GEMINI_MODEL}")
                return ACTIVE_GEMINI_MODEL
    except Exception as e:
        print(f"[WARN] Impossibile elencare i modelli Gemini: {e}")
    ACTIVE_GEMINI_MODEL = "gemini-2.0-flash"
    return ACTIVE_GEMINI_MODEL


def extract_showtimes_with_gemini(cinema: dict, page_text: str) -> list:
    if not GEMINI_API_KEY:
        return []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    prompt = f"""
Sei un estrattore dati per il cinema {cinema['name']} ({cinema['address']}, data odierna: {today}).
Dal testo seguente della pagina programmazione, estrai tutte le proiezioni future (o di oggi) in formato JSON puro (array di oggetti).
Ogni oggetto deve avere:
- "title": titolo del film
- "date": data YYYY-MM-DD
- "time": orario HH:MM
- "version": "V.O. Sott. Ita" oppure "Italiano"
- "ticketUrl": link diretto acquisto biglietti se presente, altrimenti "{cinema['shopUrl']}"

Testo pagina:
{page_text[:18000]}
"""
    model_name = get_working_gemini_model()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }
    try:
        r = requests.post(url, json=payload, timeout=30)
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception as e:
        print(f"[WARN] Gemini extraction fallita per {cinema['id']}: {e}")
        return []


def enrich_movie_metadata(raw_title: str, cache: dict) -> dict:
    clean = clean_italian_title(raw_title)
    key = clean.lower()
    if key in cache:
        return cache[key]

    meta = {
        "title": clean,
        "director": "Registi Vari",
        "year": datetime.now().year,
        "duration": 110,
        "country": "Italia / Internazionale",
        "imdbRating": None,
        "rottenTomatoes": None,
        "synopsis": "Film in programmazione nelle sale d'essai dell'area fiorentina.",
        "awards": None
    }

    imdb_id = None
    if TMDB_API_KEY:
        try:
            s = requests.get(
                "https://api.themoviedb.org/3/search/movie",
                params={"api_key": TMDB_API_KEY, "query": clean, "language": "it-IT"},
                timeout=15
            ).json()
            if s.get("results"):
                movie_id = s["results"][0]["id"]
                det = requests.get(
                    f"https://api.themoviedb.org/3/movie/{movie_id}",
                    params={"api_key": TMDB_API_KEY, "language": "it-IT", "append_to_response": "credits,external_ids"},
                    timeout=15
                ).json()
                meta["synopsis"] = det.get("overview") or meta["synopsis"]
                meta["duration"] = det.get("runtime") or 110
                if det.get("release_date"):
                    meta["year"] = int(det["release_date"][:4])
                directors = [c["name"] for c in det.get("credits", {}).get("crew", []) if c.get("job") == "Director"]
                if directors:
                    meta["director"] = ", ".join(directors)
                imdb_id = det.get("external_ids", {}).get("imdb_id")
        except Exception as e:
            print(f"[WARN] TMDB errore su '{clean}': {e}")

    if OMDB_API_KEY and imdb_id:
        try:
            omdb = requests.get(
                "https://www.omdbapi.com/",
                params={"apikey": OMDB_API_KEY, "i": imdb_id},
                timeout=15
            ).json()
            if omdb.get("Response") == "True":
                if omdb.get("imdbRating") not in (None, "N/A"):
                    meta["imdbRating"] = omdb["imdbRating"]
                for r in omdb.get("Ratings", []):
                    if r.get("Source") == "Rotten Tomatoes":
                        meta["rottenTomatoes"] = r.get("Value")
                if omdb.get("Awards") not in (None, "N/A"):
                    meta["awards"] = omdb["Awards"]
        except Exception as e:
            print(f"[WARN] OMDb errore su '{imdb_id}': {e}")

    cache[key] = meta
    return meta


def main():
    existing = load_json(DATA_PATH, {"cinemas": CINEMAS, "movies": []})
    cache = load_json(CACHE_PATH, {})

    if not GEMINI_API_KEY:
        print("Nessuna GEMINI_API_KEY configurata: mantengo la programmazione esistente aggiornando il timestamp.")
        existing["lastUpdated"] = datetime.now(timezone.utc).isoformat()
        with open(DATA_PATH, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
        return

    grouped_movies = {}

    for cinema in CINEMAS:
        try:
            resp = requests.get(cinema["scrapeUrl"], headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            text = soup.get_text(separator="\n", strip=True)
            shows = extract_showtimes_with_gemini(cinema, text)
            print(f"[INFO] {cinema['name']}: estratte {len(shows)} proiezioni")
            for item in shows:
                title = item.get("title")
                if not title or not item.get("date") or not item.get("time"):
                    continue
                meta = enrich_movie_metadata(title, cache)
                slug = re.sub(r"[^a-z0-9]+", "-", meta["title"].lower()).strip("-")
                if slug not in grouped_movies:
                    grouped_movies[slug] = {
                        "id": slug,
                        **meta,
                        "showtimes": []
                    }
                time_clean = item["time"].replace(":", "")
                stable_show_id = f"{cinema['id']}-{slug}-{item['date']}-{time_clean}"
                grouped_movies[slug]["showtimes"].append({
                    "id": stable_show_id,
                    "cinemaId": cinema["id"],
                    "date": item["date"],
                    "time": item["time"],
                    "version": item.get("version", "Italiano"),
                    "ticketUrl": item.get("ticketUrl") or cinema["shopUrl"]
                })
        except Exception as e:
            print(f"[WARN] Errore lettura {cinema['name']}: {e}")

    if grouped_movies:
        output = {
            "lastUpdated": datetime.now(timezone.utc).isoformat(),
            "cinemas": [{k: v for k, v in c.items() if k != "scrapeUrl"} for c in CINEMAS],
            "movies": list(grouped_movies.values())
        }
        with open(DATA_PATH, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)
        print(f"Aggiornati {len(grouped_movies)} film su 7 sale con successo.")
    else:
        print("Nessuna nuova proiezione estratta, mantengo il file attuale.")


if __name__ == "__main__":
    main()
