"""Enum/option lists for the UI."""
from __future__ import annotations

from fastapi import APIRouter

from ..industries import valid_industries
from ..models import (COMPANY_TYPES, CONTINENTS, COUNTRIES, EMPLOYEE_RANGES, FUNDING_TYPES,
                      JOB_FUNCTIONS, JOB_LEVELS, SALES_REGIONS)

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/enums")
async def enums() -> dict:
    """All option lists the frontend needs to build multi-selects."""
    return {
        "industries": list(valid_industries()),          # 530 canonical Blitz values
        "job_levels": JOB_LEVELS,
        "job_functions": JOB_FUNCTIONS,
        "employee_ranges": EMPLOYEE_RANGES,
        "company_types": COMPANY_TYPES,
        "continents": CONTINENTS,
        "sales_regions": SALES_REGIONS,
        "funding_types": FUNDING_TYPES,
        "countries": [{"code": c, "name": n} for c, n in COUNTRIES],
    }
