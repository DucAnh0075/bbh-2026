# Room Scan: Arbeitsauftrag für Claude Code

Ziel: Eine Reinigungskraft filmt eine Ferienwohnung nach der Reinigung, lädt das Video hoch, und das Ergebnis stimmt:
ein sauberer 3D-Scan der Wohnung und eine Prüfung, die echte Probleme findet und keine erfindet. Läuft komplett auf
einem Mac mit Apple-Chip (Ziel: M3 Pro, 36 GB). Aufbau und Bedienung: `README.md`.

## Ablauf der Testrunde

1. Einmal `./setup.sh`, Schlüssel in `.env` (`GEMINI_API_KEY`), dann `./start.command`.
2. Echte Videos aufnehmen: mindestens eine saubere Wohnung und eine mit eingebauten Fehlern (ungemachtes Bett,
   Müllsack, fehlende Handtücher, Fleck, offene Schranktür). Notiere vorher, welche Fehler drin sind: das ist die Wahrheit.
3. Hochladen übers Handy oder direkt: `.venv/bin/python run_mac.py --video X.mov --out data/<name> --check --flat "..." --guests N`
4. Ergebnis ansehen (`http://localhost:8000/scans/<id>` oder `data/<name>/`), gegen die Wahrheit halten, eine Sache
   ändern, wieder laufen lassen. Jede Runde kurz in `TESTLOG.md` festhalten: Video, Änderung, Ergebnis, Zeit, Kosten.

## Woran „optimal“ gemessen wird

**3D-Scan** (`scan.ply`, Ergebnisseite):
- Wände sind gerade und einfach, nicht doppelt oder verschoben. Räume schließen aneinander an.
- Der Kamerapfad (grüne Linie) folgt dem Weg durch die Wohnung ohne Sprünge.
- Ein Tipp auf ein Problem springt dorthin, wo das Bild aufgenommen wurde.
- Laufzeit und Speicher stehen in `recon.json`; ein 2-Minuten-Video sollte in wenigen Minuten fertig sein.

**Prüfung** (`check.json`):
- Jeder eingebaute Fehler wird gefunden (Trefferquote), kein erfundener Fehler in einer sauberen Wohnung.
- Handtücher und Betten richtig gezählt, auch wenn sie in mehreren Bildern vorkommen.
- „nicht_gesehen“ nur, wenn es wirklich nicht im Video war. Die Bildnummer zeigt das Problem tatsächlich.

## Stellschrauben, sortiert nach Wirkung

| Was | Wo | Hinweis |
|---|---|---|
| Bilder je Sekunde, max. Bildzahl | `frames.extract(per_second, max_frames)` | mehr Bilder = besserer Scan, langsamer; Modell ist auf ≤ 320 Ansichten trainiert |
| Bilder an die Prüfung | `check.PICTURES`, `check.SEND_SIDE` | mehr Bilder = mehr gesehen, teurer |
| Prompt, Checkliste | `check.SYSTEM`, `check.CHECKLIST` | Wortlaut zuerst ändern, bevor Modell oder Denktiefe |
| Modell, Denktiefe | `check.GEMINI_MODEL`, `thinking_level` | Neon; Alternativen `gemini-4-hydrogen`, `gemini-4-carbon` |
| Punktwolke | `recon.CONF_PERCENTILE`, `recon.MAX_POINTS` | höher = sauberer, aber lückiger |
| Halbe Genauigkeit | `recon.load_model` (`float16`) | bei Artefakten testweise `bfloat16` oder `float32` |
| Lange Videos | `recon.reconstruct` | ab ~320 Bildern wird `keyframe_interval` automatisch > 1; sonst Modus `windowed` aus `lingbot-map/demo.py` |

## Offene Punkte, zuerst prüfen

- **Noch kein kompletter 3D-Lauf.** Auf dem Entwicklungs-Mac (M5, 16 GB) war ein Lauf mit 96 Bildern nach 10 Minuten
  nicht fertig und wurde abgebrochen. Erster Schritt: mit wenigen Bildern laufen lassen
  (`run_mac.py --images <ordner> --limit 30 --out data/t30`), Zeit und `gpu_memory_gb` notieren, dann hochskalieren.
  Ist es zu langsam: `camera_num_iterations` 4 → 1 (`recon.load_model`), weniger Bilder, `torch.compile` prüfen,
  in Activity Monitor schauen, ob die GPU arbeitet oder Speicher ausgelagert wird.
- **Schon behoben (28.11.):** Hochkant gefilmte iPhone-Videos kamen um 90° gedreht als Bilder heraus, weil OpenCV 4.11
  die Drehung aus den Metadaten zwar liest, aber nicht anwendet. Das Modell bekam seitliche Bilder, der Scan lag schief.
  `frames._upright` schaltet das jetzt ein. Scans von vor dem Fix neu hochladen. Prüfen: `frames/0000.jpg` steht aufrecht.
- **Schon behoben (28.11.):** Gemini „503 high demand“ ließ die Prüfung scheitern. Jetzt 4 Versuche mit Pause, danach
  `check.GEMINI_FALLBACKS`.
- **Schon behoben:** MPS kann kein float64; `lingbot_map/layers/rope.py` wandelt die RoPE-Frequenzen auf MPS in complex64.
  Weitere MPS-Lücken laufen dank `PYTORCH_ENABLE_MPS_FALLBACK=1` auf der CPU weiter (langsam): Warnungen im Log
  „not currently supported on the MPS backend“ zeigen, welche.
- **Kamera-Konvention:** `recon.py` nimmt an, dass die Kopf-Ausgabe von LingBot-Map Kamera-zu-Welt (C2W) ist (so steht
  es in `pose_enc.py` und `demo.py`). `gct_base._unproject_depth_to_world` invertiert sie dagegen. Wenn die Punktwolke
  zerfasert oder jede Ansicht woanders liegt: die Matrix invertieren und vergleichen.
- **Kurze Videos:** Die ersten Tests hatten 24 Bilder, also Videos unter 10 Sekunden, teils nur auf den Boden gerichtet.
  Für einen Raum braucht es 30 bis 60 Sekunden, Kamera auf Augenhöhe, langsam einmal herumdrehen.
- **Hochformat:** Handyvideos im Hochformat werden auf ein 518×518-Quadrat zugeschnitten (oben und unten fehlt etwas).
  Testen, ob Querformat-Filmen bessere Scans gibt, und das Ergebnis in die Filmanleitung (`web/upload.html`) schreiben.
- **Gemini 4 Neon mit AI-Studio-Schlüssel:** laut Google-Doku verfügbar, aber nicht verifiziert. Bei Ablehnung
  `gemini-4-hydrogen` nehmen.

## Regeln

- `.env`, `models/`, `data/` und Videos nie committen (stehen in `.gitignore`). Videos zeigen echte Wohnungen.
- Keine Daten aus Arbios Datenpaket ins Repo.
- Eine Änderung pro Runde, damit klar bleibt, was gewirkt hat.
