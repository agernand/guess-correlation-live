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

Sicherer lokal per Environment Variable:

```bash
export ADMIN_PIN="mein-geheimes-passwort"
streamlit run app.py
```

Windows PowerShell:

```powershell
$env:ADMIN_PIN="mein-geheimes-passwort"
python -m streamlit run app.py
```

## Streamlit Cloud Secrets

Für Streamlit Community Cloud setzen Sie die PIN nicht im Code, sondern als Secret:

```toml
ADMIN_PIN = "mein-geheimes-passwort"
```

Diese Datei darf lokal niemals ins GitHub-Repository committed werden:

```text
.streamlit/secrets.toml
```

Die `.gitignore` verhindert das bereits.

## Studierendenansicht

```text
http://localhost:8501/?view=play&session=korrelation
```

In der Adminansicht wird ein QR-Code erzeugt.

## Ablauf im Seminar

1. Adminansicht öffnen.
2. Session-ID wählen, z. B. `korrelation`.
3. QR-Code zeigen.
4. Runde öffnen.
5. Studierende geben ihren Guess ab.
6. Runde schließen.
7. Lösung zeigen.
8. Nächste Runde öffnen.
9. Nach Runde 7: Quiz beenden und Leaderboard zeigen.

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

## Eigene Plot-Runden anpassen

Die Zieltypen stehen in `round_metadata()` in `app.py`.

Dort können Sie Korrelationen oder Plot-Typen verändern. Die tatsächlichen wahren Werte werden aus den generierten Daten berechnet:

```python
true_r = float(np.corrcoef(x, y)[0, 1])
```

Die Regressionslinie wird in `draw_scatter()` berechnet und nur bei `reveal=True` angezeigt:

```python
slope, intercept = np.polyfit(plot["x"], plot["y"], deg=1)
```

## Deployment auf Streamlit Community Cloud

1. Neues GitHub-Repository anlegen.
2. `app.py`, `requirements.txt`, `README.md`, `.gitignore` und `.streamlit/config.toml` hochladen.
3. In Streamlit Community Cloud das Repository verbinden.
4. Als Main file `app.py` wählen.
5. In den App-Secrets `ADMIN_PIN` setzen.
6. Deploy starten.

Hinweis: Die SQLite-Datei ist für eine Live-Sitzung praktisch. Für langfristige Speicherung über App-Neustarts hinweg sollten Sie eine externe Datenbank nutzen.
