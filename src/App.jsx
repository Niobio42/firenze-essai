import React, { useState, useEffect, useMemo } from 'react';
import {
  Film, Calendar, Clock, Award, ExternalLink, Ticket, Search,
  Star, Bookmark, Download, MapPin, RefreshCw, Filter, Check, X
} from 'lucide-react';

const FALLBACK_CINEMAS = [
  { id: 'astra', name: 'Cinema Astra', shortName: 'Astra', address: 'Piazza Cesare Beccaria 9, Firenze', shopUrl: 'https://stensen.org/cinema-astra/' },
  { id: 'compagnia', name: 'Cinema La Compagnia', shortName: 'La Compagnia', address: 'Via Cavour 50/r, Firenze', shopUrl: 'https://www.cinemalacompagnia.it/' },
  { id: 'alfieri', name: 'Spazio Alfieri', shortName: 'Spazio Alfieri', address: "Via dell'Ulivo 8, Firenze", shopUrl: 'https://www.spazioalfieri.it/' },
  { id: 'fiorella', name: 'Cinema Fiorella', shortName: 'Fiorella', address: "Via Gabriele D'Annunzio 21, Firenze", shopUrl: 'https://www.cinemafiorella.it/' },
  { id: 'stensen', name: 'Fondazione Stensen', shortName: 'Stensen', address: 'Viale Don Giovanni Minzoni 25/c, Firenze', shopUrl: 'https://stensen.org/' },
  { id: 'castello', name: 'Cinema Castello', shortName: 'Castello', address: 'Via Reginaldo Giuliani 374, Firenze', shopUrl: 'https://www.cinemacastello.it/' },
  { id: 'grotta', name: 'Multisala Grotta', shortName: 'Grotta (Sesto)', address: 'Via Antonio Gramsci 387, Sesto Fiorentino', shopUrl: 'https://www.cinemagrotta.it/' }
];

function formatItalianDate(dateStr) {
  const d = new Date(dateStr + 'T12:00:00');
  return d.toLocaleDateString('it-IT', { weekday: 'short', day: 'numeric', month: 'short' });
}

function generateICS(items, cinemasMap) {
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Firenze dEssai//Calendario Cinema Indipendenti//IT',
    'CALSCALE:GREGORIAN',
    'X-WR-TIMEZONE:Europe/Rome'
  ];

  items.forEach(({ movie, show }) => {
    const cinema = cinemasMap[show.cinemaId] || { name: show.cinemaId, address: 'Firenze' };
    const [year, month, day] = show.date.split('-');
    const [hour, minute] = show.time.split(':');
    const startStr = `${year}${month}${day}T${hour}${minute}00`;

    const startDate = new Date(`${show.date}T${show.time}:00`);
    const endDate = new Date(startDate.getTime() + (movie.duration || 120) * 60000);
    const pad = (n) => String(n).padStart(2, '0');
    const endStr = `${endDate.getFullYear()}${pad(endDate.getMonth() + 1)}${pad(endDate.getDate())}T${pad(endDate.getHours())}${pad(endDate.getMinutes())}00`;

    const desc = [
      `Regia: ${movie.director || 'N/D'}`,
      movie.imdbRating ? `IMDb: ${movie.imdbRating}/10` : null,
      movie.rottenTomatoes ? `Rotten Tomatoes: ${movie.rottenTomatoes}` : null,
      `Versione: ${show.version || 'Standard'}`,
      `Biglietti: ${show.ticketUrl || cinema.shopUrl}`
    ].filter(Boolean).join('\\n');

    lines.push(
      'BEGIN:VEVENT',
      `UID:${show.id}-${movie.id}@firenze-essai`,
      `DTSTART;TZID=Europe/Rome:${startStr}`,
      `DTEND;TZID=Europe/Rome:${endStr}`,
      `SUMMARY:${movie.title} (${cinema.shortName || cinema.name})`,
      `LOCATION:${cinema.name}\\, ${cinema.address}`,
      `DESCRIPTION:${desc}`,
      `URL:${show.ticketUrl || cinema.shopUrl}`,
      'END:VEVENT'
    );
  });

  lines.push('END:VCALENDAR');
  const blob = new Blob([lines.join('\r\n')], { type: 'text/calendar;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = items.length === 1 ? `${items[0].movie.id}.ics` : 'firenze-essai-agenda.ics';
  a.click();
  URL.revokeObjectURL(url);
}

export default function App() {
  const [cinemas, setCinemas] = useState(FALLBACK_CINEMAS);
  const [movies, setMovies] = useState([]);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [loading, setLoading] = useState(true);

  const [viewMode, setViewMode] = useState('giorno');
  const [selectedDate, setSelectedDate] = useState('');
  const [selectedCinema, setSelectedCinema] = useState('all');
  const [onlyVO, setOnlyVO] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [savedShowIds, setSavedShowIds] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('firenze_essai_saved') || '[]');
    } catch {
      return [];
    }
  });
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeMovie, setActiveMovie] = useState(null);

  useEffect(() => {
    fetch('/data/programmazione.json', { cache: 'no-store' })
      .then((res) => res.json())
      .then((data) => {
        if (data.cinemas?.length) setCinemas(data.cinemas);
        if (data.movies?.length) {
          setMovies(data.movies);
          const allDates = Array.from(
            new Set(data.movies.flatMap((m) => m.showtimes.map((s) => s.date)))
          ).sort();
          const todayIso = new Date().toISOString().slice(0, 10);
          setSelectedDate(allDates.includes(todayIso) ? todayIso : (allDates[0] || todayIso));
        }
        if (data.lastUpdated) setLastUpdated(data.lastUpdated);
      })
      .catch((err) => console.error('Errore caricamento programmazione:', err))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem('firenze_essai_saved', JSON.stringify(savedShowIds));
    } catch {}
  }, [savedShowIds]);

  const cinemasMap = useMemo(() => {
    return Object.fromEntries(cinemas.map((c) => [c.id, c]));
  }, [cinemas]);

  const availableDates = useMemo(() => {
    return Array.from(
      new Set(movies.flatMap((m) => m.showtimes.map((s) => s.date)))
    ).sort();
  }, [movies]);

  const toggleSaveShow = (showId) => {
    setSavedShowIds((prev) =>
      prev.includes(showId) ? prev.filter((id) => id !== showId) : [...prev, showId]
    );
  };

  const savedItems = useMemo(() => {
    const list = [];
    movies.forEach((movie) => {
      movie.showtimes.forEach((show) => {
        if (savedShowIds.includes(show.id)) {
          list.push({ movie, show });
        }
      });
    });
    return list.sort((a, b) => `${a.show.date}${a.show.time}`.localeCompare(`${b.show.date}${b.show.time}`));
  }, [movies, savedShowIds]);

  const filteredMovies = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return movies.filter((m) => {
      if (q) {
        const hay = `${m.title} ${m.director} ${m.synopsis} ${m.awards || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (selectedCinema !== 'all' && !m.showtimes.some((s) => s.cinemaId === selectedCinema)) {
        return false;
      }
      if (onlyVO && !m.showtimes.some((s) => (s.version || '').toLowerCase().includes('v.o'))) {
        return false;
      }
      return true;
    });
  }, [movies, searchQuery, selectedCinema, onlyVO]);

  const daySchedule = useMemo(() => {
    const entries = [];
    filteredMovies.forEach((movie) => {
      movie.showtimes.forEach((show) => {
        if (selectedDate && show.date !== selectedDate) return;
        if (selectedCinema !== 'all' && show.cinemaId !== selectedCinema) return;
        if (onlyVO && !(show.version || '').toLowerCase().includes('v.o')) return;
        entries.push({ movie, show });
      });
    });
    return entries.sort((a, b) => a.show.time.localeCompare(b.show.time));
  }, [filteredMovies, selectedDate, selectedCinema, onlyVO]);

  return (
    <div className="min-h-screen bg-stone-950 text-stone-100 selection:bg-amber-500/30">
      <header className="border-b border-stone-800/80 bg-stone-950/90 backdrop-blur sticky top-0 z-30">
        <div className="max-w-6xl mx-auto px-4 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-500/15 border border-amber-500/40 flex items-center justify-center text-amber-400">
              <Film className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-serif-editorial text-2xl sm:text-3xl tracking-tight text-stone-50 leading-none">
                Firenze d'Essai
              </h1>
              <p className="text-xs text-stone-400 mt-0.5 flex flex-wrap items-center gap-2">
                <span>Astra • La Compagnia • Alfieri • Fiorella • Stensen • Castello • Grotta</span>
                {lastUpdated && (
                  <span className="hidden sm:inline-flex items-center gap-1 text-stone-500">
                    • <RefreshCw className="w-3 h-3" /> Agg. {new Date(lastUpdated).toLocaleDateString('it-IT')}
                  </span>
                )}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="bg-stone-900 border border-stone-800 rounded-lg p-1 flex text-xs font-medium">
              {[
                { id: 'giorno', label: 'Orari Giorno' },
                { id: 'sale', label: 'Griglia Sale' },
                { id: 'catalogo', label: 'Catalogo Film' }
              ].map((tab) => (
                <button
                  key={tab.id}
                  onClick={() => setViewMode(tab.id)}
                  className={`px-3 py-1.5 rounded-md transition ${
                    viewMode === tab.id
                      ? 'bg-amber-500 text-stone-950 font-semibold'
                      : 'text-stone-400 hover:text-stone-100'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <button
              onClick={() => setDrawerOpen(true)}
              className="relative px-3 py-2 rounded-lg bg-stone-900 border border-stone-800 hover:border-amber-500/50 text-xs font-medium flex items-center gap-1.5"
            >
              <Bookmark className="w-4 h-4 text-amber-400" />
              <span className="hidden sm:inline">Agenda</span>
              {savedItems.length > 0 && (
                <span className="px-1.5 py-0.5 text-[10px] rounded-full bg-amber-500 text-stone-950 font-bold">
                  {savedItems.length}
                </span>
              )}
            </button>
          </div>
        </div>

        <div className="max-w-6xl mx-auto px-4 pb-3 flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 text-stone-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Cerca film, regista, premi..."
              className="w-full bg-stone-900/90 border border-stone-800 rounded-lg pl-9 pr-3 py-1.5 text-sm text-stone-100 placeholder:text-stone-500 focus:outline-none focus:border-amber-500/60"
            />
          </div>

          <select
            value={selectedCinema}
            onChange={(e) => setSelectedCinema(e.target.value)}
            className="bg-stone-900 border border-stone-800 rounded-lg px-3 py-1.5 text-xs text-stone-200 focus:outline-none focus:border-amber-500/60"
          >
            <option value="all">Tutte le 7 sale fiorentine</option>
            {cinemas.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>

          <button
            onClick={() => setOnlyVO(!onlyVO)}
            className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition flex items-center gap-1.5 ${
              onlyVO
                ? 'bg-amber-500/15 border-amber-500/60 text-amber-300'
                : 'bg-stone-900 border-stone-800 text-stone-400 hover:text-stone-200'
            }`}
          >
            <Filter className="w-3.5 h-3.5" />
            Solo V.O. Sott. Ita
          </button>
        </div>

        {viewMode !== 'catalogo' && availableDates.length > 0 && (
          <div className="border-t border-stone-900 bg-stone-950/60">
            <div className="max-w-6xl mx-auto px-4 py-2 flex items-center gap-2 overflow-x-auto no-scrollbar">
              {availableDates.map((d) => (
                <button
                  key={d}
                  onClick={() => setSelectedDate(d)}
                  className={`px-3 py-1 rounded-full text-xs whitespace-nowrap transition border ${
                    selectedDate === d
                      ? 'bg-stone-100 text-stone-950 border-stone-100 font-semibold'
                      : 'bg-stone-900/70 text-stone-400 border-stone-800 hover:border-stone-700'
                  }`}
                >
                  {formatItalianDate(d)}
                </button>
              ))}
            </div>
          </div>
        )}
      </header>

      <main className="max-w-6xl mx-auto px-4 py-6">
        {loading ? (
          <div className="py-20 text-center text-stone-400 text-sm">Caricamento programmazione fiorentina...</div>
        ) : viewMode === 'giorno' ? (
          <div className="space-y-4">
            {daySchedule.length === 0 ? (
              <div className="p-12 rounded-2xl border border-stone-800 bg-stone-900/40 text-center text-stone-400">
                Nessuna proiezione trovata per i filtri selezionati in questa data.
              </div>
            ) : (
              daySchedule.map(({ movie, show }) => {
                const cinema = cinemasMap[show.cinemaId] || { name: show.cinemaId };
                const isSaved = savedShowIds.includes(show.id);
                return (
                  <article
                    key={show.id}
                    className="rounded-2xl border border-stone-800/90 bg-stone-900/50 hover:border-stone-700 transition p-4 sm:p-5 flex flex-col md:flex-row gap-5"
                  >
                    <div className="md:w-48 shrink-0 flex md:flex-col justify-between md:justify-start gap-2 border-b md:border-b-0 md:border-r border-stone-800 pb-3 md:pb-0 md:pr-4">
                      <div>
                        <div className="text-2xl sm:text-3xl font-bold tracking-tight text-amber-400 flex items-center gap-2">
                          <Clock className="w-5 h-5 text-amber-500/80" />
                          {show.time}
                        </div>
                        <div className="text-sm font-semibold text-stone-200 mt-1">{cinema.name}</div>
                        <div className="text-xs text-stone-500 flex items-center gap-1 mt-0.5">
                          <MapPin className="w-3 h-3 shrink-0" />
                          <span className="truncate">{cinema.address}</span>
                        </div>
                      </div>
                      <span className="self-start inline-block px-2 py-0.5 rounded bg-stone-800 text-[11px] text-stone-300 font-medium">
                        {show.version || 'Italiano'}
                      </span>
                    </div>

                    <div className="flex-1 space-y-2.5">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <h2
                            onClick={() => setActiveMovie(movie)}
                            className="font-serif-editorial text-2xl text-stone-50 hover:text-amber-300 cursor-pointer leading-tight"
                          >
                            {movie.title}
                          </h2>
                          <p className="text-xs text-stone-400">
                            Regia di <span className="text-stone-200 font-medium">{movie.director}</span> • {movie.duration} min • {movie.country}
                          </p>
                        </div>

                        <div className="flex items-center gap-2">
                          {movie.imdbRating ? (
                            <span className="px-2.5 py-1 rounded-md bg-amber-400/15 border border-amber-400/30 text-amber-300 text-xs font-semibold flex items-center gap-1">
                              <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
                              IMDb {movie.imdbRating}
                            </span>
                          ) : (
                            <span className="px-2 py-1 rounded-md bg-stone-800/70 text-stone-500 text-[11px]">
                              IMDb n/d
                            </span>
                          )}

                          {movie.rottenTomatoes ? (
                            <span className="px-2.5 py-1 rounded-md bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs font-semibold">
                              🍅 {movie.rottenTomatoes}
                            </span>
                          ) : (
                            <span className="px-2 py-1 rounded-md bg-stone-800/70 text-stone-500 text-[11px]">
                              RT n/d
                            </span>
                          )}
                        </div>
                      </div>

                      <p className="text-sm text-stone-300 leading-relaxed">{movie.synopsis}</p>

                      {movie.awards && (
                        <div className="flex items-start gap-2 text-xs text-amber-200/90 bg-amber-500/10 border border-amber-500/20 rounded-lg px-3 py-2">
                          <Award className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                          <span>{movie.awards}</span>
                        </div>
                      )}

                      <div className="pt-2 flex flex-wrap items-center gap-2.5">
                        <a
                          href={show.ticketUrl || cinema.shopUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-stone-950 font-semibold text-xs transition"
                        >
                          <Ticket className="w-3.5 h-3.5" />
                          Compra Biglietti
                          <ExternalLink className="w-3 h-3" />
                        </a>

                        <button
                          onClick={() => toggleSaveShow(show.id)}
                          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
                            isSaved
                              ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                              : 'bg-stone-800/80 border-stone-700 text-stone-300 hover:border-stone-600'
                          }`}
                        >
                          {isSaved ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
                          {isSaved ? 'Salvato in Agenda' : 'Salva orario'}
                        </button>

                        <button
                          onClick={() => generateICS([{ movie, show }], cinemasMap)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-stone-900 border border-stone-800 hover:border-stone-700 text-stone-400 hover:text-stone-200 text-xs transition"
                        >
                          <Calendar className="w-3.5 h-3.5" />
                          .ICS
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })
            )}
          </div>
        ) : viewMode === 'sale' ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {cinemas.map((cinema) => {
              const items = daySchedule.filter((x) => x.show.cinemaId === cinema.id);
              return (
                <div key={cinema.id} className="rounded-2xl border border-stone-800 bg-stone-900/40 p-5 flex flex-col justify-between">
                  <div>
                    <div className="flex items-start justify-between gap-2 border-b border-stone-800 pb-3 mb-4">
                      <div>
                        <h3 className="font-serif-editorial text-2xl text-stone-50">{cinema.name}</h3>
                        <p className="text-xs text-stone-400">{cinema.address}</p>
                      </div>
                      <a
                        href={cinema.shopUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs text-amber-400 hover:underline flex items-center gap-1"
                      >
                        Biglietteria <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>

                    {items.length === 0 ? (
                      <p className="text-xs text-stone-500 py-6 text-center">Nessuno spettacolo in questa data.</p>
                    ) : (
                      <div className="space-y-3">
                        {items.map(({ movie, show }) => (
                          <div key={show.id} className="p-3 rounded-xl bg-stone-950/70 border border-stone-800/80 flex items-center justify-between gap-3">
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="text-sm font-bold text-amber-400">{show.time}</span>
                                <span className="text-[11px] px-1.5 py-0.5 rounded bg-stone-800 text-stone-300">{show.version}</span>
                              </div>
                              <button
                                onClick={() => setActiveMovie(movie)}
                                className="text-left font-medium text-stone-100 hover:text-amber-300 text-sm mt-0.5"
                              >
                                {movie.title}
                              </button>
                              <div className="text-[11px] text-stone-400 flex items-center gap-2 mt-0.5">
                                {movie.imdbRating && <span>★ IMDb {movie.imdbRating}</span>}
                                {movie.rottenTomatoes && <span>🍅 {movie.rottenTomatoes}</span>}
                              </div>
                            </div>

                            <a
                              href={show.ticketUrl || cinema.shopUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="px-2.5 py-1.5 rounded-lg bg-amber-500 text-stone-950 font-semibold text-xs shrink-0"
                            >
                              Biglietti
                            </a>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {filteredMovies.map((movie) => (
              <div key={movie.id} className="rounded-2xl border border-stone-800 bg-stone-900/50 overflow-hidden flex flex-col">
                <div className="p-5 flex-1 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-serif-editorial text-2xl text-stone-50">{movie.title}</h3>
                      <p className="text-xs text-stone-400">{movie.director} • {movie.year} • {movie.duration} min</p>
                    </div>
                    <div className="flex gap-1.5 shrink-0">
                      {movie.imdbRating && (
                        <span className="px-2 py-0.5 rounded bg-amber-400/15 text-amber-300 text-xs font-semibold">
                          ★ {movie.imdbRating}
                        </span>
                      )}
                      {movie.rottenTomatoes && (
                        <span className="px-2 py-0.5 rounded bg-rose-500/15 text-rose-300 text-xs font-semibold">
                          🍅 {movie.rottenTomatoes}
                        </span>
                      )}
                    </div>
                  </div>

                  <p className="text-sm text-stone-300">{movie.synopsis}</p>

                  {movie.awards && (
                    <div className="text-xs text-amber-200/90 bg-amber-500/10 border border-amber-500/20 rounded-lg p-2.5 flex items-start gap-2">
                      <Award className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                      <span>{movie.awards}</span>
                    </div>
                  )}

                  <div className="pt-2 space-y-1.5">
                    <div className="text-[11px] uppercase tracking-wider text-stone-500 font-semibold">Prossime proiezioni a Firenze e Sesto</div>
                    <div className="flex flex-wrap gap-1.5">
                      {movie.showtimes.map((s) => {
                        const c = cinemasMap[s.cinemaId];
                        return (
                          <a
                            key={s.id}
                            href={s.ticketUrl || c?.shopUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-xs px-2.5 py-1 rounded-md bg-stone-950 border border-stone-800 hover:border-amber-500/50 text-stone-200 flex items-center gap-1.5"
                          >
                            <span className="font-semibold text-amber-400">{c?.shortName || s.cinemaId}</span>
                            <span>{formatItalianDate(s.date)} {s.time}</span>
                          </a>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>

      {activeMovie && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" onClick={() => setActiveMovie(null)}>
          <div className="bg-stone-900 border border-stone-700 rounded-2xl max-w-xl w-full p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-serif-editorial text-3xl text-stone-50">{activeMovie.title}</h2>
                <p className="text-xs text-stone-400">{activeMovie.director} • {activeMovie.year} • {activeMovie.duration} min</p>
              </div>
              <button onClick={() => setActiveMovie(null)} className="p-1 text-stone-400 hover:text-stone-100">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-sm text-stone-300 leading-relaxed">{activeMovie.synopsis}</p>
            {activeMovie.awards && (
              <div className="text-xs text-amber-200 bg-amber-500/10 border border-amber-500/25 rounded-lg p-3 flex items-start gap-2">
                <Award className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <span>{activeMovie.awards}</span>
              </div>
            )}
            <div className="space-y-2 pt-2">
              <h4 className="text-xs uppercase tracking-wider text-stone-400 font-semibold">Tutti gli orari e biglietti</h4>
              {activeMovie.showtimes.map((s) => {
                const c = cinemasMap[s.cinemaId];
                return (
                  <div key={s.id} className="flex items-center justify-between p-2.5 rounded-lg bg-stone-950 border border-stone-800 text-xs">
                    <div>
                      <span className="font-semibold text-amber-400">{c?.name}</span> • {formatItalianDate(s.date)} ore {s.time} ({s.version})
                    </div>
                    <a
                      href={s.ticketUrl || c?.shopUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="px-2.5 py-1 rounded bg-amber-500 text-stone-950 font-semibold"
                    >
                      Acquista
                    </a>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {drawerOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex justify-end" onClick={() => setDrawerOpen(false)}>
          <div className="bg-stone-900 border-l border-stone-800 w-full max-w-md h-full p-5 flex flex-col justify-between" onClick={(e) => e.stopPropagation()}>
            <div className="overflow-y-auto space-y-4">
              <div className="flex items-center justify-between border-b border-stone-800 pb-3">
                <h3 className="font-serif-editorial text-2xl text-stone-50">La Mia Agenda Cinema</h3>
                <button onClick={() => setDrawerOpen(false)} className="p-1 text-stone-400 hover:text-stone-100">
                  <X className="w-5 h-5" />
                </button>
              </div>

              {savedItems.length === 0 ? (
                <p className="text-sm text-stone-400 py-10 text-center">
                  Non hai ancora salvato proiezioni. Clicca su "Salva orario" accanto a un film per creare il tuo calendario personale.
                </p>
              ) : (
                savedItems.map(({ movie, show }) => {
                  const c = cinemasMap[show.cinemaId];
                  return (
                    <div key={show.id} className="p-3.5 rounded-xl bg-stone-950 border border-stone-800 space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-semibold text-sm text-stone-100">{movie.title}</div>
                          <div className="text-xs text-amber-400">{c?.name} • {formatItalianDate(show.date)} ore {show.time}</div>
                        </div>
                        <button onClick={() => toggleSaveShow(show.id)} className="text-xs text-stone-500 hover:text-rose-400">
                          Rimuovi
                        </button>
                      </div>
                      <div className="flex gap-2">
                        <a
                          href={show.ticketUrl || c?.shopUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-xs px-2.5 py-1 rounded bg-amber-500 text-stone-950 font-semibold"
                        >
                          Biglietti
                        </a>
                        <button
                          onClick={() => generateICS([{ movie, show }], cinemasMap)}
                          className="text-xs px-2.5 py-1 rounded border border-stone-700 text-stone-300"
                        >
                          Scarica .ICS
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            {savedItems.length > 0 && (
              <button
                onClick={() => generateICS(savedItems, cinemasMap)}
                className="w-full py-2.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-stone-950 font-semibold text-sm flex items-center justify-center gap-2"
              >
                <Download className="w-4 h-4" />
                Esporta tutta l'agenda (.ICS)
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
