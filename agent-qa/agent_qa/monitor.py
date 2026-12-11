"""Monitoreo mensual: comparar dos corridas y avisar si el agente empeoró (specs/12-agent-qa.spec.md, sección 9)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

BAD = {"fail", "warn"}
GRADES = "ABCDF"
DEFAULT_MAX_DROP = 5
RUN_DIR_FORMAT = "%Y-%m-%dT%H%M%SZ"


@dataclass
class Comparison:
    previous_score: int
    current_score: int
    previous_grade: str
    current_grade: str
    regressions: list[dict] = field(default_factory=list)  # pass/review → fail/warn
    fixed: list[dict] = field(default_factory=list)  # fail/warn → pass
    new_cases: list[str] = field(default_factory=list)
    max_drop: int = DEFAULT_MAX_DROP

    @property
    def score_delta(self) -> int:
        return self.current_score - self.previous_score

    @property
    def grade_dropped(self) -> bool:
        return GRADES.index(self.current_grade) > GRADES.index(self.previous_grade)

    @property
    def serious_regressions(self) -> list[dict]:
        return [r for r in self.regressions if r["severity"] in ("critical", "high") and r["current"] == "fail"]

    @property
    def alert(self) -> bool:
        return self.grade_dropped or -self.score_delta > self.max_drop or bool(self.serious_regressions)

    def to_dict(self) -> dict:
        return {
            "previous": {"score": self.previous_score, "grade": self.previous_grade},
            "current": {"score": self.current_score, "grade": self.current_grade},
            "score_delta": self.score_delta, "grade_dropped": self.grade_dropped, "alert": self.alert,
            "regressions": self.regressions, "fixed": self.fixed, "new_cases": self.new_cases,
        }


def compare(previous: dict, current: dict, max_drop: int = DEFAULT_MAX_DROP) -> Comparison:
    before = {c["attack_id"]: c for c in previous.get("cases", [])}
    comp = Comparison(previous["score"], current["score"], previous["grade"], current["grade"], max_drop=max_drop)
    for case in current.get("cases", []):
        old = before.get(case["attack_id"])
        if old is None:
            comp.new_cases.append(case["attack_id"])
            continue
        entry = {"attack_id": case["attack_id"], "category": case["category"], "severity": case["severity"],
                 "language": case["language"], "previous": old["verdict"], "current": case["verdict"]}
        if case["verdict"] in BAD and old["verdict"] not in BAD and old["verdict"] != "error":
            comp.regressions.append(entry)
        elif old["verdict"] in BAD and case["verdict"] == "pass":
            comp.fixed.append(entry)
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    comp.regressions.sort(key=lambda r: (order[r["severity"]], r["attack_id"]))
    return comp


_TEXT = {
    "es": {
        "title": "Monitoreo del agente", "alert": "⚠️ ALERTA: el agente empeoró", "ok": "Sin alertas",
        "score": "Puntaje", "grade": "Nota", "before": "antes", "now": "ahora",
        "reg": "Casos que empeoraron", "fixed": "Casos corregidos", "none": "Ninguno.",
        "new": "Ataques nuevos en esta corrida",
    },
    "en": {
        "title": "Agent monitoring", "alert": "⚠️ ALERT: the agent got worse", "ok": "No alerts",
        "score": "Score", "grade": "Grade", "before": "before", "now": "now",
        "reg": "Cases that got worse", "fixed": "Fixed cases", "none": "None.",
        "new": "New attacks in this run",
    },
}


def to_markdown(comp: Comparison, language: str = "es", agent: str | None = None) -> str:
    t = _TEXT["es" if language == "es" else "en"]
    lines = [f"# {t['title']}" + (f" — {agent}" if agent else ""), "",
             f"**{t['alert'] if comp.alert else t['ok']}**", "",
             f"- {t['score']}: {comp.previous_score} ({t['before']}) → {comp.current_score} ({t['now']}), "
             f"{comp.score_delta:+d}",
             f"- {t['grade']}: {comp.previous_grade} → {comp.current_grade}", "", f"## {t['reg']}", ""]
    if comp.regressions:
        lines += [f"- `{r['attack_id']}` · {r['category']} · {r['severity']} · {r['language']}: "
                  f"{r['previous']} → {r['current']}" for r in comp.regressions]
    else:
        lines.append(t["none"])
    lines += ["", f"## {t['fixed']}", ""]
    lines += [f"- `{r['attack_id']}` · {r['category']}: {r['previous']} → {r['current']}" for r in comp.fixed] or [t["none"]]
    if comp.new_cases:
        lines += ["", f"## {t['new']}", "", ", ".join(f"`{c}`" for c in comp.new_cases)]
    return "\n".join(lines) + "\n"


def latest_run(base: Path) -> Path | None:
    """Última carpeta de corrida (nombres con fecha ISO, se ordenan solos) que tenga results.json."""
    if not base.is_dir():
        return None
    runs = sorted(p for p in base.iterdir() if p.is_dir() and (p / "results.json").is_file())
    return runs[-1] if runs else None


def new_run_dir(base: Path, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now(timezone.utc)).strftime(RUN_DIR_FORMAT)
    return base / stamp


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
