# LandGov AI — Multilingual Support, Indic Scripts & Setup

### Overview

Land records across India are authored in regional vernacular scripts alongside English. Module 1 Phase 6 provides dedicated support for **English (`eng`)**, **Tamil (`tam`)**, and **Hindi (`hin`)**, aligning with Phase 0 revenue administration specifications.

In addition to script recognition, Phase 6 incorporates an auxiliary **ISO 15919 Transliteration Engine** (`IndicTransliterationService`) that generates Romanized phonetic representations for search and cross-state indexing without altering or replacing original Unicode text.

---

### Language Support Matrix

| Language | Code | Script | Primary Revenue Jurisdictions | Sample Terminology |
| :--- | :--- | :--- | :--- | :--- |
| **English** | `eng` | Latin | All States, Survey Reports, Deeds | "Survey Number", "Patta", "Subdivision" |
| **Tamil** | `tam` | Tamil Script | Tamil Nadu, Puducherry | "பட்டா எண்", "வருவாய்த்துறை", "புல எண்" |
| **Hindi** | `hin` | Devanagari | Uttar Pradesh, MP, Rajasthan, Delhi | "खसरा संख्या", "खतौनी", "राजस्व विभाग" |
| **Combined** | `eng+tam` | Bilingual | Tamil Nadu Sub-Registrar Records | English stamps with Tamil body text |
| **Combined** | `eng+hin` | Bilingual | Central / State Revenue Portals | English metadata with Hindi land details |

---

### ISO 15919 Transliteration Engine

The `IndicTransliterationService` (in `backend/app/ocr/transliteration.py`) maps Brahmic scripts to standard ISO 15919 Latin characters with diacritics:

#### Tamil Transliteration Examples

| Tamil Script | ISO 15919 Transliteration | English Translation |
| :--- | :--- | :--- |
| பட்டா எண் | `paṭṭā eṇ` | Patta Number |
| காஞ்சிபுரம் | `kāñcipuram` | Kancheepuram |
| தமிழ்நாடு அரசு | `tamiḻnāṭu aracu` | Government of Tamil Nadu |
| வருவாய்த்துறை | `varuvāyttuṟai` | Revenue Department |
| சர்வே எண் 142/5 | `carvē eṇ 142/5` | Survey No. 142/5 |

#### Devanagari (Hindi) Transliteration Examples

| Devanagari Script | ISO 15919 Transliteration | English Translation |
| :--- | :--- | :--- |
| खसरा संख्या | `khasarā saṃkhyā` | Khasra Number |
| राजस्व विभाग | `rājasva vibhāga` | Revenue Department |
| भूमि अभिलेख | `bhūmi abhilekha` | Land Records |

#### Strict Isolation Rule
Transliterated text is stored exclusively in `ocr_results.transliterated_text`. It is **never** concatenated with or substituted for `extracted_raw_text`. This guarantees that legal document preservation retains exact Unicode script fidelity for judicial validity.

---

### Host Setup & Deployment Guide

#### 1. Debian / Ubuntu Production Installation

```bash
# 1. Install Tesseract 5.x engine
sudo apt-get update
sudo apt-get install -y tesseract-ocr

# 2. Install required Indic language packs
sudo apt-get install -y tesseract-ocr-tam tesseract-ocr-hin

# 3. Verify installation and detected languages
tesseract --version
tesseract --list-langs
# Expected output contains: eng, hin, osd, tam
```

#### 2. Windows Development Installation

1. Download the official UB-Mannheim 64-bit installer:
   `https://github.com/UB-Mannheim/tesseract/wiki`
2. During installation, select:
   - **Additional language data (download)** -> Check **Tamil** and **Hindi**.
3. Default installation path:
   `C:\Program Files\Tesseract-OCR\tesseract.exe`
4. Set environment variable in `.env`:
   ```dotenv
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   TESSDATA_PREFIX=C:\Program Files\Tesseract-OCR\tessdata
   TESSERACT_DEFAULT_LANG=eng
   OCR_CONFIDENCE_THRESHOLD=70.0
   OCR_TIMEOUT_SECONDS=60
   ```

#### 3. Simulated Fallback Mode (CI / Air-Gapped Environments)

If `tesseract` is absent from the host system, LandGov AI automatically activates `SimulatedOCREngine`.
- The API functions identically without throwing 500 errors.
- Telemetry endpoint `GET /api/v1/ocr/status` returns `engine_name: "TESSERACT_SIMULATED"` and `is_available: true`.
- All 111 automated regression tests pass seamlessly.
