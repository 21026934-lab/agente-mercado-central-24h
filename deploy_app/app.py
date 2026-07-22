"""
Agente Inteligente — Mercado Central 24h
App standalone (sin Colab) para desplegar en OCI.

Reutiliza exactamente la misma lógica RAG validada en el notebook:
descarga de documentos -> extracción -> chunking -> embeddings -> ChromaDB ->
recuperación semántica -> generación con Gemini -> logging.
"""

import os
import re
import json
import time
import random
from datetime import datetime, timezone

import requests
import pandas as pd
from pypdf import PdfReader
import chromadb
import google.generativeai as genai
from flask import Flask, request, jsonify, render_template_string

# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError(
        "❌ No se encontró la variable de entorno GEMINI_API_KEY. "
        "Debes definirla al correr el contenedor, por ejemplo:\n"
        "  docker run -e GEMINI_API_KEY=tu_key ..."
    )

genai.configure(api_key=GEMINI_API_KEY)

DOCS_DIR = "docs"
CHROMA_DIR = "./chroma_db"
LOG_PATH = "logs.jsonl"

FUENTES = {
    "inventario_supermercado.xlsx": "https://cdn1.gnarususercontent.com.br/documents/6/internal/e4dc3cc4-55d5-453b-bc68-3f5ef090fc7f.xlsx",
    "politica_atencion_devoluciones.pdf": "https://cdn1.gnarususercontent.com.br/documents/6/internal/b9abdeaf-ffcb-46c4-8e1b-16935a594875.pdf",
    "faq.pdf": "https://cdn1.gnarususercontent.com.br/documents/6/internal/c0a37625-c8ee-44f2-885f-7b30480d3017.pdf",
    "reglamento_interno_operativo.pdf": "https://cdn1.gnarususercontent.com.br/documents/6/internal/ed99ddc6-bead-47fd-886b-c007c7e36885.pdf",
    "manual_proveedores_compras.pdf": "https://cdn1.gnarususercontent.com.br/documents/6/internal/6ce88d4f-3c95-42c3-aef3-c156e859f000.pdf",
}

CATEGORIAS = {
    "inventario_supermercado.xlsx": "Inventario",
    "politica_atencion_devoluciones.pdf": "Atención al Cliente",
    "faq.pdf": "FAQ",
    "reglamento_interno_operativo.pdf": "Operaciones Internas",
    "manual_proveedores_compras.pdf": "Proveedores y Compras",
}

# --------------------------------------------------------------------------
# 1) Descarga de documentos
# --------------------------------------------------------------------------

def descargar_documentos():
    os.makedirs(DOCS_DIR, exist_ok=True)
    for nombre, url in FUENTES.items():
        ruta = os.path.join(DOCS_DIR, nombre)
        if not os.path.exists(ruta):
            print(f"⬇️  Descargando {nombre}...")
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            with open(ruta, "wb") as f:
                f.write(r.content)
        else:
            print(f"↪️  Ya existe: {nombre}")

# --------------------------------------------------------------------------
# 2) Extracción de contenido
# --------------------------------------------------------------------------

def limpiar_texto(texto):
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    texto = re.sub(r"[ \t]{2,}", " ", texto)
    return texto.strip()

def extraer_pdf(ruta):
    reader = PdfReader(ruta)
    paginas = []
    for i, page in enumerate(reader.pages):
        texto = page.extract_text() or ""
        texto = limpiar_texto(texto)
        if texto:
            paginas.append({"texto": texto, "pagina": i + 1})
    return paginas

def extraer_excel_inventario(ruta):
    df = pd.read_excel(ruta)
    fichas = []
    for idx, row in df.iterrows():
        ficha = (
            f"Producto: {row['Descripción']} | Marca: {row['Marca']} | SKU: {row['SKU']}\n"
            f"Categoría: {row['Categoría']} - {row['Subcategoría']} | Ubicación: {row['Ubicación']}\n"
            f"Stock actual: {row['Stock Actual']} unidades (mínimo: {row['Stock Mínimo']}, máximo: {row['Stock Máximo']})\n"
            f"Precio de venta: ${row['Precio de Venta Unitario']} | Costo unitario: ${row['Costo Unitario']}\n"
            f"Proveedor principal: {row['Proveedor Principal']} | Tiempo de reposición: {row['Tiempo de Reposición']}\n"
            f"Lote: {row['Lote']} | Fecha de vencimiento: {row['Fecha de Vencimiento']}\n"
            f"Código de barras (EAN): {row['Cód. de Barras (EAN)']}"
        )
        fichas.append({"texto": ficha, "fila": idx + 1, "sku": row["SKU"]})
    return fichas

# --------------------------------------------------------------------------
# 3) Chunking
# --------------------------------------------------------------------------

def chunk_texto(texto, tamano=1400, overlap=200):
    chunks = []
    inicio = 0
    while inicio < len(texto):
        fin = inicio + tamano
        fragmento = texto[inicio:fin]
        if fin < len(texto):
            ultimo_espacio = fragmento.rfind(" ")
            if ultimo_espacio > 0:
                fragmento = fragmento[:ultimo_espacio]
                fin = inicio + ultimo_espacio
        chunks.append(fragmento.strip())
        inicio = fin - overlap
    return [c for c in chunks if c]

def construir_documentos():
    documentos = []
    contador_id = 0
    for nombre_archivo, categoria in CATEGORIAS.items():
        ruta = os.path.join(DOCS_DIR, nombre_archivo)
        if nombre_archivo.endswith(".xlsx"):
            for f in extraer_excel_inventario(ruta):
                documentos.append({
                    "id": f"chunk_{contador_id}",
                    "texto": f["texto"],
                    "metadata": {
                        "archivo": nombre_archivo,
                        "categoria": categoria,
                        "ubicacion": f"Fila {f['fila']} (SKU {f['sku']})",
                    },
                })
                contador_id += 1
        else:
            for p in extraer_pdf(ruta):
                for chunk in chunk_texto(p["texto"]):
                    documentos.append({
                        "id": f"chunk_{contador_id}",
                        "texto": chunk,
                        "metadata": {
                            "archivo": nombre_archivo,
                            "categoria": categoria,
                            "ubicacion": f"Página {p['pagina']}",
                        },
                    })
                    contador_id += 1
    return documentos

# --------------------------------------------------------------------------
# 4) Modelos (detección automática, igual que en el notebook)
# --------------------------------------------------------------------------

def elegir_modelo_embedding():
    candidatos = ["models/gemini-embedding-001", "models/text-embedding-004", "models/embedding-001"]
    disponibles = [m.name for m in genai.list_models() if "embedContent" in m.supported_generation_methods]
    for c in candidatos:
        if c in disponibles:
            return c
    if disponibles:
        return disponibles[0]
    raise RuntimeError("No se encontró ningún modelo de embeddings disponible en esta cuenta.")

def elegir_modelo_generacion():
    candidatos = [
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-flash-latest",
    ]
    for c in candidatos:
        try:
            m = genai.GenerativeModel(c)
            m.generate_content("test", generation_config={"max_output_tokens": 5})
            return c
        except Exception:
            continue
    disponibles = [m.name.replace("models/", "") for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
    for d in disponibles:
        try:
            m = genai.GenerativeModel(d)
            m.generate_content("test", generation_config={"max_output_tokens": 5})
            return d
        except Exception:
            continue
    raise RuntimeError("No se encontró ningún modelo de generación utilizable en esta cuenta.")

EMBEDDING_MODEL = None
GENERATION_MODEL = None
modelo_llm = None

def generar_embedding(texto, tarea="retrieval_document", max_reintentos=10):
    espera = 15
    for intento in range(max_reintentos):
        try:
            resultado = genai.embed_content(model=EMBEDDING_MODEL, content=texto, task_type=tarea)
            return resultado["embedding"]
        except Exception as e:
            es_rate_limit = "429" in str(e) or "quota" in str(e).lower()
            if es_rate_limit and intento < max_reintentos - 1:
                espera_real = min(espera, 90) + random.uniform(0, 5)
                print(f"   ⏳ Límite alcanzado, esperando {espera_real:.0f}s (intento {intento+1}/{max_reintentos})...")
                time.sleep(espera_real)
                espera *= 1.7
            else:
                raise

SYSTEM_INSTRUCTION = (
    "Eres el asistente virtual de 'Mercado Central 24h', un supermercado 24/7 en México. "
    "Respondes preguntas basándote ÚNICAMENTE en el contexto que se te proporciona "
    "(inventario, política de atención al cliente, FAQ, reglamento interno y manual de proveedores).\n\n"
    "REGLAS:\n"
    "1. Si la respuesta no está en el contexto proporcionado, dilo claramente: "
    "\"No encontré esa información en los documentos disponibles\". Nunca inventes datos, "
    "precios, políticas o cifras que no estén en el contexto.\n"
    "2. Sé claro y directo: responde primero en 1-3 frases con la información clave, "
    "y solo agrega más detalle (listas, condiciones, excepciones) si el tema lo amerita.\n"
    "3. Cuando cites stock, precios, fechas o cualquier número, sé exacto: usa el mismo "
    "valor que aparece en el contexto, no lo redondees ni lo aproximes.\n"
    "4. NO agregues tú mismo una lista de fuentes o documentos consultados al final de "
    "tu respuesta -- eso ya se muestra aparte, automáticamente, fuera de tu texto.\n"
    "5. Mantén un tono amable y profesional, como el de un asistente de atención al cliente."
)

# --------------------------------------------------------------------------
# 5) Indexación (se ejecuta una sola vez al iniciar el contenedor)
# --------------------------------------------------------------------------

chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)
coleccion = None

def inicializar_indice():
    global coleccion, EMBEDDING_MODEL, GENERATION_MODEL, modelo_llm

    descargar_documentos()

    EMBEDDING_MODEL = elegir_modelo_embedding()
    print(f"🔎 Modelo de embeddings: {EMBEDDING_MODEL}")

    GENERATION_MODEL = elegir_modelo_generacion()
    print(f"✅ Modelo de generación: {GENERATION_MODEL}")

    modelo_llm = genai.GenerativeModel(GENERATION_MODEL, system_instruction=SYSTEM_INSTRUCTION)

    coleccion = chroma_client.get_or_create_collection(name="mercado_central")

    documentos = construir_documentos()
    ids_existentes = set(coleccion.get()["ids"])
    pendientes = [d for d in documentos if d["id"] not in ids_existentes]

    if not pendientes:
        print(f"✅ Ya estaba todo indexado. {coleccion.count()} fragmentos en la base vectorial.")
        return

    print(f"📌 {len(ids_existentes)} fragmentos ya indexados. Faltan {len(pendientes)}.")
    for doc in pendientes:
        embedding = generar_embedding(doc["texto"])
        coleccion.add(
            ids=[doc["id"]],
            embeddings=[embedding],
            documents=[doc["texto"]],
            metadatas=[doc["metadata"]],
        )
        time.sleep(6.0)  # colchón preventivo para el límite gratuito

    print(f"✅ Indexación completa. {coleccion.count()} fragmentos en la base vectorial.")

# --------------------------------------------------------------------------
# 6) RAG: recuperación + generación
# --------------------------------------------------------------------------

def buscar_contexto(pregunta, n_resultados=5):
    emb_pregunta = generar_embedding(pregunta, tarea="retrieval_query")
    resultados = coleccion.query(query_embeddings=[emb_pregunta], n_results=n_resultados)
    fragmentos = []
    for doc, meta in zip(resultados["documents"][0], resultados["metadatas"][0]):
        fragmentos.append({"texto": doc, "meta": meta})
    return fragmentos

def responder(pregunta):
    fragmentos = buscar_contexto(pregunta)
    contexto = "\n\n---\n\n".join(
        f"[Fuente: {f['meta']['archivo']} | {f['meta']['ubicacion']}]\n{f['texto']}"
        for f in fragmentos
    )
    prompt = f"""Contexto recuperado de los documentos internos:

{contexto}

---

Pregunta del usuario: {pregunta}

Responde basándote solo en el contexto anterior."""

    respuesta = modelo_llm.generate_content(prompt)
    fuentes_usadas = sorted(set(f"{f['meta']['archivo']} ({f['meta']['ubicacion']})" for f in fragmentos))
    return respuesta.text, fuentes_usadas

def registrar_interaccion(pregunta, respuesta, fuentes, tiempo_respuesta):
    entrada = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pregunta": pregunta,
        "respuesta": respuesta,
        "fuentes": fuentes,
        "tiempo_respuesta_seg": round(tiempo_respuesta, 2),
    }
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False) + "\n")

# --------------------------------------------------------------------------
# 7) App Flask (interfaz de chat + API)
# --------------------------------------------------------------------------

app = Flask(__name__)

HTML_PAGE = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Mercado Central 24h — Asistente Virtual</title>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<style>
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; max-width: 720px; margin: 0 auto; padding: 20px; background: #f7f7f8; }
  h1 { font-size: 1.4rem; }
  .aviso { background: #fff3cd; border: 1px solid #ffe69c; padding: 10px 14px; border-radius: 8px; font-size: 0.9rem; margin-bottom: 16px; }
  #chat { background: white; border-radius: 12px; padding: 16px; min-height: 300px; max-height: 55vh; overflow-y: auto; border: 1px solid #ddd; }
  .msg { margin-bottom: 14px; }
  .user { text-align: right; color: #0b57d0; }
  .bot { text-align: left; color: #222; white-space: pre-wrap; }
  .fuentes { font-size: 0.8rem; color: #666; margin-top: 4px; }
  form { display: flex; gap: 8px; margin-top: 12px; }
  input[type=text] { flex: 1; padding: 10px; border-radius: 8px; border: 1px solid #ccc; }
  button { padding: 10px 16px; border-radius: 8px; border: none; background: #0b57d0; color: white; cursor: pointer; }
  button:disabled { background: #aaa; }
</style>
</head>
<body>
  <h1>🛒 Asistente Virtual — Mercado Central 24h</h1>
  <div class="aviso">⚠️ Estás hablando con un <b>agente de inteligencia artificial</b>, no con una persona.</div>
  <div id="chat"></div>
  <form id="form">
    <input type="text" id="pregunta" placeholder="Escribe tu pregunta..." autocomplete="off" required>
    <button type="submit" id="btn">Enviar</button>
  </form>

<script>
const chat = document.getElementById('chat');
const form = document.getElementById('form');
const input = document.getElementById('pregunta');
const btn = document.getElementById('btn');

function addMsg(texto, tipo) {
  const div = document.createElement('div');
  div.className = 'msg ' + tipo;
  div.textContent = texto;
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  return div;
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const pregunta = input.value.trim();
  if (!pregunta) return;
  addMsg(pregunta, 'user');
  input.value = '';
  btn.disabled = true;
  const cargando = addMsg('Pensando...', 'bot');

  try {
    const resp = await fetch('/api/preguntar', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({pregunta})
    });
    const data = await resp.json();
    cargando.textContent = data.respuesta;
    if (data.fuentes && data.fuentes.length) {
      const f = document.createElement('div');
      f.className = 'fuentes';
      f.textContent = '📎 Fuentes: ' + data.fuentes.join(', ');
      cargando.appendChild(document.createElement('br'));
      cargando.appendChild(f);
    }
  } catch (err) {
    cargando.textContent = '⚠️ Ocurrió un error. Intenta de nuevo.';
  } finally {
    btn.disabled = false;
  }
});
</script>
</body>
</html>
"""

@app.route("/")
def home():
    return render_template_string(HTML_PAGE)

@app.route("/api/preguntar", methods=["POST"])
def api_preguntar():
    data = request.get_json(force=True)
    pregunta = (data or {}).get("pregunta", "").strip()
    if not pregunta:
        return jsonify({"error": "Pregunta vacía"}), 400

    inicio = time.time()
    try:
        respuesta, fuentes = responder(pregunta)
        duracion = time.time() - inicio
        registrar_interaccion(pregunta, respuesta, fuentes, duracion)
        return jsonify({"respuesta": respuesta, "fuentes": fuentes})
    except Exception as e:
        duracion = time.time() - inicio
        return jsonify({"respuesta": f"⚠️ Ocurrió un error: {str(e)[:200]}", "fuentes": []}), 500

@app.route("/health")
def health():
    return jsonify({"status": "ok", "fragmentos_indexados": coleccion.count() if coleccion else 0})


if __name__ == "__main__":
    print("🚀 Iniciando Agente Mercado Central 24h...")
    inicializar_indice()
    port = int(os.environ.get("PORT", 8080))
    print(f"🌐 Servidor escuchando en el puerto {port}")
    app.run(host="0.0.0.0", port=port)
