# Room Scan

Die Reinigungskraft filmt die Wohnung nach der Reinigung mit dem Handy und lädt das Video hoch. Der Mac baut daraus
einen 3D-Scan und lässt Gemini 4 Neon prüfen, ob die Wohnung bereit für die nächsten Gäste ist: Betten, Handtücher, Müll,
Küche, Bad, Schäden, Schimmel. Jedes Problem kommt mit Foto, und ein Tipp darauf springt im 3D-Scan an die Stelle.

Die 3D-Rekonstruktion läuft komplett auf dem Mac (LingBot-Map, Apache-2.0). Nur für die Prüfung gehen 16 Einzelbilder
an Google (Gemini 4 Neon) oder alternativ an Anthropic (Claude Opus 5.5), Gesichter darin vorher verpixelt.

## Voraussetzungen

- Mac mit Apple-Chip (M1 bis M5), empfohlen ab 32 GB Arbeitsspeicher, macOS 14 oder neuer
- etwa 8 GB freier Speicher (Modell 4,6 GB plus Python-Umgebung)
- ein Gemini-API-Schlüssel aus Google AI Studio für die Prüfung (ohne Schlüssel entsteht nur der 3D-Scan)
- Handy und Mac im gleichen WLAN

## Einrichten (einmalig)

```bash
cd "room scan"
./setup.sh
```

Das installiert die Python-Umgebung und lädt das Modell herunter. Danach den Schlüssel in `.env` eintragen:

```
GEMINI_API_KEY=...
```

Steht dort stattdessen `ANTHROPIC_API_KEY`, prüft Claude Opus 5.5. Sind beide gesetzt, gewinnt Gemini;
`CHECK_PROVIDER=claude` dreht das um.

## Starten

`start.command` im Finder doppelklicken (oder `./start.command` im Terminal). Im Terminal erscheinen die Adresse
fürs Handy und ein QR-Code. Beim ersten Start fragt macOS eventuell, ob eingehende Verbindungen erlaubt sind: erlauben.

Am Handy die Adresse öffnen, Wohnung eintragen, Video aufnehmen, hochladen. Die Ergebnisseite aktualisiert sich selbst.

## Filmen

1 bis 2 Minuten, langsam gehen, Handy ruhig. Jeden Raum einmal ganz zeigen, Betten, Handtücher, Küche, Bad und
Mülleimer kurz direkt filmen. Licht an, keine Personen.

## Ohne Server testen

```bash
.venv/bin/python run_mac.py --video wohnung.mov --out data/test
.venv/bin/python run_mac.py --video wohnung.mov --out data/test --check --flat "Kanalblick Loft" --guests 5
```

`data/test/scan.ply` lässt sich in jedem Punktwolken-Programm öffnen (z. B. MeshLab, CloudCompare).

## Was wo liegt

| Pfad | Inhalt |
|---|---|
| `roomscan/frames.py` | schärfstes Bild je Videoabschnitt, Gesichter verpixeln |
| `roomscan/recon.py` | LingBot-Map auf der Mac-GPU (MPS): Kameraposen, Tiefe, Punktwolke |
| `roomscan/check.py` | Reinigungsprüfung mit Gemini 4 Neon oder Claude Opus 5.5, Checkliste und Probleme als JSON |
| `roomscan/server.py` | Upload, Warteschlange (ein Scan nach dem anderen), Ergebnis |
| `roomscan/web/` | Handy-Upload und Ergebnisseite mit 3D-Ansicht (three.js) |
| `lingbot-map/` | LingBot-Map von Robbyant, eine Zeile angepasst (siehe unten) |
| `data/scans/<id>/` | pro Scan: Bilder, `scan.ply`, `cameras.json`, `check.json`, `status.json` |

## Änderungen an LingBot-Map

Das Modell ist unverändert. Für den Mac angepasst:
- `lingbot_map/models/gct_base.py`: Die Köpfe schalten die Halbpräzision für das Gerät des Tensors ab statt fest für CUDA.
- `lingbot_map/layers/rope.py`: Die RoPE-Frequenzen werden auf MPS als complex64 statt complex128 geführt (MPS kann kein float64).
- Statt FlashInfer (nur Nvidia) läuft die eingebaute PyTorch-Attention (SDPA).
- Die Beispielszenen, das Paper und die Benchmark-Skripte von LingBot-Map sind nicht im Repo (Original: github.com/Robbyant/lingbot-map).

Testen und verbessern: siehe `CLAUDE.md`.

## Grenzen

- Ein Scan nach dem anderen; die GPU ist während eines Scans ausgelastet.
- Der 3D-Scan hat keinen echten Maßstab (keine Meter), er zeigt Lage und Zustand, keine Maße.
- Jeder im gleichen WLAN kann hochladen und Scans ansehen. Für den Einsatz außerhalb einer Demo braucht es eine Anmeldung.
- Das Video wird nach dem Scan gelöscht (`ROOMSCAN_KEEP_VIDEO=1` behält es), die Einzelbilder bleiben.
