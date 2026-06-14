---
description: Security-Review aller aktuellen Code-Änderungen (git diff). Kein manuelles Angeben von Dateien nötig.
agent: security
---

Führe einen vollständigen Sicherheits-Review aller aktuellen Änderungen durch.

Ermittle die geänderten Dateien selbst über `git diff HEAD`.
Falls nichts uncommitted ist, prüfe den letzten Commit mit `git diff HEAD~1`.

Erstelle anschließend den vollständigen Sicherheitsbericht im vorgegebenen Format.