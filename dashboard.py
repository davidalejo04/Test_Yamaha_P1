import re
from collections import Counter

import pandas as pd
import plotly.express as px
import pyodbc
import streamlit as st

SERVIDOR_SQL = "MONCHS"
BASE_SQL = "TEST"
CADENA_CONEXION = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    f"SERVER={SERVIDOR_SQL};DATABASE={BASE_SQL};"
    "Trusted_Connection=yes;TrustServerCertificate=yes;"
)

CONSULTA = """
SELECT r.red, t.tipo, f.texto, f.cuenta_oficial, f.fecha
FROM social.fact_mencion f
JOIN social.dim_red r ON r.red_id = f.red_id
JOIN social.dim_tipo t ON t.tipo_id = f.tipo_id
"""

RE_URL = re.compile(r"https?://\S+|www\.\S+")
RE_MENCION = re.compile(r"[@#]\w+")
RE_PALABRA = re.compile(r"[a-záéíóúñü]{3,}")

PALABRAS_EXCLUIDAS = {
    "yamaha", "para", "pero", "como", "esta", "este", "esto", "esos", "esas", "todo",
    "todos", "muy", "más", "mas", "por", "con", "del", "las", "los", "una", "uno", "que",
    "son", "hay", "fue", "ser", "sus", "tiene", "tienen", "también", "tambien", "cuando",
    "porque", "sobre", "desde", "hasta", "entre", "aqui", "aquí", "they", "the", "and",
    "that", "this", "with", "for", "you", "are", "was", "not", "but", "your", "from",
    "have", "just", "like", "its", "his", "her", "all", "can", "what", "about",
    "era", "solo", "nada", "primer", "new", "great",
    "unos", "unas", "ese", "esa", "sino", "aunque", "pues", "entonces", "ademas", "además",
    "mientras", "donde", "según", "segun", "tampoco", "which", "when", "where", "while",
    "than", "then", "there", "their", "they", "into", "also", "too", "who", "been", "being",
    "how", "would", "could", "should", "will", "had", "has", "our", "ours", "you're",
    "really", "very", "still", "out", "one", "more", "get",
}

POSITIVAS = {
    "bueno", "buena", "buenos", "buenas", "excelente", "genial", "increible", "increíble",
    "encanta", "encantan", "recomiendo", "calidad", "felicidades", "gracias", "bonita",
    "bonito", "chevere", "chévere", "mejor", "mejores", "feliz", "top", "love", "great",
    "good", "awesome", "nice", "best", "amazing", "cool", "recommend", "perfect", "happy",
    "thanks", "thank",
}

NEGATIVAS = {
    "malo", "mala", "malos", "malas", "horrible", "pesimo", "pésimo", "terrible", "problema",
    "problemas", "falla", "fallas", "queja", "quejas", "estafa", "caro", "cara", "feo", "odio",
    "peor", "peores", "decepcion", "decepción", "defecto", "defectuoso", "bad", "worst", "hate",
    "broken", "scam", "awful", "poor", "sucks", "expensive", "fail",
}

SENTIMIENTOS = ["positivo", "neutro", "negativo"]


def clasificar_sentimiento(texto):
    palabras = RE_PALABRA.findall(str(texto or "").lower())
    positivas = sum(1 for p in palabras if p in POSITIVAS)
    negativas = sum(1 for p in palabras if p in NEGATIVAS)
    if positivas > negativas:
        return "positivo"
    if negativas > positivas:
        return "negativo"
    return "neutro"


def palabras_frecuentes(textos, limite=20):
    contador = Counter()
    for texto in textos:
        limpio = RE_MENCION.sub(" ", RE_URL.sub(" ", str(texto or "").lower()))
        for palabra in RE_PALABRA.findall(limpio):
            if palabra not in PALABRAS_EXCLUIDAS:
                contador[palabra] += 1
    return pd.DataFrame(contador.most_common(limite), columns=["palabra", "frecuencia"])


@st.cache_data(ttl=600)
def cargar_datos():
    with pyodbc.connect(CADENA_CONEXION) as conexion:
        cursor = conexion.cursor()
        cursor.execute(CONSULTA)
        columnas = [columna[0] for columna in cursor.description]
        return pd.DataFrame.from_records(cursor.fetchall(), columns=columnas)


st.set_page_config(page_title="Yamaha · menciones", layout="wide")
st.title("Menciones de Yamaha en redes sociales")

try:
    datos = cargar_datos()
except pyodbc.Error:
    st.error("No se pudo conectar a SQL Server (MONCHS / TEST). Revisa la conexión y vuelve a intentarlo.")
    st.stop()

if datos.empty:
    st.warning("No hay menciones en social.fact_mencion. Ejecuta EXEC social.cargar_modelo; primero.")
    st.stop()

datos["sentimiento"] = datos["texto"].map(clasificar_sentimiento)

col_palabras, col_sentimiento = st.columns(2)

with col_palabras:
    st.subheader("Palabras más usadas")
    frecuentes = palabras_frecuentes(datos["texto"])
    fig_palabras = px.bar(frecuentes, x="frecuencia", y="palabra", orientation="h")
    fig_palabras.update_layout(yaxis={"categoryorder": "total ascending"}, height=520)
    st.plotly_chart(fig_palabras)

with col_sentimiento:
    st.subheader("Sensación por red social")
    conteo = (
        datos.groupby(["red", "sentimiento"]).size().reset_index(name="menciones")
    )
    fig_sentimiento = px.bar(
        conteo,
        x="red",
        y="menciones",
        color="sentimiento",
        barmode="group",
        category_orders={"sentimiento": SENTIMIENTOS},
        color_discrete_map={"positivo": "#2e7d32", "neutro": "#9e9e9e", "negativo": "#c62828"},
    )
    fig_sentimiento.update_layout(height=520)
    st.plotly_chart(fig_sentimiento)

st.caption(
    f"{len(datos)} menciones · clasificación por léxico propio (palabras positivas y negativas en español e inglés)."
)
