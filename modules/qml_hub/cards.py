"""What the project cards and the timeline show, the same for every category.

card() describes a project, lines() puts them under their headings: a line is one row of the grid, or one project in
the list (which is a grid of one column).
"""
from itertools import groupby

import project_focus
import project_listing
from pipeline_categories import kind_style, project_type_info

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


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
