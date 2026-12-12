from pathlib import Path

import pandas as pd

arquivo = Path(__file__).with_name("Dataset SCCR, 2008-2020.xlsx")
dados = pd.read_excel(arquivo, sheet_name="Tumor data", engine="openpyxl")
dados = dados.dropna(how="all")

print(f"Linhas com dados: {len(dados):,}")
print(f"Colunas: {len(dados.columns)}")

campos = ["Analysis", "Sex", "Tumor biological behavior"]

for campo in campos:
    print(f"\n{campo}")
    print(dados[campo].value_counts(dropna=False).to_string())

print("\nLocalizações registradas com referência à mama")
localizacao = dados["Tumor topography site and subsite"].astype("string")
mamarias = localizacao.str.contains(r"mammary|breast", case=False, na=False)

print(
    dados.loc[mamarias, ["Tumor topography code", "Tumor topography site and subsite"]]
    .value_counts()
    .to_string()
)