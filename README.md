# Notruf Hamburg – Roblox RP Discord Bot

Ein deutschsprachiger Discord-Bot zur Organisation eines Roblox-Roleplay-Servers. Notrufe, Einsatzlagen und Dienstmeldungen sind ausschließlich fiktive RP-Funktionen und keine echten Notrufdienste.

## Funktionen

### Spieler
- `/profil`: Roblox-Name und Funkrufname speichern
- `/notruf`: RP-Notruf mit Ort, Beschreibung, Priorität und Zuständigkeitsbereich (Polizei, Feuerwehr, Rettungsdienst oder alle Bereiche) an die Leitstelle melden
- `/whitelist`: Fraktions-/Whitelistbewerbung einreichen
- `/fahrzeug`: RP-Fahrzeug mit Kennzeichen registrieren
- `/würfel`: W20 für RP-Situationen

### Leitstelle und Dienst
- `/dienst`: Dienstbeginn und Dienstende
- `/status`: Verfügbar, im Einsatz oder Pause
- `/dienstliste`: aktive Einheiten mit gespeichertem Status anzeigen
- `/leitstelle`: kompakte Übersicht offener Einsätze und aktiver Einheiten
- `/einsatzliste`: offene RP-Einsätze anzeigen
- `/einsatzstatus`: Einsatz auf Zugewiesen, Auf Anfahrt, Vor Ort oder In Bearbeitung setzen
- `/einsatzzuweisen`: Einsatz einer Einheit zuweisen
- `/einsatzabschluss`: Einsatz mit Abschlussbericht schließen

### Team
- `/move`: Mitglied in einen Sprachkanal verschieben
- `/ticketpanel`: privates Support-Ticket-Panel posten
- Ticket-Schließen per Button
- `/bewerbungen`: offene Bewerbungen anzeigen
- Bewerbungen per Button annehmen/ablehnen
- `/fraktion`: Fraktion eines Mitglieds setzen
- `/verwarnen`: Verwarnung dokumentieren
- `/serverinfo`: Server- und Bot-Informationen
- `/hilfe`: Befehlsübersicht

Daten werden lokal in SQLite gespeichert. Beim Start ergänzt der Bot ältere Datenbanken automatisch um die neuen Felder für Einsatzbereiche und Einheitenstatus.

## Lokal starten
1. Python 3.11 oder neuer installieren.
2. Abhängigkeiten installieren: `python -m pip install -r requirements.txt`
3. `.env.example` nach `.env` kopieren und die Werte eintragen.
4. Starten: `python bot.py`

## Discord konfigurieren
1. Im Discord Developer Portal eine Application erstellen und einen Bot hinzufügen.
2. Unter **Bot** den **Server Members Intent** aktivieren.
3. Unter OAuth2 → URL Generator die Scopes `bot` und `applications.commands` auswählen.
4. Rechte auswählen: View Channels, Send Messages, Embed Links, Read Message History, Manage Channels und Move Members.
5. Bot einladen und die Bot-Rolle passend unter die Teamrollen setzen.

Administratorrechte sind nicht erforderlich. Gib dem Bot nur die Rechte, die er braucht.

## Umgebungsvariablen
Die IDs findest du in Discord, wenn du unter Einstellungen → Erweitert den Entwicklermodus einschaltest. Danach Rechtsklick auf Server/Rolle/Kanal → ID kopieren.

| Variable | Bedeutung |
|---|---|
| `DISCORD_TOKEN` | geheimer Bot-Token |
| `GUILD_ID` | Discord-Server-ID; Commands werden damit schneller synchronisiert |
| `STAFF_ROLE_ID` | Teamrolle für geschützte Befehle |
| `DISPATCH_CHANNEL_ID` | Kanal für neue RP-Notrufe |
| `APPLICATION_CHANNEL_ID` | Kanal für Whitelistbewerbungen |
| `TICKET_CATEGORY_ID` | Kategorie für private Tickets |
| `LOG_CHANNEL_ID` | Team-Logkanal |
| `DATABASE_PATH` | SQLite-Dateipfad |

## Hosting auf Render
Der Bot ist ein dauerhaft laufender Prozess und sollte als **Background Worker** laufen, nicht als Web Service.

1. Bei Render anmelden und **New + → Background Worker** wählen.
2. Das GitHub-Repository `tulixpro/Palm-bot` verbinden.
3. Runtime/Language: Python.
4. Build Command: `pip install -r requirements.txt`
5. Start Command: `python bot.py`
6. Unter Environment die Variablen aus `.env.example` eintragen. Den echten Bot-Token nur in Render als Environment Variable eintragen, niemals in GitHub.
7. Für dauerhafte SQLite-Daten einen Persistent Disk-Speicher verwenden und `DATABASE_PATH` auf einen Pfad im Mount-Verzeichnis setzen, zum Beispiel `/var/data/notruf_hamburg.sqlite3`.
8. Deploy starten und die Logs prüfen.

Render-Angebote, Preise und Disk-Verfügbarkeit können sich ändern. Prüfe vor dem Erstellen die aktuellen Kosten. Ohne persistenten Speicher können SQLite-Daten bei einem Redeploy verloren gehen. Für größere Server ist später PostgreSQL sinnvoll.

## Roblox-Anbindung
Diese Version speichert Roblox-Namen als Profilangabe. Sie verifiziert Roblox-Konten nicht und kann keine Spieler im Roblox-Spiel teleportieren oder Spielereignisse auslesen. Eine echte Spielintegration braucht zusätzlich ein Lua-Script im eigenen Roblox-Erlebnis und eine abgesicherte Web-API. Das kann als separates Modul ergänzt werden.

## Sicherheit
- Bot-Token niemals in GitHub committen, posten oder in Screenshots zeigen.
- Wenn ein Token versehentlich veröffentlicht wurde, sofort im Developer Portal zurücksetzen.
- Erst auf einem privaten Testserver ausprobieren.
- Keine echten Notfälle oder sensiblen persönlichen Notfalldaten über diesen RP-Bot melden.
