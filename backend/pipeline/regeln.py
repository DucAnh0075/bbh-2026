"""Feste Regeln und Standards, je mit Quelle (Spec §16, §17.10, §17.12, V9).

Task 1 hat die Tabellen leer angelegt, Task 2 und Task 9 haben erste Einträge ergänzt,
Task 24 füllt sie (ein Block je Tabelle).
"""

# Symptom → Gewerk (heizung sanitaer elektro geraete schaedlinge schloss reinigung objektbetreuung).
# Quelle: Spec §17.12, R42; Einträge aus Task 9, ergänzt durch Brief Task 24.
# R52: `kein_internet` → objektbetreuung (Router, sonst externer Anbieter). Jedes Symptom aus `modell.SYMPTOME` hat einen Eintrag.
GEWERK: dict[str, str] = {
    # sanitaer
    "dusche_defekt": "sanitaer",
    "kein_wc": "sanitaer",
    "abfluss": "sanitaer",
    "wasserschaden": "sanitaer",
    # heizung
    "therme_stoerung": "heizung",
    "keine_heizung": "heizung",
    "kein_warmwasser": "heizung",
    "gasgeruch": "heizung",
    # elektro
    "kein_strom": "elektro",
    # geraete
    "geraet_defekt": "geraete",
    # schaedlinge (Familie `schaedlinge`, V9)
    "schaedlinge": "schaedlinge",
    "hautreizung": "schaedlinge",
    # schloss
    "kein_zugang": "schloss",
    # objektbetreuung
    "zugang_fehlgeschlagen": "objektbetreuung",
    "schloss_akku": "objektbetreuung",
    "rauchmelder": "objektbetreuung",
    "kein_internet": "objektbetreuung",  # R52
    "schaden": "objektbetreuung",
    "schimmel": "objektbetreuung",
    "fehlt": "objektbetreuung",
    "laerm": "objektbetreuung",
    "haustier_verstoss": "objektbetreuung",
    "schaden_gast": "objektbetreuung",
    "sonstiges": "objektbetreuung",
    # reinigung
    "abfluss_verstopft": "reinigung",
    "unsauber": "reinigung",
    "unsauber_verdacht": "reinigung",
}

# Stichwort (klein) in der Beschreibung eines Verzeichniseintrags → Gewerke.
# Quelle: Spec §17.12, R42 (Einträge aus Task 2).
VERZEICHNIS_GEWERK: dict[str, tuple[str, ...]] = {
    "plumb": ("sanitaer", "geraete"),
    "appliance": ("geraete",),
    "heating": ("heizung",),
    "boiler": ("heizung",),
    "electric": ("elektro",),
    "pest": ("schaedlinge",),
    "lock": ("schloss",),
}

# Symptomfamilie → Symptome (für Serien und frühere Meldungen). Quelle: V9.
FAMILIE: dict[str, frozenset[str]] = {
    "heizung": frozenset({"therme_stoerung", "keine_heizung", "kein_warmwasser"}),
    "schaedlinge": frozenset({"schaedlinge", "hautreizung"}),
    "schimmel": frozenset({"schimmel"}),
    "internet": frozenset({"kein_internet"}),
}

# Problemart → Nachweis für Stufe 3 der gestuften Lösung. Quelle: Spec §17.10.
NACHWEIS: dict[str, str] = {
    "rauchmelder": "foto",                       # Rauchmelder getauscht (Foto)
    "schimmel": "ursache_geklaert",              # Ursache geklärt, nicht nur überstrichen
    "schaedlinge": "befall_frei",                # Freigabe der Firma
    "reinigung": "scan_bereit",                  # Scan „bereit“
    "zugang": "gast_drin_und_schloss_geprueft",  # Gast drin + Schloss geprüft
    "heizung": "temperatur_gemeldet",            # Temperatur gemeldet
}

# Thema eines Wissenseintrags → Gerät der Ausstattung (Wächter W10). Quelle: Spec §18 W10, §22.
THEMA_GERAET: dict[str, str] = {"wifi": "Router"}

# Land → Nächte, ab deren Überschreitung eine Verlängerung einen Zusatzvertrag braucht. Quelle: Spec §25 Punkt 6.
LANGZEIT: dict[str, int] = {"AT": 30}

# Land → Wochentage (0 = Montag), an denen Läden zu haben (Sonntag); Kauf-Zeitfenster. Quelle: Spec §31.
LADENSCHLUSS: dict[str, set[int]] = {"DE": {6}, "AT": {6}}

# Akku eines Smart Locks in Prozent; bei Akku ≤ Schwelle meldet Wächter W2. Quelle: Spec §18 W2, §23.
AKKU_SCHWELLE = 20

# Bewertungsfenster: Tage nach Abreise, Ende 23:59 des letzten Tages, alle Kanäle (Fakt `bewertung_bis`). Quelle: Spec A10.
BEWERTUNGSFRIST_TAGE = 14

# Reinigung plausibel: „fertig“ in weniger als diesem Anteil des Medians der Wohnung ist verdächtig. Quelle: Spec §18 W8.
PLAUSIBEL_ANTEIL = 0.4
