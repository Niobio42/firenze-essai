const KV_KEY = "voti_gruppo_v1";

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store, max-age=0"
    }
  });
}

function emptyVotes() {
  return { movies: {}, showtimes: {}, updatedAt: new Date().toISOString() };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/api/voti") {
      const kv = env.VOTI_KV;
      if (request.method === "GET") {
        if (!kv) return jsonResponse({ ...emptyVotes(), kvBound: false });
        const raw = await kv.get(KV_KEY);
        const data = raw ? JSON.parse(raw) : emptyVotes();
        return jsonResponse({ ...data, kvBound: true });
      }
      if (request.method === "POST") {
        if (!kv) return jsonResponse({ error: "KV_NOT_BOUND" }, 503);
        const body = await request.json();
        const type = body?.type;
        const targetId = String(body?.targetId || "").trim();
        const userName = String(body?.userName || "").trim().replace(/\s+/g, " ").slice(0, 28);
        if (!["movie", "showtime"].includes(type) || !targetId || !userName) {
          return jsonResponse({ error: "Parametri non validi" }, 400);
        }
        const raw = await kv.get(KV_KEY);
        const data = raw ? JSON.parse(raw) : emptyVotes();
        data.movies = data.movies || {};
        data.showtimes = data.showtimes || {};
        const bucket = type === "movie" ? data.movies : data.showtimes;
        const list = Array.isArray(bucket[targetId]) ? bucket[targetId] : [];
        const idx = list.findIndex((n) => n.toLowerCase() === userName.toLowerCase());
        if (idx >= 0) list.splice(idx, 1);
        else list.push(userName);
        if (list.length === 0) delete bucket[targetId];
        else bucket[targetId] = list;
        data.updatedAt = new Date().toISOString();
        await kv.put(KV_KEY, JSON.stringify(data));
        return jsonResponse({ ...data, kvBound: true });
      }
    }

    return env.ASSETS.fetch(request);
  }
};
