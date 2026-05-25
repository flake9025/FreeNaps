# FreeNaps

Application web mono-user (UI + backend) pour suivre les siestes de bebe, avec deploiement Docker simple pour NAS Synology (DS218+).

## Fonctionnalites

- Demarrer/arreter une sieste
- Historique recent
- Notes par sieste
- Statistiques du jour (nombre, total, moyenne)
- Configuration du prenom du bebe
- Persistance SQLite dans un volume Docker

## Stack

- Backend: FastAPI
- UI: Jinja2 + HTML/CSS + un peu de JavaScript
- Base: SQLite
- Conteneurisation: Docker + docker-compose

## Lancer en local (sans Docker)

```powershell
cd C:\workspace\FreeNaps
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Puis ouvre `http://localhost:8000`.

## Lancer avec Docker

```powershell
cd C:\workspace\FreeNaps
docker compose up --build -d
```

Puis ouvre `http://localhost:8000`.

## Arborescence

- `app/main.py`: routes API + page web
- `app/db.py`: logique SQLite
- `app/templates/index.html`: UI
- `app/static/styles.css`: style
- `tests/test_api.py`: tests API

