"""What the project cards and the timeline show, the same for every category.

card() describes a project, lines() puts them under their headings: a line is one row of the grid, or one project in
the list (which is a grid of one column).
"""
from itertools import groupby

import project_focus
import project_listing
import project_workflow
from pipeline_categories import kind_style, project_type_info
from shared_colors import ACCENT, SUCCESS, WARNING

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TEXT_SECONDARY = "#a5b1c2"      # readable on a selected row too
# A step of the workflow, by its state: (sign, its colour, the colour of the name)
STEP_LOOK = {
    project_workflow.DONE: ("\u2713", "#3fb950", "#c9d1d9"),
    project_workflow.SKIPPED: ("\u2013", "#6e7681", "#6e7681"),
    project_workflow.NEXT: ("\u25cf", "white", "white"),
    project_workflow.TODO: ("\u25cb", "#6e7681", "#8b949e"),
    project_workflow.BLOCKED: ("\u2298", "#d29922", "#8b949e"),
    project_workflow.UNKNOWN: ("?", "#d29922", "#8b949e"),
}


def day(date, with_year):
    """"2026-11-19" as "19 Nov" (2026). Old folders can lack a day or a month: 2021-00-00."""
    year, month, number = (date.split("-") + ["", "", ""])[:3]
    parts = [str(int(number))] if number.isdigit() and int(number) else []
    if month.isdigit() and 1 <= int(month) <= 12:
        parts.append(MONTHS[int(month) - 1])
    else:
        parts = []
    return " ".join(parts + ([year] if with_year else []))


def card(project, column="date", found=None):
    """`found` is what a look in the project's folder added: a cover picture, or the kind of website."""
    info = project_type_info(project.get("project_type", ""))
    category, meta = info.get("category"), project.get("metadata") or {}
    look = kind_style("Physical", project_listing.physical_kind(project)) if category == "Physical" else None
    look = look or info
    client, date = project.get("client_name") or "", project.get("date_created") or ""
    about = (meta.get("location") if category == "Photo" else "") or look["name"]
    archived, sandbox = project.get("status") == "archived", project_focus.is_sandbox(project)
    row = {"pid": project["id"], "name": project.get("project_name") or "-", "client": client, "about": about,
           "day": day(date, with_year=column != "date"), "icon": look["icon"],
           "color": info.get("category_color") or "#8b949e", "picture": "",
           "state": " \u00b7 ".join(["Archived"] * archived + ["Sandbox"] * sandbox), "archived": archived,
           "starred": project_focus.is_starred(project), **(found or {})}
    # Under its name: what the heading above it doesn't say already.
    row["note"] = " \u00b7 ".join(filter(None, ("" if column == "client" else client, row["state"], row["about"])))
    row["group"] = {"date": date[:4] or "No date", "client": client or "No client"}.get(column, "")
    return row


def lines(rows, columns):
    out = []
    for _, group in groupby(rows, key=lambda row: row["group"].lower()):
        group = list(group)
        for i in range(0, len(group), columns):
            out.append({"heading": "" if i else group[0]["group"], "count": len(group), "cells": group[i:i + columns]})
    return out


# ----- the Overview's rows

def _needs_repair(step):
    note = (step.note or "").lower()
    return step.state == project_workflow.NEXT and ("needs repair" in note or "broken link" in note)


def next_step_line(state, project):
    """(text, colour) of the next step in a row of the Overview: the step; "Ready
    to archive" once every step is done; a step that is stuck, in amber; a
    saved invoice draft in green. ("", ...) without a workflow."""
    if state is None or not state.steps:
        return "", TEXT_SECONDARY
    step = state.next_step
    if step is not None:
        note = (step.note or "").lower()
        if step.action == "invoice" and "draft" in note:
            return "Invoice: draft saved", SUCCESS
        if _needs_repair(step):
            return "Repair link", WARNING
        return step.name, ACCENT
    if state.complete:
        if project.get("status") == "active":
            return "Ready to archive", ACCENT
        return "All steps done", SUCCESS
    stuck = next((s for s in state.steps
                  if s.state in (project_workflow.BLOCKED, project_workflow.UNKNOWN)), None)
    if stuck is not None:
        why = stuck.reason or stuck.note
        return (f"{stuck.name}: {why}" if why else stuck.name), WARNING
    return "", TEXT_SECONDARY


def when_text(pick):
    """When a project on the board was last worked on, and how."""
    if pick.when is None:
        return ""
    when = project_focus.describe_when(pick.when)
    if pick.what == "Project date":
        return f"dated {when}"
    return f"{pick.what} {when}"
