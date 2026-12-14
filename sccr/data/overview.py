"""Read-only registry summaries shared by Streamlit and FastAPI."""

import pandas as pd

from sccr.data.registry import AGE, ANATOMY, BREED, DIAGNOSIS, DOG, identifier

DOG_COUNT = f"COUNT(DISTINCT {identifier(DOG)})"
YEAR = f"substr({identifier(DIAGNOSIS)}, 1, 4)"


def cohort_summary(connection, cohort):
    where, parameters = cohort
    age = identifier(AGE)
    return connection.execute(
        f"""SELECT COUNT(*) AS records, {DOG_COUNT} AS dogs,
        COUNT(DISTINCT {identifier(BREED)}) AS breeds,
        COUNT(*) - COUNT({identifier(DOG)}) AS missing_ids,
        COUNT(*) - COUNT(CASE WHEN typeof({age}) IN ('integer', 'real') THEN 1 END) AS missing_ages
        FROM tumors {where}""",
        parameters,
    ).fetchone()


def yearly_records(connection, cohort):
    where, parameters = cohort
    return pd.read_sql_query(
        f"""SELECT {YEAR} AS Year, COUNT(*) AS Records, {DOG_COUNT} AS Dogs
        FROM tumors {where} GROUP BY Year ORDER BY Year""",
        connection, params=parameters,
    )


def top_regions(connection, cohort):
    where, parameters = cohort
    region = identifier(ANATOMY)
    return pd.read_sql_query(
        f"""SELECT {region} AS Region, COUNT(*) AS Records, {DOG_COUNT} AS Dogs
        FROM tumors {where} GROUP BY Region ORDER BY Records DESC, Region LIMIT 10""",
        connection, params=parameters,
    )
