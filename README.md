# Guess the Correlation – Streamlit Live Quiz

Eine kleine Live-Quiz-App für Lehrveranstaltungen: Studierende schätzen pro Runde die Pearson-Korrelation eines Scatterplots. Die App berechnet Distanz, Punkte und Leaderboard.

## Funktionen

- Studierendenansicht per Link oder QR-Code
- Adminansicht mit PIN
- 7 Scatterplots / Runden
- Numerischer Guess zwischen -1 und +1
- Punkte nach Distanz zum wahren Pearson-r
- Zwischenstand und finales Leaderboard
- CSV-Export aller Antworten
- SQLite-Speicherung lokal in `guess_corr_live.sqlite`
- In der Auflösung wird zusätzlich zur Lösung eine lineare Regressionslinie angezeigt

## Dateien

```text
app.py
requirements.txt
README.md
.gitignore
.streamlit/config.toml
```

## Installation lokal

```bash
python -m venv .venv
source .venv/bin/activate   # macOS/Linux
# .venv\Scripts\activate    # Windows PowerShell

pip install -r requirements.txt
streamlit run app.py
```

Unter Windows ist oft robuster:

```powershell
python -m streamlit run app.py
```

Dann öffnen:

```text
http://localhost:8501
```

## Adminansicht

```text
http://localhost:8501/?view=admin&session=korrelation
```

Standard-PIN lokal:

```text
admin
```

## Studierendenansicht

```text
http://localhost:8501/?view=play&session=korrelation
```

In der Adminansicht wird ein QR-Code erzeugt.


## Punkteformel

Standardmäßig nutzt die App eine faire Skalierung, weil die maximale Distanz zwischen zwei Korrelationswerten 2 beträgt:

```text
Distanz = abs(Guess - wahres_r)
Punkte = max(0, round(100 * (1 - Distanz / 2)))
```

Wenn Sie strenger bewerten möchten, ändern Sie in `app.py`:

```python
SCORING_DENOMINATOR = 2.0
```

zu:

```python
SCORING_DENOMINATOR = 1.0
```


Hinweis: Die SQLite-Datei ist für eine Live-Sitzung praktisch. Für langfristige Speicherung über App-Neustarts hinweg sollten Sie eine externe Datenbank nutzen.
