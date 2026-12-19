/** One string catalog, one locale context, one glossary.
 *
 * Components never hardcode user-facing text: they ask `t` for a key and the catalog answers in the
 * active locale. The provider resolves the locale from `gp.locale`, then the browser language, and
 * an override in the Estado destination writes `gp.locale` back.
 */

import {
  createContext,
  createElement,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export type Locale = "es" | "en";

export const LOCALES: readonly Locale[] = ["es", "en"];
export const LOCALE_KEY = "gp.locale";

/** The domain words, in both languages. One glossary, so a term is translated the same everywhere. */
export const GLOSSARY: Record<string, { es: string; en: string }> = {
  person: { es: "Persona", en: "Person" },
  tree: { es: "Árbol", en: "Tree" },
  claim: { es: "Afirmación", en: "Claim" },
  source: { es: "Fuente", en: "Source" },
  evidence: { es: "Evidencia", en: "Evidence" },
  proof: { es: "Prueba", en: "Proof" },
  band: { es: "Banda de confianza", en: "Confidence band" },
  coverage: { es: "Cobertura", en: "Coverage" },
  review: { es: "Revisión", en: "Review" },
  witness: { es: "Testigo", en: "Witness" },
};

export const catalog = {
  // Destinations and sections (the shell's navigation).
  "nav.destination.arbol": { es: "Árbol", en: "Tree" },
  "nav.destination.investigacion": { es: "Investigación", en: "Research" },
  "nav.destination.documentos": { es: "Documentos", en: "Documents" },
  "nav.destination.decisiones": { es: "Decisiones", en: "Decisions" },
  "nav.destination.estado": { es: "Estado", en: "Status" },
  "nav.section.tree": { es: "🌳 Árbol Genealógico", en: "🌳 Family Tree" },
  "nav.section.timeline": { es: "📅 Línea de Tiempo", en: "📅 Timeline" },
  "nav.section.world-map": { es: "🗺️ Mapa Mundial", en: "🗺️ World Map" },
  "nav.section.coherence": { es: "🛡️ Coherencia & Alertas", en: "🛡️ Coherence & Alerts" },
  "nav.section.deep-research": { es: "🧭 Deep Research", en: "🧭 Deep Research" },
  "nav.section.research": { es: "🔍 Búsqueda & GraphRAG", en: "🔍 Search & GraphRAG" },
  "nav.section.sources": { es: "🌐 Fuentes & Archivos", en: "🌐 Sources & Archives" },
  "nav.section.discovery": { es: "🏛️ Descubrimiento", en: "🏛️ Discovery" },
  "nav.section.ingest": { es: "📥 Ingesta Documental", en: "📥 Document Ingest" },
  "nav.section.review": { es: "📋 Revisión & Hallazgos", en: "📋 Review & Findings" },
  "nav.section.ai-status": { es: "🤖 Servidor IA", en: "🤖 Model Server" },
  "nav.section.dashboard": { es: "📊 Panel de Cobertura", en: "📊 Coverage Dashboard" },
  "nav.personTab": { es: "👤 Ficha", en: "👤 Person" },
  "nav.mainLabel": { es: "Navegación principal", en: "Main navigation" },
  "nav.sectionLabel": { es: "Navegación de secciones", en: "Section navigation" },

  // Header: branding, tree controls.
  "header.tagline": {
    es: "MyHeritage Local-First · Evidencia de Grado Forense",
    en: "MyHeritage Local-First · Forensic-Grade Evidence",
  },
  "header.activeTree": { es: "Árbol Activo:", en: "Active tree:" },
  "header.selectTree": { es: "Seleccionar árbol", en: "Select tree" },
  "header.personCount": { es: "{count} personas", en: "{count} people" },
  "header.packs": { es: "Packs: {packs}", en: "Packs: {packs}" },
  "header.packsTitle": {
    es: "Packs de Registros Abiertos configurados",
    en: "Configured open-record packs",
  },
  "header.deleteTree": { es: "🗑️ Eliminar", en: "🗑️ Delete" },
  "header.deleteTreeTitle": {
    es: "Eliminar este árbol del espacio de trabajo",
    en: "Delete this tree from the workspace",
  },
  "header.newTree": { es: "+ Nuevo Árbol", en: "+ New Tree" },
  "header.newTreeTitle": {
    es: "Crear un nuevo árbol genealógico independiente",
    en: "Create a new independent family tree",
  },
  "header.importGedcom": { es: "📥 Importar GEDCOM", en: "📥 Import GEDCOM" },
  "header.importGedcomTitle": {
    es: "Importar archivo GEDCOM de MyHeritage, FamilySearch o estándar",
    en: "Import a GEDCOM file from MyHeritage, FamilySearch or standard",
  },
  "header.loadError": {
    es: "No se pudieron cargar los árboles del espacio.",
    en: "The workspace trees could not be loaded.",
  },
  "header.switchError": { es: "Error cambiando de árbol", en: "Error switching trees" },
  "header.deleteError": { es: "Error al eliminar el árbol", en: "Error deleting the tree" },
  "header.nameRequired": { es: "El nombre del árbol es requerido.", en: "The tree name is required." },
  "header.createError": { es: "Error creando nuevo árbol", en: "Error creating the new tree" },
  "header.resetTree": {
    es: "🌳 Volver a Árbol Predeterminado",
    en: "🌳 Back to the Default Tree",
  },

  // Header: the two dialogs.
  "header.deleteTitle": { es: "⚠️ Eliminar Árbol Genealógico", en: "⚠️ Delete Family Tree" },
  "header.deleteMessage": {
    es: "¿Estás seguro de que deseas eliminar permanentemente el árbol \"{name}\" ({count} personas)? Esta acción eliminará de forma irreversible su base de datos local y todos los registros asociados a este árbol.",
    en: "Delete the tree \"{name}\" ({count} people) permanently? This irreversibly removes its local database and every record associated with it.",
  },
  "header.deleting": { es: "Eliminando...", en: "Deleting…" },
  "header.confirmDelete": { es: "Sí, Eliminar Árbol", en: "Yes, Delete Tree" },
  "header.cancel": { es: "Cancelar", en: "Cancel" },
  "header.createTitle": {
    es: "🌱 Crear Nuevo Árbol Genealógico",
    en: "🌱 Create a New Family Tree",
  },
  "header.treeName": { es: "Nombre del Árbol:", en: "Tree name:" },
  "header.treeNamePlaceholder": {
    es: "ej. Familia Mirón - Ramas Argentina, Polonia, España e Italia",
    en: "e.g. Mirón family - Argentine, Polish, Spanish and Italian branches",
  },
  "header.description": { es: "Descripción:", en: "Description:" },
  "header.descriptionPlaceholder": {
    es: "ej. Abuelos nacidos en Polonia y España, bisabuela en Italia, descendientes en Argentina...",
    en: "e.g. grandparents born in Poland and Spain, great-grandmother in Italy, descendants in Argentina…",
  },
  "header.packsLabel": {
    es: "Packs de Registros & Corredores Migratorios:",
    en: "Record packs & migration corridors:",
  },
  "header.packsHelp": {
    es: "Seleccione uno o más países para que sus archivos, parroquias y registros civiles abiertos estén disponibles en la investigación.",
    en: "Select one or more countries so their open archives, parishes and civil records are available to research.",
  },
  "header.creating": { es: "Creando...", en: "Creating…" },
  "header.create": { es: "Crear Árbol", en: "Create Tree" },

  // Header: the pack list.
  "header.pack.all.label": {
    es: "🌐 Todos los Países / Multi-origen (Recomendado)",
    en: "🌐 All Countries / Multi-origin (Recommended)",
  },
  "header.pack.all.desc": {
    es: "AR, ES, IT, PL, US (Ideal para familias con ramas de inmigración combinadas)",
    en: "AR, ES, IT, PL, US (best for families with combined migration branches)",
  },
  "header.pack.ar.label": { es: "🇦🇷 Argentina", en: "🇦🇷 Argentina" },
  "header.pack.ar.desc": {
    es: "CEMLA, Archivo General de la Nación, Registro Civil, Censos 1869/1895",
    en: "CEMLA, Archivo General de la Nación, Registro Civil, 1869/1895 censuses",
  },
  "header.pack.es.label": { es: "🇪🇸 España", en: "🇪🇸 Spain" },
  "header.pack.es.desc": {
    es: "PARES, Archivos Diocesanos, Registro Civil, BNE",
    en: "PARES, diocesan archives, Registro Civil, BNE",
  },
  "header.pack.it.label": { es: "🇮🇹 Italia", en: "🇮🇹 Italy" },
  "header.pack.it.desc": {
    es: "Portale Antenati, CISEI Emigrazione, Registri Parrocchiali",
    en: "Portale Antenati, CISEI Emigrazione, parish registers",
  },
  "header.pack.pl.label": { es: "🇵🇱 Polonia", en: "🇵🇱 Poland" },
  "header.pack.pl.desc": {
    es: "Geneteka (PTG), Szukaj w Archiwach, BaSIA, Polona",
    en: "Geneteka (PTG), Szukaj w Archiwach, BaSIA, Polona",
  },
  "header.pack.us.label": { es: "🇺🇸 Estados Unidos", en: "🇺🇸 United States" },
  "header.pack.us.desc": {
    es: "NARA, Ellis Island, Censos Federales",
    en: "NARA, Ellis Island, federal censuses",
  },

  // The person control.
  "person.search": { es: "buscar persona", en: "search person" },
  "person.searchPlaceholder": {
    es: "Buscar persona por nombre o id…",
    en: "Search a person by name or id…",
  },
  "person.open": { es: "Abrir {label}", en: "Open {label}" },

  // The router.
  "router.loading": { es: "Cargando sección…", en: "Loading section…" },
  "router.unknownSection": { es: "Sección desconocida.", en: "Unknown section." },
  "router.readingChain": { es: "Leyendo la cadena…", en: "Reading the chain…" },
  "router.chainError": { es: "No se pudo leer la cadena.", en: "The chain could not be read." },
  "router.boundaryTitle": {
    es: "Error al cargar esta sección del espacio de trabajo",
    en: "Error loading this workspace section",
  },

  // The shell.
  "shell.headerBoundaryTitle": {
    es: "Error al cargar la barra de navegación del árbol",
    en: "Error loading the tree navigation bar",
  },
  "shell.treeError": {
    es: "No se pudo leer el árbol de personas.",
    en: "The people tree could not be read.",
  },
  "shell.aiError": {
    es: "No se pudo consultar el servidor IA.",
    en: "The model server could not be queried.",
  },

  // Dialogs.
  "dialog.close": { es: "Cerrar", en: "Close" },
  "dialog.confirm": { es: "Confirmar", en: "Confirm" },
  "dialog.cancel": { es: "Cancelar", en: "Cancel" },

  // Estado: the dashboard and the locale override.
  "dashboard.reading": { es: "Leyendo la base de datos…", en: "Reading the database…" },
  "dashboard.coverageError": {
    es: "No se pudo leer el informe de cobertura",
    en: "The coverage report could not be read",
  },
  "locale.heading": { es: "Idioma", en: "Language" },
  "locale.es": { es: "Español", en: "Spanish" },
  "locale.en": { es: "English", en: "English" },

  // The model server panel (Estado).
  "ai.title": { es: "Servidor de modelo", en: "Model server" },
  "ai.notAsked": {
    es: "Aún no consultado: ejecute `gpro ai preflight` para ver qué puede hacer el servidor.",
    en: "Not asked yet: run `gpro ai preflight` to see what the server can do.",
  },
  "ai.probeError": { es: "Error probando servidor IA", en: "Error probing the model server" },
  "ai.probing": { es: "Sondeando...", en: "Probing..." },
  "ai.probe": { es: "Probar Conexión", en: "Test Connection" },
  "ai.cached": { es: "Sondeo en caché", en: "Cached probe" },

  // Archive discovery (Investigación).
  "discovery.title": { es: "Descubrimiento en archivos", en: "Archive discovery" },
  "discovery.tosReviewed": { es: "ToS revisados {date}", en: "ToS reviewed {date}" },
  "discovery.terms": { es: "términos", en: "terms" },
  "discovery.name": { es: "Nombre", en: "Name" },
  "discovery.eventPlace": { es: "Lugar del evento", en: "Event place" },
  "discovery.searching": { es: "Buscando…", en: "Searching…" },
  "discovery.search": { es: "Buscar en archivos", en: "Search archives" },
  "discovery.found": {
    es: "{total} registro(s) encontrados; mostrando {shown}.",
    en: "{total} record(s) found; showing {shown}.",
  },
  "discovery.record": { es: "registro", en: "record" },
  "discovery.open": { es: "Abrir registro de la fuente", en: "Open source record" },

  // Identity review (Decisiones).
  "identity.title": { es: "Revisión de identidad", en: "Identity review" },
  "identity.note": {
    es: "Las coincidencias respaldadas por fuentes son sugerencias. Confirmar registra su decisión; no fusiona ni elimina personas.",
    en: "Source-backed matches are suggestions. A confirmation records your decision; it does not merge or delete people.",
  },
  "identity.loading": {
    es: "Cargando candidatos de identidad…",
    en: "Loading identity candidates…",
  },
  "identity.empty": { es: "Nada en espera.", en: "Nothing waiting." },
  "identity.sourceRecord": { es: "Registro de origen: {ref}", en: "Source record: {ref}" },
  "identity.score": { es: "puntaje", en: "score" },
  "identity.decisionReason": { es: "Motivo de la decisión", en: "Decision reason" },
  "identity.confirm": { es: "Confirmar coincidencia", en: "Confirm match" },
  "identity.reject": { es: "Rechazar coincidencia", en: "Reject match" },
  "identity.reasonRequired": {
    es: "Agregue un motivo antes de registrar esta decisión de identidad.",
    en: "Add a reason before recording this identity decision.",
  },
  "identity.recorded": { es: "Decisión registrada.", en: "Decision recorded." },
  "identity.recordedNoMerge": {
    es: "Decisión registrada ({outcome}); los dos registros de Persona no se fusionaron.",
    en: "Decision recorded ({outcome}); the two Person records were not merged.",
  },

  // The review queue (Decisiones).
  "review.title": { es: "Cola de revisión", en: "Review queue" },
  "review.note": {
    es: "Una máquina leyó una página. Nada de esto es un hecho hasta que usted lo diga: aceptar lo vuelve una hipótesis, y la puerta de prueba todavía tiene que coincidir.",
    en: "A machine read a page. Nothing below is a fact until you say so: accepting makes it a hypothesis, and the proof gate still has to agree.",
  },
  "review.loading": { es: "Cargando la cola…", en: "Loading the queue…" },
  "review.empty": { es: "Nada en espera.", en: "Nothing waiting." },

  // Coherence (Decisiones).
  "coherence.aria": { es: "verificador de coherencia del árbol", en: "tree consistency checker" },
  "coherence.title": {
    es: "🛡️ Verificador de Coherencia Genealógica",
    en: "🛡️ Genealogical Consistency Checker",
  },
  "coherence.recheck": { es: "🔄 Re-verificar Árbol", en: "🔄 Re-check Tree" },
  "coherence.checking": { es: "Verificando árbol...", en: "Checking tree..." },
  "coherence.subtitle": {
    es: "Auditoría biológica y cronológica automática para detectar anomalías, nacimientos imposibles, anacronismos y discrepancias en fechas de vida.",
    en: "Automatic biological and chronological audit for anomalies, impossible births, anachronisms and discrepancies in life dates.",
  },
  "coherence.error": {
    es: "Error ejecutando verificación de coherencia",
    en: "Error running the consistency check",
  },
  "coherence.total": { es: "Total Hallazgos", en: "Total Findings" },
  "coherence.errors": { es: "Errores Críticos", en: "Critical Errors" },
  "coherence.warnings": { es: "Advertencias Biológicas", en: "Biological Warnings" },
  "coherence.infos": { es: "Avisos Informativos", en: "Informational Notes" },
  "coherence.all": { es: "Todos ({count})", en: "All ({count})" },
  "coherence.errorsTab": { es: "Errores ({count})", en: "Errors ({count})" },
  "coherence.warningsTab": { es: "Advertencias ({count})", en: "Warnings ({count})" },
  "coherence.analyzing": {
    es: "Analizando base de datos genealógica...",
    en: "Analyzing the genealogical database...",
  },
  "coherence.cleanTitle": { es: "Árbol 100% Coherente", en: "Tree 100% Coherent" },
  "coherence.cleanNote": {
    es: "No se detectaron discrepancias cronológicas ni anomalías biológicas para el filtro seleccionado.",
    en: "No chronological discrepancies or biological anomalies were found for the selected filter.",
  },
  "coherence.relative": { es: "Pariente: {name}", en: "Relative: {name}" },
  "coherence.inspect": { es: "🔍 Ver Persona en Árbol", en: "🔍 Show Person in Tree" },
  "coherence.inspectRelative": {
    es: "Ver Pariente Relacionado",
    en: "Show Related Relative",
  },

  // The person page (Ficha).
  "personPage.pageError": {
    es: "no se pudo leer la ficha",
    en: "the page could not be read",
  },
  "personPage.sweepError": {
    es: "no se pudo ejecutar el barrido",
    en: "the sweep could not be run",
  },
  "personPage.chainError": {
    es: "no se pudo leer la cadena",
    en: "the chain could not be read",
  },
  "personPage.personId": { es: "Id de la persona", en: "Person id" },
  "personPage.generations": { es: "Generaciones", en: "Generations" },
  "personPage.showGaps": {
    es: "dibujar los huecos como líneas punteadas",
    en: "draw the gaps as dashed lines",
  },
  "personPage.reading": { es: "leyendo…", en: "reading…" },
  "personPage.read": { es: "Leer el árbol", en: "Read the tree" },
  "personPage.printReport": {
    es: "Imprimir el informe de esta persona",
    en: "Print this person's report",
  },
  "personPage.reportNote": {
    es: "la misma página que escribe `gpro report person {id}`",
    en: "the same page `gpro report person {id}` writes",
  },

  // Research (Investigación).
  "research.title": { es: "Pregunta de investigación", en: "Research question" },
  "research.note": {
    es: "Pregunte en palabras. El archivo responde con la evidencia que puede sostener, lo que costó esa respuesta y, cuando no responde, por qué.",
    en: "Ask in words. The archive answers with the evidence it can stand behind, what that answer cost, and, when it will not answer, why.",
  },
  "research.question": { es: "Pregunta", en: "Question" },
  "research.questionPlaceholder": {
    es: "¿Quién fue testigo del bautismo de Xoan en 1884?",
    en: "Who witnessed the baptism of Xoan in 1884?",
  },
  "research.tokenBudget": { es: "Presupuesto de tokens", en: "Token budget" },
  "research.useEmbeddings": {
    es: "Buscar también por significado",
    en: "Also search by meaning",
  },
  "research.working": { es: "Trabajando…", en: "Working…" },
  "research.search": { es: "Buscar en el archivo", en: "Search the archive" },
  "research.plan": { es: "Planificar esta pregunta", en: "Plan this question" },
  "research.refusal": {
    es: "No responderá esta pregunta con este corpus: {reason}",
    en: "It will not answer this question from this corpus: {reason}",
  },
  "research.tokens": {
    es: "{count} elemento(s) de evidencia; {used} de {budget} tokens usados.",
    en: "{count} evidence item(s); {used} of {budget} tokens used.",
  },
  "research.omitted": {
    es: "Dejado fuera por el presupuesto: {count}{reason}. Esta lista no es todo el archivo.",
    en: "Left out by the budget: {count}{reason}. This list is not the whole archive.",
  },
  "research.kind.source": { es: "registro de fuente", en: "source record" },
  "research.kind.evidence": { es: "extracto de evidencia", en: "evidence extract" },
  "research.kind.claim": {
    es: "una afirmación (su hipótesis, por escrito)",
    en: "a claim (your hypothesis, written down)",
  },
  "research.kind.proof": {
    es: "un argumento de prueba (su razonamiento, por escrito)",
    en: "a proof argument (your reasoning, written down)",
  },
  "research.score": { es: "puntaje", en: "score" },
  "research.planTitle": { es: "Plan para “{question}”", en: "Plan for “{question}”" },
  "research.planNote": {
    es: "{count} tarea(s), en el orden que las reglas les dan. La misma pregunta sobre la misma base da el mismo plan, que es lo que lo hace reanudable.",
    en: "{count} task(s), in the order the rules put them. The same question over the same database gives the same plan, which is what makes it resumable.",
  },
  "research.taskMeta": {
    es: "· necesita {type} · prioridad {priority} · {status}",
    en: "· needs {type} · priority {priority} · {status}",
  },
  "research.found": { es: "Encontrado en el corpus", en: "Found in the corpus" },
  "research.missing": { es: "Todavía falta", en: "Still missing" },
  "research.nothingYet": { es: "nada todavía", en: "nothing yet" },
  "research.nothingMissing": {
    es: "no falta nada de lo que el plan pidió",
    en: "nothing the plan asked for is missing",
  },
  "research.missingNote": {
    es: "“Todavía falta” se mide contra lo que devolvió una búsqueda para esta pregunta, no contra la lista de tareas del plan; y una afirmación o un argumento de prueba sigue faltando hasta que usted lo escriba.",
    en: "“Still missing” is measured against what a search for this question returned, not against the plan’s own task list; and a claim or a proof argument stays missing until you write it down.",
  },

  // Custom web sources (Investigación).
  "sources.aria": { es: "fuentes web personalizadas", en: "custom web sources" },
  "sources.title": {
    es: "🌐 Fuentes Web de Investigación Adicionales",
    en: "🌐 Additional Web Sources for Research",
  },
  "sources.subtitle": {
    es: "Agregue repositorios, archivos parroquiales o registros gubernamentales abiertos fuera de los packs por país.",
    en: "Add repositories, parish archives or open government records outside the country packs.",
  },
  "sources.loadError": { es: "Error cargando fuentes web", en: "Error loading web sources" },
  "sources.required": {
    es: "Nombre, URL base y plantilla de búsqueda son obligatorios.",
    en: "Name, base URL and search template are required.",
  },
  "sources.added": {
    es: "Fuente \"{name}\" agregada exitosamente.",
    en: "Source \"{name}\" added.",
  },
  "sources.saveError": { es: "Error guardando fuente", en: "Error saving the source" },
  "sources.deleteError": {
    es: "Error eliminando fuente \"{name}\"",
    en: "Error deleting the source \"{name}\"",
  },
  "sources.configured": { es: "Fuentes Configuradas ({count})", en: "Configured Sources ({count})" },
  "sources.loading": { es: "Cargando fuentes...", en: "Loading sources..." },
  "sources.empty": {
    es: "No hay fuentes manuales agregadas aún. Complete el formulario para incorporar archivos estatales, portales parroquiales o índices de inmigración.",
    en: "No manual sources yet. Fill in the form to add state archives, parish portals or migration indexes.",
  },
  "sources.noDescription": { es: "Sin descripción", en: "No description" },
  "sources.tier": { es: "Tier {tier}", en: "Tier {tier}" },
  "sources.delete": { es: "Eliminar", en: "Delete" },
  "sources.addTitle": { es: "+ Agregar Nueva Fuente Web", en: "+ Add a New Web Source" },
  "sources.name": { es: "Nombre del Portal o Archivo:", en: "Portal or archive name:" },
  "sources.namePlaceholder": {
    es: "ej. PARES Portal de Archivos Españoles",
    en: "e.g. PARES Spanish Archives Portal",
  },
  "sources.baseUrl": { es: "URL Base:", en: "Base URL:" },
  "sources.urlTemplate": {
    es: "Plantilla de Búsqueda (use {surname} y {given_name}):",
    en: "Search template (use {surname} and {given_name}):",
  },
  "sources.country": { es: "País (ISO 2):", en: "Country (ISO 2):" },
  "sources.tierLabel": { es: "Nivel de Evidencia (Tier):", en: "Evidence level (Tier):" },
  "sources.tier1": { es: "Tier 1 - Primario / Oficial", en: "Tier 1 - Primary / Official" },
  "sources.tier2": { es: "Tier 2 - Índice / Registro Civil", en: "Tier 2 - Index / Civil registry" },
  "sources.tier3": { es: "Tier 3 - Transcripción", en: "Tier 3 - Transcription" },
  "sources.tier4": { es: "Tier 4 - Portal Colaborativo", en: "Tier 4 - Collaborative portal" },
  "sources.recordTypes": {
    es: "Tipos de Registro (separados por coma):",
    en: "Record types (comma-separated):",
  },
  "sources.description": { es: "Notas o Descripción:", en: "Notes or description:" },
  "sources.descriptionPlaceholder": {
    es: "Instrucciones sobre qué expedientes contiene este portal...",
    en: "Instructions about which records this portal holds...",
  },
  "sources.previewTitle": { es: "🧪 Vista Previa de Búsqueda", en: "🧪 Search Preview" },
  "sources.surname": { es: "Apellido", en: "Surname" },
  "sources.givenName": { es: "Nombre", en: "Given name" },
  "sources.generatedLink": { es: "Enlace generado:", en: "Generated link:" },
  "sources.save": { es: "Guardar Fuente", en: "Save Source" },
  "sources.deleteTitle": { es: "Eliminar fuente", en: "Delete source" },
  "sources.deleteMessage": {
    es: "¿Eliminar fuente \"{name}\"?",
    en: "Delete the source \"{name}\"?",
  },
  "sources.confirmDelete": { es: "Sí, eliminar", en: "Yes, delete" },

  // Life-story timeline (Árbol).
  "life.aria": { es: "cronología biográfica", en: "biographical timeline" },
  "life.title": {
    es: "📅 Línea de Tiempo Biográfica (MyHeritage Style)",
    en: "📅 Biographical Timeline (MyHeritage Style)",
  },
  "life.subtitle": {
    es: "Cronología de vida continua con cálculo de edades, hitos vitales, y verificación GPS en cada evento.",
    en: "A continuous life chronology with age calculation, vital milestones and GPS verification on every event.",
  },
  "life.ancestor": { es: "Ancestro: {name}", en: "Ancestor: {name}" },
  "life.noneSelected": { es: "ninguno seleccionado", en: "none selected" },
  "life.addMilestone": { es: "+ Agregar Hito Vital", en: "+ Add a Life Milestone" },
  "life.loadError": {
    es: "Error cargando cronología del ancestro",
    en: "Error loading the ancestor's chronology",
  },
  "life.loading": { es: "Cargando cronología de vida...", en: "Loading the life chronology..." },
  "life.chainError": {
    es: "Error cargando cadena de evidencia GPS",
    en: "Error loading the GPS evidence chain",
  },
  "life.milestoneError": { es: "Error guardando hito", en: "Error saving the milestone" },
  "life.event.birth": { es: "Nacimiento", en: "Birth" },
  "life.event.baptism": { es: "Bautismo", en: "Baptism" },
  "life.event.death": { es: "Defunción", en: "Death" },
  "life.event.burial": { es: "Sepultura", en: "Burial" },
  "life.event.marriage": { es: "Matrimonio", en: "Marriage" },
  "life.event.residence": { es: "Residencia / Censo", en: "Residence / Census" },
  "life.event.occupation": { es: "Ocupación / Oficio", en: "Occupation / Trade" },
  "life.event.migration": { es: "Emigración / Llegada", en: "Emigration / Arrival" },
  "life.event.parent": { es: "Vínculo Familiar", en: "Family Link" },
  "life.event.name": { es: "Variante de Nombre", en: "Name Variant" },
  "life.ageBirth": { es: "Nacimiento (Edad 0)", en: "Birth (Age 0)" },
  "life.ageDeathAt": { es: "Defunción (a los {age} años)", en: "Death (at age {age})" },
  "life.ageAt": { es: "A los {age} años", en: "At age {age}" },
  "life.deathWord": { es: "Defunción", en: "Death" },
  "life.year": { es: "Año {year}", en: "Year {year}" },
  "life.estimatedDate": { es: "Fecha estimada", en: "Estimated date" },
  "life.noDate": { es: "Fecha no indicada", en: "Date not given" },
  "life.years": { es: "{count} años", en: "{count} years" },
  "life.living": { es: "🟢 Persona Viva", en: "🟢 Living Person" },
  "life.deceased": { es: "🕊️ Fallecido", en: "🕊️ Deceased" },
  "life.unknownLiving": { es: "⚪ Estado Desconocido", en: "⚪ Unknown Status" },
  "life.extracts": {
    es: "{count} extracto(s) documental(es)",
    en: "{count} documentary extract(s)",
  },
  "life.milestones": { es: "{count} hitos cronológicos", en: "{count} chronological milestones" },
  "life.openTree": { es: "🌳 Ver en Árbol", en: "🌳 Show in Tree" },
  "life.all": { es: "🌟 Todos los Hitos ({count})", en: "🌟 All Milestones ({count})" },
  "life.vitals": { es: "👶 Hitos Vitales ({count})", en: "👶 Vital Milestones ({count})" },
  "life.undated": { es: "❓ Hechos Sin Fecha ({count})", en: "❓ Undated Facts ({count})" },
  "life.rejected": { es: "🚫 Descartados ({count})", en: "🚫 Discarded ({count})" },
  "life.empty": {
    es: "No se encontraron eventos para esta categoría de filtro.",
    en: "No events were found for this filter.",
  },
  "life.openChain": { es: "Ver Cadena GPS ↗", en: "Show GPS Chain ↗" },
  "life.addTitle": {
    es: "➕ Agregar Hito Vital a la Cronología",
    en: "➕ Add a Life Milestone to the Chronology",
  },
  "life.eventType": { es: "Tipo de Hito / Evento:", en: "Milestone / event type:" },
  "life.option.birth": { es: "👶 Nacimiento", en: "👶 Birth" },
  "life.option.baptism": { es: "⛪ Bautismo", en: "⛪ Baptism" },
  "life.option.marriage": { es: "💍 Matrimonio", en: "💍 Marriage" },
  "life.option.residence": { es: "🏡 Residencia / Domicilio", en: "🏡 Residence / Address" },
  "life.option.occupation": { es: "💼 Profesión / Oficio", en: "💼 Profession / Trade" },
  "life.option.migration": { es: "🚢 Emigración / Barco", en: "🚢 Emigration / Ship" },
  "life.option.death": { es: "🕊️ Defunción / Fallecimiento", en: "🕊️ Death / Passing" },
  "life.option.burial": { es: "🪦 Sepultura", en: "🪦 Burial" },
  "life.option.name": { es: "🔤 Variante de Nombre", en: "🔤 Name Variant" },
  "life.dateLabel": { es: "Fecha (según documento o aprox.):", en: "Date (from the record or approximate):" },
  "life.datePlaceholder": {
    es: "ej. 14 de Mayo de 1884, hacia 1910, ABT 1925",
    en: "e.g. 14 May 1884, around 1910, ABT 1925",
  },
  "life.valueLabel": { es: "Lugar o Detalle Documental:", en: "Place or documentary detail:" },
  "life.valuePlaceholder": {
    es: "ej. Génova, Liguria, Italia / Barco Tomaso di Savoia / Sastre",
    en: "e.g. Genoa, Liguria, Italy / Ship Tomaso di Savoia / Tailor",
  },
  "life.saving": { es: "Guardando hito...", en: "Saving milestone..." },
  "life.save": { es: "Guardar en Cronología", en: "Save to Chronology" },
  "life.chainTitle": {
    es: "🛡️ Cadena de Evidencia GPS (Genealogical Proof Standard)",
    en: "🛡️ GPS Evidence Chain (Genealogical Proof Standard)",
  },
  "life.chainLoading": { es: "Cargando trazabilidad GPS...", en: "Loading GPS traceability..." },

  // World migration map (Árbol).
  "map.aria": { es: "mapa mundial de migraciones", en: "world migration map" },
  "map.title": {
    es: "🗺️ Mapa Mundial de Migraciones y Linajes",
    en: "🗺️ World Map of Migrations and Lineages",
  },
  "map.subtitle": {
    es: "Cartografía histórica interactiva: rutas transatlánticas, asentamientos de familias y dispersión geográfica.",
    en: "Interactive historical cartography: transatlantic routes, family settlements and geographic dispersion.",
  },
  "map.lineage": { es: "Linaje: {name}", en: "Lineage: {name}" },
  "map.allAncestors": { es: "🌍 Todos los Ancestros y Rutas", en: "🌍 All Ancestors and Routes" },
  "map.loadError": { es: "Error cargando datos geográficos", en: "Error loading geographic data" },
  "map.loading": {
    es: "Cargando cartografía histórica y migraciones...",
    en: "Loading historical cartography and migrations...",
  },
  "map.places": { es: "lugares con presencia familiar", en: "places with family presence" },
  "map.corridors": { es: "corredores migratorios", en: "migration corridors" },
  "map.trajectory": {
    es: "🧭 Trayectoria de {name}: {count} etapas",
    en: "🧭 {name}'s trajectory: {count} stages",
  },
  "map.filter.all": { es: "🌟 Todos", en: "🌟 All" },
  "map.filter.birth": { es: "👶 Nacimientos", en: "👶 Births" },
  "map.filter.marriage": { es: "💍 Matrimonios", en: "💍 Marriages" },
  "map.filter.residence": { es: "🏡 Residencias", en: "🏡 Residences" },
  "map.filter.migration": { es: "🚢 Migraciones", en: "🚢 Migrations" },
  "map.filter.death": { es: "🕊️ Defunciones", en: "🕊️ Deaths" },
  "map.era": { es: "Época histórica:", en: "Historical era:" },
  "map.upTo": { es: "Hasta {year}", en: "Up to {year}" },
  "map.showAll": { es: "Ver Todo", en: "Show All" },
  "map.zoomIn": { es: "Acercar", en: "Zoom in" },
  "map.zoomOut": { es: "Alejar", en: "Zoom out" },
  "map.resetView": { es: "Restablecer vista", en: "Reset view" },
  "map.mainCorridors": { es: "Corredores Principales:", en: "Main Corridors:" },
  "map.events": { es: "{count} eventos históricos", en: "{count} historical events" },
  "map.placeEvents": {
    es: "Acontecimientos Registrados en este Lugar:",
    en: "Events Recorded at This Place:",
  },
  "map.year": { es: "Año {year}", en: "Year {year}" },
  "map.unknownDate": { es: "Fecha desconocida", en: "Unknown date" },
  "map.chronology": { es: "📅 Cronología", en: "📅 Chronology" },

  // Document ingest (Documentos).
  "ingest.aria": { es: "ingesta de documentos locales", en: "local document intake" },
  "ingest.title": {
    es: "📥 Ingesta de Archivos Locales & Transcripción VLM",
    en: "📥 Local File Ingest & VLM Transcription",
  },
  "ingest.subtitle": {
    es: "Incorpore partidas de nacimiento, defunción, cartas manuscritas, notas y fotografías. El modelo de visión local (VLM) de LM Studio o Strata transcribe el documento y propone automáticamente hechos para el árbol.",
    en: "Add birth and death records, handwritten letters, notes and photographs. The local vision model (VLM) in LM Studio or Strata transcribes the document and proposes facts for the tree.",
  },
  "ingest.arrivalRows": { es: "Filas leídas ({count}):", en: "Rows read ({count}):" },
  "ingest.arrivalNotProposed": { es: "No propuesto:", en: "Not proposed:" },
  "ingest.arrivalAllProposed": {
    es: "todas las filas se propusieron",
    en: "every row was proposed",
  },
  "ingest.readFileError": {
    es: "No se pudo leer el archivo seleccionado.",
    en: "The selected file could not be read.",
  },
  "ingest.pickFile": {
    es: "Por favor seleccione un archivo usando el explorador de archivos.",
    en: "Please select a file with the file explorer.",
  },
  "ingest.pickPath": {
    es: "Por favor indique la ruta del archivo local o use el explorador de archivos.",
    en: "Please give the local file path or use the file explorer.",
  },
  "ingest.ingestError": {
    es: "Error procesando archivo local con IA",
    en: "Error processing the local file with the model",
  },
  "ingest.modeAria": {
    es: "Modo de selección de archivo",
    en: "File selection mode",
  },
  "ingest.modeExplorer": {
    es: "📂 Explorador de Archivos (Recomendado)",
    en: "📂 File Explorer (Recommended)",
  },
  "ingest.modePath": { es: "💻 Ruta Local en Disco", en: "💻 Local Path on Disk" },
  "ingest.dropMain": {
    es: "Arrastre su documento aquí o pulse para abrir el explorador",
    en: "Drop your document here or click to open the explorer",
  },
  "ingest.dropSub": {
    es: "Soporta imágenes (JPG, PNG, WebP), PDFs, actas escaneadas o notas de texto",
    en: "Supports images (JPG, PNG, WebP), PDFs, scanned records or text notes",
  },
  "ingest.browse": {
    es: "Examinar archivos en tu equipo...",
    en: "Browse files on your computer...",
  },
  "ingest.previewAlt": { es: "Vista previa del documento", en: "Document preview" },
  "ingest.removeTitle": { es: "Quitar archivo seleccionado", en: "Remove the selected file" },
  "ingest.remove": { es: "✕ Quitar", en: "✕ Remove" },
  "ingest.pathLabel": {
    es: "Ruta del Archivo Local (Imagen, PDF o Texto):",
    en: "Local file path (image, PDF or text):",
  },
  "ingest.pathPlaceholder": {
    es: "ej. C:\\Users\\Nombre\\Documentos\\partida.jpg",
    en: "e.g. C:\\Users\\Name\\Documents\\record.jpg",
  },
  "ingest.pathTip": {
    es: "Tip: Puede pegar la ruta copiada desde el Explorador de Windows; las comillas se limpiarán automáticamente.",
    en: "Tip: paste the path copied from your file explorer; quotes are stripped automatically.",
  },
  "ingest.docType": { es: "Tipo de Documento:", en: "Document type:" },
  "ingest.docType.birth": {
    es: "Partida de Nacimiento / Bautismo",
    en: "Birth / Baptism record",
  },
  "ingest.docType.marriage": { es: "Acta de Matrimonio", en: "Marriage record" },
  "ingest.docType.death": {
    es: "Partida de Defunción / Entierro",
    en: "Death / Burial record",
  },
  "ingest.docType.manifest": {
    es: "Manifiesto de Inmigración / Pasaporte",
    en: "Immigration manifest / Passport",
  },
  "ingest.docType.immigration": {
    es: "Registro de Arribo / Inmigración (CEMLA)",
    en: "Arrival / Immigration record (CEMLA)",
  },
  "ingest.docType.letter": { es: "Carta Familiar Manuscrita", en: "Handwritten family letter" },
  "ingest.docType.note": {
    es: "Nota de Investigación / Testamento",
    en: "Research note / Will",
  },
  "ingest.docType.photo": { es: "Fotografía de Retrato", en: "Portrait photograph" },
  "ingest.linkPerson": { es: "Vincular a Persona del Árbol:", en: "Link to a person in the tree:" },
  "ingest.unlinked": { es: "-- Sin vincular a priori --", en: "-- Not linked beforehand --" },
  "ingest.backend": { es: "Motor VLM / IA Local:", en: "VLM / local model engine:" },
  "ingest.backendAria": { es: "motor vlm local", en: "local vlm engine" },
  "ingest.backend.auto": {
    es: "Auto-detectar (Strata / LM Studio)",
    en: "Auto-detect (Strata / LM Studio)",
  },
  "ingest.backend.none": {
    es: "Heurístico / Sin IA (Reglas locales)",
    en: "Heuristic / No model (local rules)",
  },
  "ingest.modelLabel": {
    es: "Modelo de Visión (VLM) / Inferencia:",
    en: "Vision model (VLM) / inference:",
  },
  "ingest.detecting": { es: "(detectando...)", en: "(detecting...)" },
  "ingest.modelAria": { es: "modelo ia seleccionado", en: "selected ai model" },
  "ingest.modelAuto": {
    es: "-- Automático / Primer modelo disponible --",
    en: "-- Automatic / First available model --",
  },
  "ingest.modelCustomOption": {
    es: "✏️ Escribir modelo personalizado...",
    en: "✏️ Type a custom model...",
  },
  "ingest.modelManualAria": { es: "modelo ia manual", en: "manual ai model" },
  "ingest.refreshModelsTitle": {
    es: "Consultar modelos cargados en el servidor local",
    en: "Ask the local server which models are loaded",
  },
  "ingest.refresh": { es: "Actualizar", en: "Refresh" },
  "ingest.modelTip.loaded": {
    es: "Seleccione el modelo cargado en su servidor local para evitar fallos por modelo no encontrado.",
    en: "Select the model loaded in your local server to avoid failures from a missing model.",
  },
  "ingest.modelTip.unreachable": {
    es: "No se pudo conectar al servidor local en su puerto predeterminado. Puede especificar el modelo manualmente.",
    en: "The local server could not be reached on its default port. You can specify the model manually.",
  },
  "ingest.modelTip.none": {
    es: "No se detectaron modelos cargados. Ingrese el ID del modelo manualmente si está activo en el servidor.",
    en: "No loaded models were detected. Enter the model id manually if it is active on the server.",
  },
  "ingest.citationLabel": { es: "Título o Cita Documental:", en: "Title or documentary citation:" },
  "ingest.citationPlaceholder": {
    es: "ej. Acta de Defunción Registro Civil Resistencia Tomo 4 Folio 12",
    en: "e.g. Death record, Resistencia civil registry, vol. 4, folio 12",
  },
  "ingest.manualLabel": {
    es: "Transcripción Manual, Texto Pegado o Pistas Paleográficas (Opcional):",
    en: "Manual transcription, pasted text or palaeographic hints (optional):",
  },
  "ingest.manualPlaceholder": {
    es: "Deje vacío para que el modelo VLM local transcriba la imagen automáticamente...",
    en: "Leave empty so the local VLM transcribes the image automatically...",
  },
  "ingest.arrivalTip": {
    es: "Para tablas de resultados (CEMLA y similares), pegue el texto copiado desde el encabezado de la página hacia abajo -- no suba una captura: la captura puede perder las columnas que quedan a la derecha.",
    en: "For results tables (CEMLA and similar), paste the text copied from the page header down -- do not upload a screenshot: a screenshot can lose the columns on the right.",
  },
  "ingest.submitting": {
    es: "Transcribiendo y Extrayendo con VLM...",
    en: "Transcribing and extracting with the VLM...",
  },
  "ingest.submit": { es: "Procesar Documento con VLM", en: "Process Document with the VLM" },
  "ingest.resultSuccess": { es: "✓ Archivo Ingerido con Éxito", en: "✓ File Ingested" },
  "ingest.mediaLibrary": { es: "Biblioteca de Medios:", en: "Media library:" },
  "ingest.processedBy": { es: "Procesado por:", en: "Processed by:" },
  "ingest.segments": { es: "Segmentos Transcritos:", en: "Transcribed segments:" },
  "ingest.lines": { es: "{count} líneas", en: "{count} lines" },
  "ingest.proposals": {
    es: "Propuestas de Evidencia Generadas:",
    en: "Evidence proposals generated:",
  },
  "ingest.transcription": { es: "Transcripción Extraída:", en: "Extracted transcription:" },
  "ingest.reviewJump": {
    es: "📋 Ir a la Cola de Revisión para Aprobar Hallazgos ({count})",
    en: "📋 Go to the Review Queue to approve findings ({count})",
  },
  "ingest.bulkTitle": { es: "📁 Importación masiva (JPG/PNG)", en: "📁 Bulk import (JPG/PNG)" },
  "ingest.bulkSubtitle": {
    es: "Importa una carpeta local recursivamente y crea propuestas de revisión (sin cambios directos al árbol).",
    en: "Imports a local folder recursively and creates review proposals (no direct changes to the tree).",
  },
  "ingest.bulkError": { es: "Error en importación masiva", en: "Error in the bulk import" },
  "ingest.bulkFolder": { es: "Carpeta local:", en: "Local folder:" },
  "ingest.bulkMode": { es: "Modo:", en: "Mode:" },
  "ingest.bulkModeA": {
    es: "Persona seleccionada (Modo A)",
    en: "Selected person (Mode A)",
  },
  "ingest.bulkModeB": {
    es: "Coincidir personas existentes (Modo B)",
    en: "Match existing people (Mode B)",
  },
  "ingest.bulkImporting": { es: "Importando carpeta...", en: "Importing folder..." },
  "ingest.bulkImport": { es: "Importar carpeta JPG/PNG", en: "Import JPG/PNG folder" },
  "ingest.bulkDone": {
    es: "✓ Importación masiva completada",
    en: "✓ Bulk import completed",
  },
  "ingest.bulkDiscovered": { es: "Descubiertos:", en: "Discovered:" },
  "ingest.bulkProcessed": { es: "Procesados:", en: "Processed:" },
  "ingest.bulkProposals": { es: "Propuestas:", en: "Proposals:" },
  "ingest.bulkUnmatched": { es: "No coincididos:", en: "Unmatched:" },
  "ingest.bulkDuplicates": { es: "Duplicados omitidos:", en: "Duplicates skipped:" },
  "ingest.bulkFailed": { es: "Fallidos:", en: "Failed:" },
  "ingest.bulkDetail": { es: "Detalle (ver detalles):", en: "Detail (see details):" },

  // Tree studio (Árbol).
  "treeStudio.aria": { es: "estudio del árbol", en: "tree studio" },
  "treeStudio.peopleError": {
    es: "No se pudieron cargar las personas.",
    en: "The people could not be loaded.",
  },
  "treeStudio.loadError": {
    es: "Error cargando árbol genealógico",
    en: "Error loading the family tree",
  },
  "treeStudio.createError": { es: "Error creando persona", en: "Error creating the person" },
  "treeStudio.nameRequired": {
    es: "Proporciona al menos un nombre o apellido.",
    en: "Provide at least a given name or a surname.",
  },
  "treeStudio.linkError": {
    es: "Error vinculando parentesco",
    en: "Error linking the relationship",
  },
  "treeStudio.focusOn": { es: "Enfocar en:", en: "Focus on:" },
  "treeStudio.emptyTree": { es: "(Árbol vacío)", en: "(Empty tree)" },
  "treeStudio.generations": { es: "Generaciones:", en: "Generations:" },
  "treeStudio.showGaps": {
    es: "Mostrar lagunas (líneas discontinuas)",
    en: "Show gaps (dashed lines)",
  },
  "treeStudio.importGedcom": { es: "📦 Importar GEDCOM", en: "📦 Import GEDCOM" },
  "treeStudio.importGedcomTitle": {
    es: "Importar un archivo GEDCOM (.ged) exportado de MyHeritage o FamilySearch",
    en: "Import a GEDCOM (.ged) file exported from MyHeritage or FamilySearch",
  },
  "treeStudio.newPerson": { es: "+ Nueva Persona", en: "+ New Person" },
  "treeStudio.newPersonTitle": {
    es: "Crear una nueva persona independiente en este árbol",
    en: "Create a new independent person in this tree",
  },
  "treeStudio.rendering": {
    es: "Renderizando árbol genealógico...",
    en: "Rendering the family tree...",
  },
  "treeStudio.startTitle": {
    es: "Comience su Árbol Genealógico Local-First",
    en: "Start your local-first family tree",
  },
  "treeStudio.startNote": {
    es: "No hay personas registradas aún en este árbol. Puede importar un archivo GEDCOM o crear la primera persona para iniciar el linaje.",
    en: "No people are registered in this tree yet. Import a GEDCOM file or create the first person to begin the lineage.",
  },
  "treeStudio.importGedcomFile": {
    es: "📦 Importar Archivo GEDCOM (.ged)",
    en: "📦 Import GEDCOM File (.ged)",
  },
  "treeStudio.createFirst": { es: "+ Crear Primera Persona", en: "+ Create First Person" },
  "treeStudio.linkFather": { es: "👨 Vincular Padre", en: "👨 Link Father" },
  "treeStudio.linkMother": { es: "👩 Vincular Madre", en: "👩 Link Mother" },
  "treeStudio.linkSpouse": { es: "💍 Vincular Cónyuge", en: "💍 Link Spouse" },
  "treeStudio.linkChild": { es: "👶 Vincular Hijo/a", en: "👶 Link Child" },
  "treeStudio.createNewPerson": { es: "➕ Crear Nueva Persona", en: "➕ Create New Person" },
  "treeStudio.linkExistingPerson": {
    es: "🔗 Vincular Persona Existente",
    en: "🔗 Link an Existing Person",
  },
  "treeStudio.givenNames": { es: "Nombre(s):", en: "Given name(s):" },
  "treeStudio.givenPlaceholder": { es: "ej. Juan", en: "e.g. Juan" },
  "treeStudio.surnames": { es: "Apellidos:", en: "Surname(s):" },
  "treeStudio.surnamePlaceholder": { es: "ej. Mirón", en: "e.g. Mirón" },
  "treeStudio.birthYear": { es: "Año Nacimiento:", en: "Birth year:" },
  "treeStudio.sex": { es: "Sexo:", en: "Sex:" },
  "treeStudio.maleM": { es: "Masculino (M)", en: "Male (M)" },
  "treeStudio.femaleF": { es: "Femenino (F)", en: "Female (F)" },
  "treeStudio.unspecified": { es: "No especificado", en: "Unspecified" },
  "treeStudio.selectPerson": { es: "Seleccionar Persona del Árbol:", en: "Select a person from the tree:" },
  "treeStudio.choosePerson": { es: "-- Elige una persona --", en: "-- Choose a person --" },
  "treeStudio.linking": { es: "Vinculando...", en: "Linking..." },
  "treeStudio.linkRelationship": { es: "Vincular Parentesco", en: "Link Relationship" },
  "treeStudio.createPersonTitle": {
    es: "🌱 Crear Persona en el Árbol",
    en: "🌱 Create a Person in the Tree",
  },
  "treeStudio.givenPlaceholderFirst": { es: "ej. Arnoldo", en: "e.g. Arnoldo" },
  "treeStudio.male": { es: "Masculino", en: "Male" },
  "treeStudio.female": { es: "Femenino", en: "Female" },
  "treeStudio.createPerson": { es: "Crear Persona", en: "Create Person" },

  // Desktop setup wizard and Settings AI section (add-windows-desktop-release D9).
  "setup.title": { es: "Configurar la IA", en: "Set up AI" },
  "setup.settingsTitle": { es: "Ajustes de IA", en: "AI settings" },
  "setup.configure": { es: "Ajustes de IA", en: "AI settings" },
  "setup.loading": { es: "Cargando…", en: "Loading…" },
  "setup.loadError": {
    es: "No se pudo cargar la configuración de IA.",
    en: "The AI setup could not be loaded.",
  },
  "setup.dataNotice": {
    es: "Tus datos genealógicos y documentos se guardan en este equipo, en la biblioteca indicada. Solo salen del equipo si eliges IA en la nube y envías contenido a ese proveedor.",
    en: "Your genealogy data and documents stay on this computer, in the library shown below. They leave the computer only if you choose Cloud AI and send content to that provider.",
  },
  "setup.libraryDir": { es: "Biblioteca: {path}", en: "Library: {path}" },
  "setup.choicePrompt": { es: "¿Cómo quieres usar la IA?", en: "How do you want to use AI?" },
  "setup.choice.local": { es: "IA local", en: "Local AI" },
  "setup.choice.localDesc": {
    es: "Descarga un modelo de código abierto y el motor en este equipo. Tus documentos no salen del equipo.",
    en: "Download an open model and the engine onto this computer. Your documents never leave it.",
  },
  "setup.choice.cloud": { es: "IA en la nube", en: "Cloud AI" },
  "setup.choice.cloudDesc": {
    es: "Usa un proveedor externo compatible con OpenAI. El contenido que envíes para analizar sale del equipo hacia ese proveedor.",
    en: "Use an external OpenAI-compatible provider. Content you send for analysis leaves the computer for that provider.",
  },
  "setup.choice.skip": { es: "Omitir por ahora", en: "Skip for now" },
  "setup.choice.skipDesc": {
    es: "Trabaja sin IA. Puedes configurarla más tarde desde Ajustes de IA.",
    en: "Work without AI. You can configure it later from AI settings.",
  },
  "setup.back": { es: "Atrás", en: "Back" },
  "setup.done": { es: "Listo", en: "Done" },
  "setup.close": { es: "Cerrar", en: "Close" },
  "setup.hardwareTitle": { es: "Hardware detectado", en: "Detected hardware" },
  "setup.hardwareNone": {
    es: "No se detectó una GPU dedicada utilizable; la IA local funcionará en CPU.",
    en: "No usable dedicated GPU was detected; Local AI will run on the CPU.",
  },
  "setup.hardwareVram": { es: "{name} — {vram} de VRAM", en: "{name} — {vram} VRAM" },
  "setup.ram": { es: "Memoria RAM: {ram}", en: "System memory: {ram}" },
  "setup.recommended": { es: "Modelo recomendado: {model}", en: "Recommended model: {model}" },
  "setup.noDefault": {
    es: "Ningún modelo de la lista encaja con esta GPU. Puedes ejecutar Gemma 3 4B en CPU.",
    en: "No catalog model fits this GPU. You can run Gemma 3 4B on the CPU.",
  },
  "setup.localTitle": { es: "IA local", en: "Local AI" },
  "setup.localNotice": {
    es: "El motor y el modelo se descargan en tu carpeta de usuario; el espacio de trabajo y los documentos permanecen en tu biblioteca local.",
    en: "The engine and model download into your user folder; the workspace and documents stay in your local library.",
  },
  "setup.size": { es: "Tamaño de la descarga: {size}", en: "Download size: {size}" },
  "setup.license": { es: "Licencia: {license}", en: "Licence: {license}" },
  "setup.context": { es: "Contexto: {context} tokens", en: "Context: {context} tokens" },
  "setup.consent": {
    es: "He leído la licencia {license} y confirmo la descarga de {model} ({size}).",
    en: "I have read the {license} licence and confirm the download of {model} ({size}).",
  },
  "setup.download": { es: "Descargar y usar", en: "Download and use" },
  "setup.downloading": {
    es: "Descargando {model}: {received} de {total}",
    en: "Downloading {model}: {received} of {total}",
  },
  "setup.cancelDownload": { es: "Cancelar descarga", en: "Cancel download" },
  "setup.starting": { es: "Iniciando el modelo…", en: "Starting the model…" },
  "setup.ready": { es: "Modelo listo: {model}", en: "Model ready: {model}" },
  "setup.stopped": { es: "Descarga cancelada.", en: "Download cancelled." },
  "setup.failedDetail": {
    es: "La IA local no está disponible: {reason}",
    en: "Local AI is not available: {reason}",
  },
  "setup.startFailed": {
    es: "No se pudo iniciar la descarga.",
    en: "The download could not be started.",
  },
  "setup.catalogTitle": { es: "Modelos disponibles", en: "Available models" },
  "setup.chooseModel": { es: "Elegir modelo", en: "Choose model" },
  "setup.selected": { es: "Seleccionado", en: "Selected" },
  "setup.cloudTitle": { es: "Proveedor en la nube", en: "Cloud provider" },
  "setup.cloudNotice": {
    es: "Aviso: el proveedor recibe el contenido que envíes para analizar. La clave se guarda cifrada en este equipo y nunca se vuelve a mostrar.",
    en: "Notice: the provider receives content you send for analysis. The key is stored encrypted on this computer and is never shown again.",
  },
  "setup.baseUrl": { es: "URL base (HTTPS)", en: "Base URL (HTTPS)" },
  "setup.model": { es: "Modelo", en: "Model" },
  "setup.apiKey": { es: "Clave API", en: "API key" },
  "setup.apiKeySaved": {
    es: "Hay una clave guardada en este equipo; no se vuelve a mostrar. Escribe una nueva para reemplazarla.",
    en: "A key is stored on this computer and is never shown again. Enter a new one to replace it.",
  },
  "setup.saveTest": { es: "Guardar y probar", en: "Save and test" },
  "setup.cloudRequired": {
    es: "Completa la URL, el modelo y la clave API.",
    en: "Fill in the base URL, model and API key.",
  },
  "setup.saving": { es: "Guardando…", en: "Saving…" },
  "setup.testOk": {
    es: "Conexión correcta con {base}. Modelos disponibles: {models}",
    en: "Connection succeeded to {base}. Available models: {models}",
  },
  "setup.testFailed": {
    es: "No se pudo conectar con {base}: {reason}",
    en: "Could not connect to {base}: {reason}",
  },
  "setup.cloudReachable": { es: "Proveedor disponible", en: "Provider reachable" },
  "setup.cloudUnreachable": { es: "Proveedor no disponible", en: "Provider unreachable" },
  "setup.guidance": { es: "Qué hacer: {guidance}", en: "What to do: {guidance}" },
  "setup.noModels": { es: "El proveedor no devolvió modelos.", en: "The provider returned no models." },
  "setup.currentChoice": { es: "Modo actual: {choice}", en: "Current mode: {choice}" },
  "setup.refresh": { es: "Actualizar", en: "Refresh" },
} satisfies Record<string, { es: string; en: string }>;

export type MessageKey = keyof typeof catalog;

/** Stored choice first, then the browser language: Spanish unless it says otherwise. */
export function resolveLocale(stored: string | null, browser: string): Locale {
  if (stored === "es" || stored === "en") return stored;
  return browser.toLowerCase().startsWith("es") ? "es" : "en";
}

/** Translate a key, filling `{name}` placeholders from `params`. An unknown key renders as-is. */
export function translate(
  locale: Locale,
  key: MessageKey,
  params?: Record<string, string | number>
): string {
  const entry: { es: string; en: string } | undefined = catalog[key];
  const template = entry ? entry[locale] : key;
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in params ? String(params[name]) : match
  );
}

export interface LocaleContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (key: MessageKey, params?: Record<string, string | number>) => string;
}

const FALLBACK_LOCALE: Locale = "es";

const LocaleContext = createContext<LocaleContextValue>({
  locale: FALLBACK_LOCALE,
  setLocale: () => {},
  t: (key, params) => translate(FALLBACK_LOCALE, key, params),
});

export function LocaleProvider({
  children,
  initialLocale,
}: {
  children: ReactNode;
  initialLocale?: Locale;
}) {
  const [locale, setLocaleState] = useState<Locale>(
    () =>
      initialLocale ??
      resolveLocale(
        typeof localStorage === "undefined" ? null : localStorage.getItem(LOCALE_KEY),
        typeof navigator === "undefined" ? "" : navigator.language
      )
  );

  const value = useMemo<LocaleContextValue>(
    () => ({
      locale,
      setLocale: (next: Locale) => {
        setLocaleState(next);
        if (typeof localStorage !== "undefined") localStorage.setItem(LOCALE_KEY, next);
      },
      t: (key, params) => translate(locale, key, params),
    }),
    [locale]
  );

  return createElement(LocaleContext.Provider, { value }, children);
}

export function useLocale(): LocaleContextValue {
  return useContext(LocaleContext);
}
