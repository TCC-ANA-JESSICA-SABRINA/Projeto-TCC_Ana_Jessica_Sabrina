"""Dashboard Streamlit para visualização dos resultados dos experimentos do TCC.

Lê arquivos JSON de results/ — independente de chamadas às LLMs.
Carrega sem erro mesmo quando não há resultados ainda.

Executar:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))

from dashboard.loader import carregar_resultados

st.set_page_config(
    page_title="TCC — Resultados LLM",
    page_icon="🔬",
    layout="wide",
)

st.title("🔬 TCC — Comparação de Estratégias LLM")
st.caption("Resultados da geração automática de testes de API (single-shot vs agentic)")


@st.cache_data(ttl=30)
def _carregar() -> pd.DataFrame:
    return carregar_resultados()


df_original = _carregar()

# ---------------------------------------------------------------------------
# Estado vazio
# ---------------------------------------------------------------------------
if df_original.empty:
    st.info(
        "Nenhum resultado encontrado em `results/`. "
        "Execute os experimentos e recarregue a página.",
        icon="📂",
    )
    st.stop()

# ---------------------------------------------------------------------------
# Filtros na barra lateral
# ---------------------------------------------------------------------------
st.sidebar.header("Filtros")

# Filtro de pilotos — por padrão exibe apenas execuções oficiais
incluir_pilotos = st.sidebar.checkbox("Incluir execuções piloto", value=False)
if not incluir_pilotos and "piloto" in df_original.columns:
    df_original = df_original[~df_original["piloto"].eq(True)]

modelos_disponiveis = sorted(df_original["modelo"].dropna().unique().tolist()) if "modelo" in df_original.columns else []
estrategias_disponiveis = sorted(df_original["estrategia"].dropna().unique().tolist()) if "estrategia" in df_original.columns else []
complexidades_disponiveis = sorted(df_original["complexidade"].dropna().unique().tolist()) if "complexidade" in df_original.columns else []
tarefas_disponiveis = sorted(df_original["tarefa_id"].dropna().unique().tolist()) if "tarefa_id" in df_original.columns else []
repeticoes_disponiveis = sorted(df_original["repeticao"].dropna().unique().tolist()) if "repeticao" in df_original.columns else []
status_disponiveis = sorted(df_original["status"].dropna().unique().tolist()) if "status" in df_original.columns else []

modelos_sel = st.sidebar.multiselect("Modelo", modelos_disponiveis, default=modelos_disponiveis)
estrategias_sel = st.sidebar.multiselect("Estratégia", estrategias_disponiveis, default=estrategias_disponiveis)
complexidades_sel = st.sidebar.multiselect("Complexidade", complexidades_disponiveis, default=complexidades_disponiveis)
tarefas_sel = st.sidebar.multiselect("Tarefa", tarefas_disponiveis, default=tarefas_disponiveis)
repeticoes_sel = st.sidebar.multiselect("Repetição", repeticoes_disponiveis, default=repeticoes_disponiveis)
status_sel = st.sidebar.multiselect("Status", status_disponiveis, default=status_disponiveis)

df = df_original.copy()
if modelos_sel:
    df = df[df["modelo"].isin(modelos_sel)]
if estrategias_sel:
    df = df[df["estrategia"].isin(estrategias_sel)]
if complexidades_sel:
    df = df[df["complexidade"].isin(complexidades_sel)]
if tarefas_sel:
    df = df[df["tarefa_id"].isin(tarefas_sel)]
if repeticoes_sel:
    df = df[df["repeticao"].isin(repeticoes_sel)]
if status_sel:
    df = df[df["status"].isin(status_sel)]

if df.empty:
    st.warning("Nenhum resultado com os filtros selecionados.")
    st.stop()

# ---------------------------------------------------------------------------
# KPIs
# ---------------------------------------------------------------------------
st.subheader("Resumo")
col1, col2, col3, col4, col5 = st.columns(5)

n_total = len(df)
# STATUS "SUCCESS" = experimento concluído com geração e execução dos testes
n_ok = df["status"].isin(["SUCCESS", "concluido"]).sum() if "status" in df.columns else 0
taxa_media = df["taxa_sucesso"].mean() if "taxa_sucesso" in df.columns else None
custo_total = df["custo_usd"].sum() if "custo_usd" in df.columns else None
tempo_medio = df["tempo_execucao_s"].mean() if "tempo_execucao_s" in df.columns else None

col1.metric("Execuções", n_total)
col2.metric("Concluídas", int(n_ok))
col3.metric("Taxa de Sucesso Média", f"{taxa_media:.1%}" if taxa_media is not None and pd.notna(taxa_media) else "—")
col4.metric("Custo Total (USD)", f"${custo_total:.4f}" if custo_total is not None and pd.notna(custo_total) else "—")
col5.metric("Tempo Médio (s)", f"{tempo_medio:.1f}s" if tempo_medio is not None and pd.notna(tempo_medio) else "—")

st.divider()

# ---------------------------------------------------------------------------
# Gráficos
# ---------------------------------------------------------------------------
tab1, tab2, tab3, tab4 = st.tabs(["Qualidade", "Custo & Tokens", "Tempo", "Tabela"])

with tab1:
    st.subheader("Taxa de Sucesso por Modelo e Estratégia")
    if "taxa_sucesso" in df.columns and df["taxa_sucesso"].notna().any():
        fig = px.bar(
            df.groupby(["modelo", "estrategia"], as_index=False)["taxa_sucesso"].mean(),
            x="modelo",
            y="taxa_sucesso",
            color="estrategia",
            barmode="group",
            labels={"taxa_sucesso": "Taxa de Sucesso Média", "modelo": "Modelo", "estrategia": "Estratégia"},
            text_auto=".0%",
        )
        fig.update_yaxes(tickformat=".0%", range=[0, 1.05])
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Dados de taxa de sucesso não disponíveis.")

    st.subheader("Qualidade por Complexidade da Tarefa")
    if "taxa_sucesso" in df.columns and "complexidade" in df.columns and df["taxa_sucesso"].notna().any():
        fig2 = px.box(
            df,
            x="complexidade",
            y="taxa_sucesso",
            color="estrategia",
            labels={"taxa_sucesso": "Taxa de Sucesso", "complexidade": "Complexidade"},
            points="all",
        )
        fig2.update_yaxes(tickformat=".0%")
        st.plotly_chart(fig2, use_container_width=True)

with tab2:
    st.subheader("Custo por Modelo e Estratégia")
    if "custo_usd" in df.columns and df["custo_usd"].notna().any():
        fig3 = px.bar(
            df.groupby(["modelo", "estrategia"], as_index=False)["custo_usd"].sum(),
            x="modelo",
            y="custo_usd",
            color="estrategia",
            barmode="group",
            labels={"custo_usd": "Custo Total (USD)", "modelo": "Modelo", "estrategia": "Estratégia"},
            text_auto="$.4f",
        )
        st.plotly_chart(fig3, use_container_width=True)
    else:
        st.info("Dados de custo não disponíveis.")

    st.subheader("Tokens por Execução")
    if "tokens_saida" in df.columns and df["tokens_saida"].notna().any():
        df_tokens = df.melt(
            id_vars=["modelo", "estrategia"],
            value_vars=["tokens_entrada", "tokens_saida"],
            var_name="tipo",
            value_name="tokens",
        )
        df_tokens["tipo"] = df_tokens["tipo"].map({"tokens_entrada": "Entrada", "tokens_saida": "Saída"})
        fig4 = px.bar(
            df_tokens.groupby(["modelo", "tipo"], as_index=False)["tokens"].mean(),
            x="modelo",
            y="tokens",
            color="tipo",
            barmode="stack",
            labels={"tokens": "Tokens Médios", "modelo": "Modelo", "tipo": "Tipo"},
        )
        st.plotly_chart(fig4, use_container_width=True)

with tab3:
    st.subheader("Tempo de Execução por Modelo e Estratégia")
    if "tempo_execucao_s" in df.columns and df["tempo_execucao_s"].notna().any():
        fig5 = px.box(
            df,
            x="modelo",
            y="tempo_execucao_s",
            color="estrategia",
            labels={"tempo_execucao_s": "Tempo (s)", "modelo": "Modelo"},
            points="all",
        )
        st.plotly_chart(fig5, use_container_width=True)
    else:
        st.info("Dados de tempo não disponíveis.")

    st.subheader("Iterações (Estratégia Agentic)")
    df_agentic = df[df["estrategia"] == "agentic"] if "estrategia" in df.columns else pd.DataFrame()
    if not df_agentic.empty and "iteracoes" in df_agentic.columns and df_agentic["iteracoes"].notna().any():
        fig6 = px.histogram(
            df_agentic,
            x="iteracoes",
            color="modelo",
            barmode="overlay",
            labels={"iteracoes": "Número de Iterações", "count": "Frequência"},
        )
        st.plotly_chart(fig6, use_container_width=True)
    else:
        st.info("Sem dados agentic com os filtros atuais.")

with tab4:
    st.subheader("Resultados Detalhados")
    colunas_tabela = [
        "experimento_id", "modelo", "estrategia", "tarefa_id", "repeticao",
        "complexidade", "status",
        "resultado_geracao", "resultado_testes", "resultado_agentic",
        "testes_passaram", "testes_falharam", "testes_erros", "testes_total", "taxa_sucesso",
        "duracao_pytest_s",
        "custo_usd", "tokens_entrada", "tokens_saida", "tokens_total",
        "tempo_execucao_s", "iteracoes", "stop_reason", "piloto",
    ]
    colunas_existentes = [c for c in colunas_tabela if c in df.columns]
    sort_cols = [c for c in ["modelo", "estrategia", "tarefa_id", "repeticao"] if c in df.columns]
    st.dataframe(
        df[colunas_existentes].sort_values(sort_cols, na_position="last") if sort_cols else df[colunas_existentes],
        use_container_width=True,
        hide_index=True,
    )
    csv = df[colunas_existentes].to_csv(index=False).encode("utf-8")
    st.download_button(
        "⬇️ Exportar CSV",
        data=csv,
        file_name="resultados_tcc.csv",
        mime="text/csv",
    )
