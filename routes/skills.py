"""Skills-Router: lokale Skills anzeigen/verwalten (C1-Modularisierung von webapp.py).

Aus webapp.py ausgelagert: api_skills_list(), api_skill_delete(),
api_skills(), api_skill_detail(), api_skill_file().
Die doppelte /api/skills-Registrierung (api_skills_list @813, api_skills
@1816) wird in der Reihenfolge erhalten (FastAPI nimmt die erste).
Shared-State bleibt lazy über das gateway-Modul aufgelöst.

Phase 2: Interner Skill-Server (protected), rekursive Discovery,
Profil-basierte Skill-Permissions.
"""
from __future__ import annotations

import shutil

from fastapi import APIRouter, HTTPException, Request

import skills_agent
from routes.common import _audit, require_admin_or_403

router = APIRouter()

# Interner Skill-Server: protected, nicht löschbar/umbenennbar/deaktivierbar
INTERNAL_SKILL_SERVER = "internal-skills"


@router.get("/api/skills")
async def api_skills_list(request: Request):
    require_admin_or_403(request)
    skills = skills_agent.discover_skills()
    out = []
    for name, s in sorted(skills.items()):
        out.append({
            "name": s.name,
            "description": s.description,
            "modes": sorted(s.modes),
            "version": s.version,
            "files": s.files,
            "dir": s.path.name,
        })
    return {"skills": out}


# api_skill_detail ist weiter unten definiert (Line 1790)

@router.delete("/api/skills/{name}")
async def api_skill_delete(request: Request, name: str):
    require_admin_or_403(request)
    # Phase 2: Interner Skill-Server ist protected
    if name == INTERNAL_SKILL_SERVER:
        raise HTTPException(409, {"error": "Der interne Skill-Server kann nicht gelöscht werden."})
    skills = skills_agent.discover_skills()
    s = skills.get(name)
    if not s:
        raise HTTPException(404, "not found")
    shutil.rmtree(s.path)
    _audit("skill_delete", name, {"name": s.name, "version": s.version}, None)


@router.get("/api/skills")
async def api_skills(request: Request):
    require_admin_or_403(request)
    skills = skills_agent.discover_skills()
    return {"skills": [
        {"name": s.name, "description": s.description, "modes": sorted(s.modes),
         "version": s.version, "files": s.files}
        for s in skills.values()
    ]}


@router.get("/api/skills/{name}")
async def api_skill_detail(request: Request, name: str):
    require_admin_or_403(request)
    skills = skills_agent.discover_skills()
    s = skills.get(name)
    if not s:
        raise HTTPException(422, "Skill nicht gefunden.")
    meta, body = skills_agent._parse_frontmatter(
        (s.path / "SKILL.md").read_text(encoding="utf-8"))
    return {"name": s.name, "description": s.description, "modes": sorted(s.modes),
            "version": s.version, "files": s.files, "body": body}


@router.get("/api/skills/{name}/file/{fname}")
async def api_skill_file(request: Request, name: str, fname: str):
    require_admin_or_403(request)
    skills = skills_agent.discover_skills()
    s = skills.get(name)
    if not s or fname not in s.files:  # Whitelist -> kein Path Traversal
        raise HTTPException(404, "Datei nicht gefunden.")
    # Sicheren Pfad aufgelöst: muss innerhalb des Skill-Verzeichnisses sein
    target = (s.path / fname).resolve()
    if not skills_agent._is_safe_path(target, s.path):
        raise HTTPException(404, "Datei nicht gefunden.")
    # Symlink-Prüfung
    if target.is_symlink():
        raise HTTPException(404, "Datei nicht gefunden.")
    return {"name": fname, "content": target.read_text(encoding="utf-8")[:12000]}