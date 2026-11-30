# Firenze d'Essai v3 — 7 Sale + Voti del Gruppo & WhatsApp

Novità v3:
- Voti condivisi in tempo reale via Cloudflare Pages Functions (`functions/api/voti.js`) + Cloudflare KV (`VOTI_KV`)
- Tab **Proposte Gruppo** ordinato per numero di amici
- Tasto **Ci sono!** sugli orari e **Vorrei vederlo** sui film (zero login, chiede solo il nome)
- Pulsante **WhatsApp** per proporre una proiezione in chat
- Invisibile a Google (`robots.txt` + `noindex, nofollow`)
- ID stabili delle proiezioni nello scraper, così i voti degli amici non si perdono agli aggiornamenti notturni
