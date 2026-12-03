# WebAppTemplate

Ein modernes Full-Stack-Template für Web-Applikationen mit Django-Backend und SvelteKit-Frontend.

## Tech Stack

### Backend
- **Django 6.0.4** – Web-Framework
- **Django Ninja 1.6.2** – REST-API-Framework (OpenAPI/Swagger integriert)
- **Django Ninja JWT** – JWT-Authentifizierung
- **Pydantic v2** – Datenvalidierung und Settings-Management
- **SQLite** – Entwicklungsdatenbank (einfach austauschbar)

### Frontend
- **SvelteKit 2** – Full-Stack-Framework (Svelte 5 mit Runes-Mode)
- **TypeScript 6** – Typsicherheit
- **Vite 8** – Build-Tool und Dev-Server

### Code-Qualität
- **ESLint** + **typescript-eslint** + **eslint-plugin-svelte** – Linting
- **Prettier** + **prettier-plugin-svelte** – Code-Formatierung

---

## Projektstruktur

```
WebAppTemplate/
├── backend/                    # Django-Projekt
│   ├── backend/                # Projektkonfiguration
│   │   ├── settings.py         # Django-Settings
│   │   ├── urls.py             # URL-Routing
│   │   ├── asgi.py             # ASGI-Einstiegspunkt
│   │   └── wsgi.py             # WSGI-Einstiegspunkt
│   ├── manage.py               # Django-CLI
│   ├── requirements.txt        # Python-Abhängigkeiten
│   └── db.sqlite3              # SQLite-Datenbank (Dev)
│
└── frontend/                   # SvelteKit-Projekt
    ├── src/
    │   ├── routes/             # Seiten und Layouts
    │   │   ├── +layout.svelte  # Root-Layout
    │   │   └── +page.svelte    # Startseite
    │   ├── lib/                # Wiederverwendbare Komponenten/Utilities
    │   └── app.html            # HTML-Template
    ├── static/                 # Statische Dateien
    ├── package.json
    ├── svelte.config.js
    ├── vite.config.ts
    └── tsconfig.json
```

---

## Schnellstart

### Voraussetzungen
- Python 3.15+
- Node.js 26+ (LTS)

### Backend starten

```bash
cd backend
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Backend läuft auf: http://localhost:8000
API-Docs (Swagger): http://localhost:8000/api/docs

### Frontend starten

```bash
cd frontend
npm install
npm run dev
```

Frontend läuft auf: http://localhost:5173

---

## Verfügbare Skripte (Frontend)

| Befehl | Beschreibung |
|--------|-------------|
| `npm run dev` | Entwicklungsserver starten |
| `npm run build` | Produktion-Build erstellen |
| `npm run preview` | Produktion-Build lokal vorschauen |
| `npm run check` | TypeScript- und Svelte-Typen prüfen |
| `npm run lint` | Code auf Fehler und Formatierung prüfen |
| `npm run format` | Code automatisch formatieren |

---

## Sicherheitshinweise für die Produktion

- `SECRET_KEY` in `settings.py` durch eine Umgebungsvariable ersetzen
- `DEBUG = False` setzen
- `ALLOWED_HOSTS` konfigurieren
- SQLite durch PostgreSQL/MySQL ersetzen
- CORS für das Frontend konfigurieren

---

## Nächste Schritte

1. Django-App erstellen: `python manage.py startapp myapp`
2. API-Endpunkte mit Django Ninja definieren
3. JWT-Authentifizierung aktivieren
4. SvelteKit-Routen und API-Client implementieren
5. CORS-Konfiguration hinzufügen (`django-cors-headers`)
6. Docker-Setup für Deployment erstellen