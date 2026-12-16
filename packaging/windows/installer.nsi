; Installeur NSIS d'Iris Agent — empaquette le build PyInstaller (dist\iris-agent\,
; voir build_installer.ps1) en installeur .exe classique.
;
; Installation PAR UTILISATEUR, jamais par machine : $LOCALAPPDATA, RequestExecutionLevel
; user, aucun prompt UAC — même choix que shared/app_autostart.py (registre
; HKEY_CURRENT_USER, aucun droit administrateur requis pour le lancement au démarrage).
;
; VERSION est passée par build_installer.ps1 via /DVERSION=x.y.z (lu depuis VERSION,
; même source que packaging/linux/*.sh) ; repli "0.0.0" si invoqué directement.
Unicode true

!ifndef VERSION
  !define VERSION "0.0.0"
!endif

!define APP_NAME "Iris Agent"
!define UNINSTALL_REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\IrisAgent"
!define AUTOSTART_REGKEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define AUTOSTART_VALUE_NAME "IrisAgent"

Name "${APP_NAME}"
OutFile "..\..\dist\Iris-Agent-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\IrisAgent"
RequestExecutionLevel user
Icon "..\..\assets\icon\icon.ico"
UninstallIcon "..\..\assets\icon\icon.ico"
SetCompressor /SOLID lzma

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "Install"
  SetOutPath "$INSTDIR"
  File /r "..\..\dist\iris-agent\*.*"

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
  ; Retire l'entrée de lancement au démarrage si elle pointait vers cet
  ; exécutable (shared/app_autostart.py écrit cette même clé) : sinon elle
  ; survivrait à la désinstallation et pointerait vers un exécutable disparu.
  DeleteRegValue HKCU "${AUTOSTART_REGKEY}" "${AUTOSTART_VALUE_NAME}"

  RMDir /r "$INSTDIR"
  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Uninstall Iris Agent.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"
  Delete "$DESKTOP\${APP_NAME}.lnk"

  DeleteRegKey HKCU "${UNINSTALL_REGKEY}"
SectionEnd
