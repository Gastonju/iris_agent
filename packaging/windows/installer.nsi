; Installeur NSIS d'Iris Agent — empaquette le build PyInstaller (dist\iris-agent\,
; voir build_installer.ps1) en installeur .exe classique.
;
; Installation PAR UTILISATEUR, jamais par machine : $LOCALAPPDATA, RequestExecutionLevel
; user, aucun prompt UAC — même choix que shared/app_autostart.py (registre
; HKEY_CURRENT_USER, aucun droit administrateur requis pour le lancement au démarrage).
;
; VERSION est passée par build_installer.ps1 via /DVERSION=x.y.z (lu depuis VERSION,
; même source que packaging/linux/*.sh) ; repli "0.0.0" si invoqué directement.
;
; SHARED_KEY_FILE (/DSHARED_KEY_FILE=chemin, facultatif) : clé Groq livrée avec l'app.
; L'installeur produit porte alors un autre nom et ne doit jamais être publié.
Unicode true

!ifndef VERSION
  !define VERSION "0.0.0"
!endif

!define APP_NAME "Iris Agent"
!define UNINSTALL_REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\IrisAgent"
!define AUTOSTART_REGKEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define AUTOSTART_VALUE_NAME "IrisAgent"

Name "${APP_NAME}"
!ifdef SHARED_KEY_FILE
  OutFile "..\..\dist\Iris-Agent-Setup-${VERSION}-prive.exe"
!else
  OutFile "..\..\dist\Iris-Agent-Setup-${VERSION}.exe"
!endif
InstallDir "$LOCALAPPDATA\Programs\IrisAgent"
RequestExecutionLevel user
Icon "..\..\assets\icon\icon.ico"
UninstallIcon "..\..\assets\icon\icon.ico"
SetCompressor /SOLID lzma

; Suit la langue de Windows, l'anglais sinon.
LoadLanguageFile "${NSISDIR}\Contrib\Language files\English.nlf"
LoadLanguageFile "${NSISDIR}\Contrib\Language files\French.nlf"
LangString IRIS_IS_OPEN ${LANG_ENGLISH} "Iris is open. Right-click its icon near the clock, choose Quit, then click Retry."
LangString IRIS_IS_OPEN ${LANG_FRENCH} "Iris est ouvert. Fais un clic droit sur son icône près de l'horloge, choisis Quitter, puis clique sur Réessayer."
LangString CLAUDE_IS_OPEN ${LANG_ENGLISH} "Claude is using Iris. Quit Claude, then click Retry."
LangString CLAUDE_IS_OPEN ${LANG_FRENCH} "Claude se sert d'Iris. Quitte Claude, puis clique sur Réessayer."
LangString IRIS_IS_READING ${LANG_ENGLISH} "Iris is finishing reading a file. Wait a few minutes, then click Retry."
LangString IRIS_IS_READING ${LANG_FRENCH} "Iris finit de lire un fichier. Attends quelques minutes, puis clique sur Réessayer."

; Les fichiers d'un programme ouvert ne se remplacent pas : on demande de le fermer,
; sans jamais le tuer.
!macro WaitUntilClosed NAME MESSAGE
  retry_${MESSAGE}:
  IfFileExists "$INSTDIR\${NAME}.exe" 0 closed_${MESSAGE}
  ClearErrors
  FileOpen $0 "$INSTDIR\${NAME}.exe" a
  IfErrors 0 free_${MESSAGE}
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(${MESSAGE})" /SD IDCANCEL IDRETRY retry_${MESSAGE}
  Abort
  free_${MESSAGE}:
  FileClose $0
  closed_${MESSAGE}:
!macroend

!macro WaitUntilIrisIsClosed
  !insertmacro WaitUntilClosed "iris-agent" IRIS_IS_OPEN
  ; Lancé par Claude, même quand la fenêtre d'Iris est fermée.
  !insertmacro WaitUntilClosed "iris-mcp" CLAUDE_IS_OPEN
  ; S'arrête tout seul quelques minutes après Iris, au plus tard.
  !insertmacro WaitUntilClosed "iris-pdf" IRIS_IS_READING
!macroend

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "Install"
  !insertmacro WaitUntilIrisIsClosed
  ; Une mise à jour ne garde aucun fichier de la version précédente.
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "..\..\dist\iris-agent\*.*"
!ifdef SHARED_KEY_FILE
  ; Rangée dans le trousseau puis effacée au premier lancement (shared/security/shared_key.py).
  File "/oname=shared.key" "${SHARED_KEY_FILE}"
!endif

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\iris-agent.exe"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall Iris Agent.lnk" "$INSTDIR\uninstall.exe"
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\iris-agent.exe"

  WriteUninstaller "$INSTDIR\uninstall.exe"

  WriteRegStr HKCU "${UNINSTALL_REGKEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${UNINSTALL_REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_REGKEY}" "Publisher" "Gaston"
  WriteRegStr HKCU "${UNINSTALL_REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_REGKEY}" "DisplayIcon" "$INSTDIR\iris-agent.exe"
  WriteRegStr HKCU "${UNINSTALL_REGKEY}" "UninstallString" "$INSTDIR\uninstall.exe"
  WriteRegDWORD HKCU "${UNINSTALL_REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_REGKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  !insertmacro WaitUntilIrisIsClosed

  ; Retire l'entrée de lancement au démarrage si elle pointait vers cet
  ; exécutable (shared/app_autostart.py écrit cette même clé) : sinon elle
  ; survivrait à la désinstallation et pointerait vers un exécutable disparu.
  DeleteRegValue HKCU "${AUTOSTART_REGKEY}" "${AUTOSTART_VALUE_NAME}"

  ; Seulement ce qu'Iris a installé : le dossier choisi peut contenir autre chose.
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\iris-agent.exe"
  Delete "$INSTDIR\iris-mcp.exe"
  Delete "$INSTDIR\iris-pdf.exe"
  Delete "$INSTDIR\shared.key"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Uninstall Iris Agent.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"
  Delete "$DESKTOP\${APP_NAME}.lnk"

  DeleteRegKey HKCU "${UNINSTALL_REGKEY}"
SectionEnd
