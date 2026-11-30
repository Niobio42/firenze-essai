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

export async function onRequestGet(context) {
  const kv = context.env.VOTI_KV;
  if (!kv) {
    return jsonResponse({ ...emptyVotes(), kvBound: false });
  }
  try {
    const raw = await kv.get(KV_KEY);
    const data = raw ? JSON.parse(raw) : emptyVotes();
    return jsonResponse({
      movies: data.movies || {},
      showtimes: data.showtimes || {},
      updatedAt: data.updatedAt || null,
      kvBound: true
    });
  } catch (err) {
    return jsonResponse({ error: "Errore lettura KV", detail: String(err) }, 500);
  }
}

export async function onRequestPost(context) {
  const kv = context.env.VOTI_KV;
  if (!kv) {
    return jsonResponse({ error: "KV_NOT_BOUND", message: "Collega il namespace VOTI_KV su Cloudflare Pages." }, 503);
  }

  try {
    const body = await context.request.json();
    const type = body?.type; // "movie" | "showtime"
    const targetId = String(body?.targetId || "").trim();
    const rawName = String(body?.userName || "").trim();
    const userName = rawName.replace(/\s+/g, " ").slice(0, 28);

    if (!["movie", "showtime"].includes(type) || !targetId || !userName) {
      return jsonResponse({ error: "Parametri non validi" }, 400);
    }

    const raw = await kv.get(KV_KEY);
    const data = raw ? JSON.parse(raw) : emptyVotes();
    data.movies = data.movies || {};
    data.showtimes = data.showtimes || {};

    const bucket = type === "movie" ? data.movies : data.showtimes;
    const currentList = Array.isArray(bucket[targetId]) ? bucket[targetId] : [];
    const existingIdx = currentList.findIndex(
      (n) => n.toLowerCase() === userName.toLowerCase()
    );

    let action = "added";
    if (existingIdx >= 0) {
      currentList.splice(existingIdx, 1);
      action = "removed";
    } else {
      currentList.push(userName);
    }

    if (currentList.length === 0) {
      delete bucket[targetId];
    } else {
      bucket[targetId] = currentList;
    }

    data.updatedAt = new Date().toISOString();
    await kv.put(KV_KEY, JSON.stringify(data));

    return jsonResponse({
      action,
      movies: data.movies,
      showtimes: data.showtimes,
      updatedAt: data.updatedAt,
      kvBound: true
    });
  } catch (err) {
    return jsonResponse({ error: "Errore salvataggio voto", detail: String(err) }, 500);
  }
}
