# muSheetFlow nativ in Debian 13

Diese Variante läuft in einem **unprivilegierten Debian-13-LXC (Trixie)** mit
systemd als PID 1. Sie verwendet das bestehende produktive FastAPI-Entrypoint
`main:app`. Es liefert die mit Vite gebaute React-Oberfläche und die API unter
`/api` über einen einzigen lokalen Port aus. Python läuft in einem venv.
Tesseract und die Sprachdaten für Deutsch, Englisch, Italienisch und Französisch
kommen aus den Debian-Paketquellen. apt stellt auch Python 3.13 und Node.js bereit.
Node.js und npm werden für den Build und spätere Updates gebraucht.

Der Dienst läuft als `musheetflow`. Die Python- und npm-Abhängigkeiten sowie das
Frontend werden unter dem eigenen Build-Benutzer `musheetflow-build` eingerichtet. Die fertigen Releases unter `/opt/musheetflow` gehören
root. Der Dienst schreibt seine Daten nach `/var/lib/musheetflow`. Es braucht
kein Container-Runtime-Nesting. Der Dienst nutzt Unix-Dateirechte und systemd-
Optionen ohne zusätzliche Mount-Namespaces.

## Erstinstallation

Die folgenden Befehle im Debian-Gast als root ausführen. Für Installation und
Updates müssen die Debian-Paketquellen, GitHub beziehungsweise eine lokale
Bundle-Datei sowie PyPI und die npm-Registry erreichbar sein. Bei einem neuen
Gast zunächst Git installieren.

```bash
apt-get update
apt-get install -y --no-install-recommends git ca-certificates
git clone https://github.com/Karstack-overflow/muSheetFlow.git
cd muSheetFlow
branch=feat/native-debian-install
git switch "$branch"
bash deploy/native/install.sh --branch "$branch"
systemctl status musheetflow.service
```

Den Branch im Beispiel durch den gewünschten und bereits im Fork vorhandenen
Branch ersetzen. Der Installer erwartet eine ausdrückliche Branchwahl und speichert sie
in `/etc/musheetflow/branch`. Diese Fassung ist auf einem lokalen Feature-Branch
vorbereitet. Für einen lokalen Git-Stand kann stattdessen ein Bundle verwendet
werden, bis der gewünschte Branch im Fork verfügbar ist.

Im Entwicklungs-Checkout ein Bundle mit dem gewünschten benannten Branch
erstellen:

```bash
git bundle create musheetflow.bundle feat/native-debian-install
```

Die Bundle-Datei zusammen mit `deploy/native/` in den Debian-Gast übertragen. Im Gast:

```bash
bash deploy/native/install.sh --branch feat/native-debian-install --bundle /pfad/musheetflow.bundle
```

Der Dienst ist auf `127.0.0.1:3000` im Gast erreichbar. muSheetFlow bringt keine
eigene Anmeldung mit. Für den Zugriff vom Arbeitsplatz einen SSH-Tunnel öffnen:

```bash
ssh -N -L 13000:127.0.0.1:3000 USER@LXC-IP
```

Danach [http://127.0.0.1:13000/](http://127.0.0.1:13000/) im Browser öffnen.
Der Installer startet den Dienst und aktiviert den Start beim Booten. Für den
Betrieb bei Bedarf kann der Boot-Start abgeschaltet werden.

```bash
systemctl disable --now musheetflow.service
systemctl start musheetflow.service
systemctl stop musheetflow.service
journalctl -u musheetflow.service -n 100 --no-pager
```

## Aktualisieren und bei Bedarf zurückgehen

Laufende Jobs abschliessen und eine Sicherung anlegen. Dann als root im Gast:

```bash
musheetflow-update
cat /opt/musheetflow/current/REVISION
```

Der Updater lädt den gespeicherten Branch vom GitHub-Fork. Für einen lokal
bereitgestellten Stand kann man `musheetflow-update --bundle /pfad/musheetflow.bundle`
verwenden. Der GitHub-Fork bleibt dabei die Quelle für spätere Aufrufe ohne
`--bundle`. Nach einem Build in einem eigenen Release-Verzeichnis startet der
Updater den Dienst mit dem neuen Stand und prüft API und Oberfläche. Falls der
Start fehlschlägt, setzt er den Zeiger auf das vorige Release zurück und startet
es wieder. Die Daten bleiben im selben Datenverzeichnis.

Vorige Releases bleiben unter `/opt/musheetflow/releases` für eine manuelle
Rückkehr verfügbar. Die Datei `REVISION` in jedem Release zeigt den Commit.
Soll ein älteres Release erneut aktiviert werden, zuerst sichern und den
Dienst stoppen. Den Beispielpfad unten durch das gewünschte Release ersetzen.

```bash
systemctl stop musheetflow.service
switch_dir=$(mktemp -d /opt/musheetflow/.rollback.XXXXXXXX)
ln -s /opt/musheetflow/releases/release.BEISPIEL "$switch_dir/current"
mv -Tf "$switch_dir/current" /opt/musheetflow/current
rmdir "$switch_dir"
systemctl start musheetflow.service
```

Ein App-Update aktualisiert den Dienst und die installierten Administrationsskripte
nur, wenn der Installer aus dem neuen Stand erneut ausgeführt wird. Alte
Release-Verzeichnisse können nach erfolgreicher Prüfung und Sicherung entfernt
werden. Das aktive Release ermittelt `readlink -f /opt/musheetflow/current`.

## Sichern und wiederherstellen

`/var/lib/musheetflow` enthält Uploads, Projekteinstellungen, bestätigte
Stimmzuordnungen (`.voice-assignments/` im Projektordner), Instrumenten-Mapping,
Jobdaten und ZIP-Exporte. Vor der Sicherung laufende Jobs abschliessen und die
Anwendung stoppen. Die Konfiguration in `/etc/musheetflow` und die verwendete
Commit-ID mit der Datensicherung aufbewahren. Exportvorlagen und Registervorgaben
speichert der aktuelle Exportdialog im Browserprofil.

```bash
install -d -m 0700 /var/backups/musheetflow
backup="/var/backups/musheetflow/musheetflow-$(date +%Y%m%d-%H%M%S).tar.gz"
systemctl stop musheetflow.service
tar -C / -czf "$backup" var/lib/musheetflow etc/musheetflow
cat /opt/musheetflow/current/REVISION > "$backup.revision"
(cd "$(dirname "$backup")" && sha256sum "$(basename "$backup")") > "$backup.sha256"
systemctl start musheetflow.service
```

Zur Wiederherstellung möglichst zuerst einen separaten Debian-Gast mit dem
gesicherten Commit einrichten. Die folgenden Befehle prüfen und entpacken die
Sicherung in ein separates Verzeichnis. Sie bewahren die bisherigen Daten vor
dem Austausch auf. Bei einer systemd-Dienstkonfiguration ausserhalb der
mitgelieferten Unit die eigenen Drop-ins separat mitsichern und wiederherstellen.

```bash
(
    set -e
    backup=/pfad/zur/musheetflow-Sicherung.tar.gz
    (cd "$(dirname "$backup")" && sha256sum -c "$(basename "$backup").sha256")
    stage=$(mktemp -d /var/lib/.musheetflow-restore.XXXXXXXX)
    tar -xzf "$backup" -C "$stage"
    test -d "$stage/var/lib/musheetflow"
    test -f "$stage/etc/musheetflow/branch"
    systemctl stop musheetflow.service
    mv /var/lib/musheetflow "$stage/bisherige-daten"
    mv "$stage/var/lib/musheetflow" /var/lib/musheetflow
    chown -R musheetflow:musheetflow /var/lib/musheetflow
    install -m 0644 "$stage/etc/musheetflow/branch" /etc/musheetflow/branch
    systemctl start musheetflow.service
    printf 'Bisherige Daten: %s/bisherige-daten\n' "$stage"
)
```

Danach ein Projekt öffnen, gespeicherte Zuordnungen prüfen und ein vorhandenes
ZIP herunterladen. Das Skript gibt den Pfad der zuvor vorhandenen Daten aus.
