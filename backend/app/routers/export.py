"""CSV / XLSX download for in-app result tables (Companies / Staff / Waterfall / People preview).

The bulk PULL deliverable stays Google Sheets (natively downloadable). This covers the live tables.
"""
from __future__ import annotations

import csv
import io
import os
import re
import tempfile

from fastapi import APIRouter
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api", tags=["export"])


class ExportBody(BaseModel):
    rows: list[dict] = Field(default_factory=list)
    tab: str = "leads"
    columns: list[str] | None = None          # explicit header order (else inferred from row keys)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", (name or "export").strip()) or "export"


def _cols(body: ExportBody) -> list[str]:
    if body.columns:
        return body.columns
    return list(body.rows[0].keys()) if body.rows else ["(no data)"]


@router.post("/export/csv")
async def export_csv(body: ExportBody):
    cols = _cols(body)
    buf = io.StringIO()
    buf.write("﻿")                        # UTF-8 BOM so Excel opens it correctly
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in body.rows:
        w.writerow({c: r.get(c, "") for c in cols})
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{_safe(body.tab)}.csv"'})


@router.post("/export/xlsx")
async def export_xlsx(body: ExportBody):
    from openpyxl import Workbook
    cols = _cols(body)
    wb = Workbook()
    ws = wb.active
    ws.title = (body.tab or "leads")[:31]
    ws.append(cols)
    ws.freeze_panes = "A2"
    for r in body.rows:
        ws.append([r.get(c, "") for c in cols])
    fd, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    wb.save(path)
    return FileResponse(path, filename=f"{_safe(body.tab)}.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
