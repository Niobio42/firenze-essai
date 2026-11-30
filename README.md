# Firenze d'Essai — Pacchetto Pronto Zero-Installazione

Questo pacchetto contiene l'intera web app e il bot di aggiornamento automatico. Non devi installare né Node.js né Python sul tuo computer: fanno tutto **GitHub** e **Cloudflare Pages** nel browser.

## Pubblicazione in 3 minuti (solo dal browser)
1. Estrai questo file `.zip` in una cartella sul computer.
2. Vai su [github.com/new](https://github.com/new), crea un repository pubblico chiamato `firenze-essai` e clicca su **"uploading an existing file"**.
3. Trascina tutti i file e le cartelle estratti (`src`, `public`, `scripts`, `.github`, `package.json`, `vite.config.js`, `index.html`) nella pagina e clicca **Commit changes**.
4. Vai su [dash.cloudflare.com](https://dash.cloudflare.com/) -> **Compute (Workers & Pages)** -> **Create** -> **Pages** -> **Connect to Git**, scegli `firenze-essai`, imposta Build command `npm run build` e Output directory `dist`, poi clicca **Save and Deploy**.
