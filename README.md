# 🛒 Agente Inteligente — Mercado Central 24h

Agente de IA con arquitectura **RAG (Retrieval-Augmented Generation)** que responde preguntas
sobre el supermercado "Mercado Central 24h" (México), basándose en:

- Inventario de productos (Excel, 200 SKUs)
- Política de Atención al Cliente y Devoluciones (PDF)
- Preguntas Frecuentes / FAQ (PDF)
- Reglamento Interno y Procedimientos Operativos (PDF)
- Manual de Proveedores y Política de Compras (PDF)

## 🧱 Arquitectura

```
Documentos (PDF/XLSX) — descarga automática
        │
        ▼
 Extracción de texto  (pypdf / pandas)
        │
        ▼
 Limpieza + Chunking (1400 caracteres, overlap 200)
        │
        ▼
 Embeddings (Gemini gemini-embedding-001)
        │
        ▼
 Base vectorial (ChromaDB, local/persistente)
        │
        ▼
 Búsqueda semántica ── pregunta del usuario
        │
        ▼
 Generación de respuesta (Gemini, modelo detectado automáticamente)
        │
        ▼
 Interfaz de chat (Gradio) + Logging (logs.jsonl)
```

## 🛠️ Tecnologías

| Componente        | Herramienta                                                |
|--------------------|-------------------------------------------------------------|
| LLM                | Google Gemini (detección automática del modelo disponible) |
| Embeddings         | Google Gemini (gemini-embedding-001)                         |
| Base vectorial     | ChromaDB                                                     |
| Extracción PDF     | pypdf                                                        |
| Extracción Excel   | pandas / openpyxl                                            |
| Interfaz           | Gradio                                                       |
| Logging            | JSON Lines                                                   |
| Nube (Deploy)      | Oracle Cloud Infrastructure (OCI)                            |

## ▶️ Cómo ejecutar (Google Colab)

1. Abre `Agente_Mercado_Central_24h.ipynb` en Google Colab.
2. Consigue una API Key gratuita de Gemini en https://aistudio.google.com/app/apikey
3. Guárdala como Secret de Colab con el nombre exacto `GEMINI_API_KEY` (ícono de llave 🔑 en la
   barra lateral izquierda) y activa el acceso para este notebook.
4. Ejecuta las celdas en orden (Runtime → Run all).
5. **La celda de indexación (6) tarda varios minutos** (la capa gratuita de Gemini limita a
   ~10-15 peticiones/minuto para embeddings). Puedes detenerla con ⏹️ y volver a correrla más
   tarde: retoma el progreso sin duplicar trabajo.
6. Al final se abrirá un chat (Gradio) con un link público temporal — ábrelo en una pestaña
   nueva del navegador para probar el agente.

### Notas de compatibilidad
El notebook detecta automáticamente qué modelos de Gemini están disponibles para tu cuenta
(los nombres de modelo cambian con frecuencia y algunos quedan restringidos a cuentas antiguas),
por lo que no depende de un nombre de modelo fijo.

## 💬 Ejemplos de preguntas y respuestas reales

**Pregunta:** ¿Cuál es la política de devoluciones de productos perecederos?
**Respuesta:** Detalla los plazos por categoría (frutas y verduras: 24h, carnes/aves/mariscos:
12h con cadena de frío, lácteos: 48h, panadería: 24h, comida preparada: 4h), indicando que basta
una foto por WhatsApp para procesar el reembolso, con 15% de bonificación si se opta por crédito
en la app. Cita las páginas exactas del PDF de origen.

**Pregunta:** ¿Cuánto stock hay del Arroz Blanco Tipo 1 5kg?
**Respuesta:** Identifica las dos marcas disponibles (Verde Valle, SKU MER-001, 150 unidades; y
Diana, SKU MER-004, 120 unidades), citando la fila exacta del inventario.

**Pregunta:** ¿Cuál es el horario del gerente general de la tienda?
**Respuesta:** Reconoce que esa información específica no está en los documentos disponibles,
en vez de inventar una respuesta.

## ☁️ Deploy en OCI

<img width="921" height="608" alt="image" src="https://github.com/user-attachments/assets/3f31c8a9-e876-4712-ab94-c1e7684f6298" />
<img width="921" height="596" alt="image" src="https://github.com/user-attachments/assets/d6abf40e-8f95-45b5-8f8e-adafb1686996" />
<img width="921" height="599" alt="image" src="https://github.com/user-attachments/assets/b52ab264-c37a-469e-b498-a2ec739f83b0" />
<img width="921" height="588" alt="image" src="https://github.com/user-attachments/assets/3d618d0a-d47d-4920-8b92-6161f459b613" />


## 📊 Registro de ejecución

Cada interacción (pregunta, respuesta, fuentes citadas, tiempo de respuesta) se guarda en
`logs.jsonl` para trazabilidad y mejora continua.

## ⚠️ Notas y limitaciones conocidas

- La capa gratuita de la API de Gemini impone límites de tasa estrictos (~10-15 peticiones/min
  para embeddings). Para un volumen de documentos mayor, considera espaciar aún más las
  llamadas o usar un plan de pago.
- La sesión de Colab es efímera: si se cierra, la base vectorial (ChromaDB) se pierde y hay que
  re-indexar desde cero al reabrir el notebook.
