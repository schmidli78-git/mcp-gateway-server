# Apache-2.0-Komponenten

Die MIT-Lizenz dieses Projekts ersetzt keine Lizenzen von
Drittanbieter-Komponenten.

## Apache ECharts

- **Datei:** `templates/echarts.min.js`
- **Quelle:** https://echarts.apache.org/
- **Lizenz:** Apache License 2.0
- **Copyright:** Apache Software Foundation (ASF)

Der Quellcode dieser Datei enthält den ASF-Lizenzkopf. Bei
Weiterverteilung dieser Komponente sind die Anforderungen der
Apache-2.0-Lizenz zu beachten, insbesondere:

- Beibehaltung der Lizenz- und Copyright-Vermerke in der Datei
  (der Kopfkommentar in `templates/echarts.min.js` ist erhalten),
- Bereitstellung der Lizenz unter
  <http://www.apache.org/licenses/LICENSE-2.0>,
- Kennzeichnung von Änderungen an der Datei.

Die vollständige Lizenztext-Datei `LICENSES/Apache-2.0.txt` liegt
diesem Projekt bei.

## Weitere Drittanbieter-Komponenten

Alle übrigen Python-Abhängigkeiten (`requirements.txt`) sind
Open-Source-Komponenten unter ihren eigenen Lizenzen:

| Komponente | Version | Lizenz |
|------------|---------|--------|
| FastAPI | 0.168.0 | MIT |
| Uvicorn | 0.56.0 | BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| mcp (Model Context Protocol SDK) | 2.3.0 | MIT |
| cryptography | 50.0.2 | Apache-2.0 / BSD-3-Clause dual |

Diese Abhängigkeiten werden nicht in das Release-ZIP aufgenommen;
sie werden bei der Installation über `pip` aus den offiziellen
Quellen installiert.