# Deep Research Agent & Multi-Country Open Registers (Phase 2)

## Overview

The Deep Research Agent replicates the comprehensive research capabilities of commercial genealogical platforms (such as MyHeritage SuperSearch and FamilySearch Historical Records) in an entirely **local-first, privacy-preserving** architecture.

It combines:
1. **Automated Evidence Gap Identification:** Analyzes ancestor vitals, missing parental links, and missing death records.
2. **Declarative Country Packs:** Open historical archive registers categorized across civil records, parish books, census records, immigration manifests, and historical newspapers.
3. **Custom Source Management:** Allows researchers to add, edit, and search their own archival endpoints and repositories alongside default packs.
4. **Local LLM Synthesis (LM Studio / Strata):** Synthesizes concise, archival investigation plans with graceful offline fallback when model servers are inactive.

---

## Country Packs Architecture

Country packs are organized under `packs/{country_code}/pack.yaml`. Each pack defines:
- Country identifier (`AR`, `ES`, `IT`, `PL`, `US`) and display metadata.
- Archive repositories with direct URL templates accepting `{surname}`, `{given_name}`, and `{year}` parameters.
- Document tiers (T1 civil/parish through T4 newspapers) and categories (`civil_records`, `immigration`, `census`, `newspapers`, `military`).

### Included Country Packs

| Pack | Key Repositories | Categories |
|---|---|---|
| **Argentina (`AR`)** | CEMLA (Centro de Estudios Migratorios Latinoamericanos), Archivo General de la Nación (AGN), FamilySearch Argentina, Censo Nacional 1869 & 1895, Hemeroteca BNA. | Migración, Censos, Estado Civil, Prensa histórica |
| **España (`ES`)** | PARES (Portal de Archivos Españoles), Registros Parroquiales y Civiles de Galicia, Biblioteca Nacional de España (BNE), Archivo General de Indias, Boletines Oficiales Históricos. | Civil, Parroquial, Pasaportes, Hemeroteca |
| **Italia (`IT`)** | Portale Antenati (Stato Civile), CISEI (Emigrazione Italiana), Archivio di Stato di Genova, FamilySearch Italia. | Stato Civile, Emigrazione, Leva Militare |
| **Polonia (`PL`)** | Geneteka (Polskie Towarzystwo Genealogiczne), Szukaj w Archiwach (Archiwa Państwowe), BaSIA (Wielkopolska), Polona (Biblioteka Narodowa). | Akta Stanu Cywilnego, Metryki, Księgi Ludności |
| **United States (`US`)** | Castle Garden & Ellis Island Passenger Manifests, National Archives (NARA), US Federal Census (1790–1950), Chronicling America (Library of Congress). | Immigration, Census, Newspapers, Naturalization |

---

## Custom Web Sources

Users can register custom archives and open registers via:
- UI Panel: `🌐 Fuentes & Archivos Web` (`web/src/components/custom-sources-panel.tsx`)
- REST API: `POST /api/custom-sources/`, `GET /api/custom-sources/`, `DELETE /api/custom-sources/{id}`
- Persistent Database: Stored in table `custom_source` with full search URL parameterization.

---

## Local Document Intake & VLM Transcription

Allows importing historical documents directly from the local file system:
- Supported formats: Images (`.png`, `.jpg`, `.jpeg`, `.webp`, `.tiff`), text (`.txt`, `.md`), structured data (`.json`, `.csv`).
- Stored content-addressed under `data/media/`.
- VLM Engine Integration: Routes images to **LM Studio** (`localhost:1234`) or **Strata** (`127.0.0.1:47831`) using loaded vision models (e.g. Qwen2-VL, Llama-3.2-Vision).
- Extracts entities and generates `HYPOTHESIS` evidence proposals submitted directly to the **Review Queue** (`web/src/views/review-queue.tsx`) for human confirmation before affecting tree calculations.
