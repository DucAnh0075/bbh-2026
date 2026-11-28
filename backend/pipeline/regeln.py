"""Feste Regeln und Standards, je mit Quelle (Spec §16, §17.12).

Task 1 legt die Tabellen leer an; Task 24 füllt sie.
"""

# Symptom → Gewerk (heizung sanitaer elektro geraete schaedlinge schloss reinigung objektbetreuung)
GEWERK: dict[str, str] = {}
# Stichwort in der Verzeichnisbeschreibung → Gewerke
VERZEICHNIS_GEWERK: dict[str, tuple[str, ...]] = {}
# Symptomfamilie → Symptome
FAMILIE: dict[str, frozenset[str]] = {}
# Problemart → Nachweis
NACHWEIS: dict[str, str] = {}
# Thema eines Wissenseintrags → Gerät
THEMA_GERAET: dict[str, str] = {}
# Land → Langzeit-Regel
LANGZEIT: dict[str, dict] = {}
# Land → Ladenschluss
LADENSCHLUSS: dict[str, dict] = {}
