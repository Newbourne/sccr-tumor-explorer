"""Local, read-only HTTP interface for the registry comparison."""

from contextlib import closing
import json
import sqlite3
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sccr.data.overview import cohort_summary, top_regions, yearly_records
from sccr.data.registry import DISPLAY_FIELDS, FILTERS, SORTS, cohort_where, connect, search
from sccr.data.variable_comparison import AGE_CATEGORIES, VARIABLES, comparison_data, display_categories

app = FastAPI(title="SCCR Tumor Explorer API")


def open_registry():
    try:
        return connect()
    except sqlite3.OperationalError as error:
        raise HTTPException(status_code=503, detail="The local registry database could not be opened.") from error


@app.get("/api/registry/overview")
def registry_overview():
    cohort = cohort_where("", {})
    with closing(open_registry()) as connection, connection:
        connection.execute("BEGIN")
        return {
            "summary": dict(cohort_summary(connection, cohort)),
            "years": json.loads(yearly_records(connection, cohort).to_json(orient="records")),
            "regions": json.loads(top_regions(connection, cohort).to_json(orient="records")),
        }


@app.get("/api/registry/records")
def registry_records(
    query: Annotated[str, Query(max_length=200)] = "",
    page: Annotated[int, Query(ge=0, le=10000)] = 0,
):
    with closing(open_registry()) as connection, connection:
        connection.execute("BEGIN")
        total, current_page, records = search(connection, query, {}, next(iter(SORTS)), page, 25)
    return {"total": total, "page": current_page, "page_size": 25,
            "fields": list(DISPLAY_FIELDS), "records": [dict(record) for record in records]}

FilterValue = Annotated[str, Field(max_length=300)] | Annotated[int, Field(ge=-(2**63), lt=2**63)]
Year = Annotated[int, Field(ge=1, le=9998)]
Age = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class CohortFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    search: str = Field(default="", max_length=200)
    filters: dict[str, Annotated[list[FilterValue], Field(max_length=100)]] = Field(
        default_factory=dict, max_length=len(FILTERS),
    )
    diagnosis_years: Annotated[list[Year], Field(min_length=2, max_length=2)] | None = None
    age_years: Annotated[list[Age], Field(min_length=2, max_length=2)] | None = None
    include_unknown_age: bool = False
    site_code_prefix: str = Field(default="", max_length=30)
    age_bands: Annotated[list[str], Field(max_length=len(AGE_CATEGORIES))] = Field(default_factory=list)

    @field_validator("filters")
    @classmethod
    def validate_filter_fields(cls, filters):
        if filters.keys() - set(FILTERS):
            raise ValueError(f"Filter fields must be one of: {', '.join(FILTERS)}")
        return {key: list(dict.fromkeys(values)) for key, values in filters.items() if values}

    @field_validator("age_bands")
    @classmethod
    def validate_age_bands(cls, bands):
        if set(bands) - set(AGE_CATEGORIES):
            raise ValueError(f"Age bands must be one of: {', '.join(AGE_CATEGORIES)}")
        return [band for band in AGE_CATEGORIES if band in bands]

    @model_validator(mode="after")
    def normalize_filters(self) -> "CohortFilters":
        for bounds in (self.diagnosis_years, self.age_years):
            if bounds is not None and bounds[0] > bounds[1]:
                raise ValueError("Range start must be less than or equal to its end.")
        self.search = " ".join(self.search.split()).casefold()
        self.site_code_prefix = self.site_code_prefix.strip().casefold()
        self.include_unknown_age = self.age_years is not None and self.include_unknown_age
        return self


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    rows: str
    columns: str
    cohort: CohortFilters = Field(default_factory=CohortFilters)

    @field_validator("rows", "columns")
    @classmethod
    def validate_variable(cls, variable):
        if variable not in VARIABLES:
            raise ValueError(f"Variable must be one of: {', '.join(VARIABLES)}")
        return variable

    @model_validator(mode="after")
    def validate_axes(self) -> "ComparisonRequest":
        if self.rows == self.columns:
            raise ValueError("Choose different variables for rows and columns.")
        return self


@app.get("/api/compare-variables/options")
def comparison_options():
    return {"variables": list(VARIABLES), "filter_fields": list(FILTERS), "age_bands": AGE_CATEGORIES}


@app.post("/api/compare-variables")
def compare_variables(request: ComparisonRequest):
    filters = request.cohort
    where = cohort_where(
        filters.search, filters.filters, filters.diagnosis_years, filters.age_years,
        filters.include_unknown_age, filters.site_code_prefix,
    )
    with closing(open_registry()) as connection:
        data, records, dogs = comparison_data(
            connection, where, request.rows, request.columns, filters.age_bands,
        )

    cells = data.rename(columns={
        "Row category": "row_category",
        "Column category": "column_category",
        "Records": "records",
        "Distinct dogs": "distinct_dogs",
        "Row records": "row_records",
        "Column records": "column_records",
        "Row distinct dogs": "row_distinct_dogs",
        "Column distinct dogs": "column_distinct_dogs",
        "Row %": "row_percent",
        "Column %": "column_percent",
    })
    return {
        "rows": request.rows,
        "columns": request.columns,
        "row_categories": display_categories(data, "Row", request.rows),
        "column_categories": display_categories(data, "Column", request.columns),
        "records": records,
        "distinct_dogs": dogs,
        "applied_filters": filters.model_dump(),
        "cells": json.loads(cells.to_json(orient="records", double_precision=15)),
    }
