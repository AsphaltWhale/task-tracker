; Task Tracker — установщик Windows (NSIS)
; Сборка из каталога packaging:  makensis installer.nsi
; Требует: заранее собранный dist\TaskTracker\ (PyInstaller) и tasktracker.ico

!include "MUI2.nsh"
!include "FileFunc.nsh"

!define APPNAME        "Task Tracker"
!define APPVERSION     "0.5.1"
!define EXENAME        "TaskTracker.exe"
!define UNINSTEXE      "Uninstall ${APPNAME}.exe"
!define PUBLISHER      "Asphalt Whale"
!define REGKEY         "Software\Microsoft\Windows\CurrentVersion\Uninstall\TaskTracker"

Name "${APPNAME}"
OutFile "output\TaskTracker-Setup-${APPVERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\TaskTracker"
InstallDirRegKey HKCU "${REGKEY}" ""
RequestExecutionLevel user
SetCompressor /SOLID lzma
Unicode True

!define MUI_ICON "tasktracker.ico"
!define MUI_UNICON "tasktracker.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP_NOSTRETCH
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXENAME}"
!define MUI_FINISHPAGE_RUN_TEXT "Запустить ${APPNAME}"
!define MUI_FINISHPAGE_LINK "Открыть страницу проекта"
!define MUI_FINISHPAGE_LINK_LOCATION "https://github.com/AsphaltWhale/task-tracker"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_SHOW_README "$INSTDIR\README.txt"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Russian"

; ---------------------------------------------------------------- components

Section "${APPNAME} (обязательно)" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "..\dist\TaskTracker\*.*"
  File "..\README.md"
  FileOpen $0 "$INSTDIR\README.txt" w
  FileWrite $0 "Task Tracker ${APPVERSION}$\r$\r$\nСервер запущен в фоне — значок в системном трее (часы, стрелка «Показать скрытые значки»).$\r$\nПравый клик по значку: открыть браузер, остановить/запустить сервер, выход.$\r$\n$\r$\nАдрес: http://127.0.0.1:8010  (порт меняется в tasktracker.ini)$\r$\nДанные: %LOCALAPPDATA%\TaskTracker\data$\r$\nЖурнал: %LOCALAPPDATA%\TaskTracker\logs\launcher.log$\r$\n"
  FileClose $0

  ; запись в «Программы и компоненты»
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${APPVERSION}"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\${EXENAME}"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\${UNINSTEXE}"'
  WriteRegStr HKCU "${REGKEY}" "QuietUninstallString" '"$INSTDIR\${UNINSTEXE}" /S'
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1

  WriteUninstaller "$INSTDIR\${UNINSTEXE}"
SectionEnd

Section "Ярлык на рабочем столе" SecDesktop
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXENAME}" "" "$INSTDIR\${EXENAME}" 0
SectionEnd

Section "Ярлык в «Пуске»" SecStartMenu
  CreateDirectory "$SMPROGRAMS\${APPNAME}"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\${EXENAME}" "" "$INSTDIR\${EXENAME}" 0
  CreateShortcut "$SMPROGRAMS\${APPNAME}\${UNINSTEXE}" "$INSTDIR\${UNINSTEXE}"
SectionEnd

Section "Автозапуск при входе в Windows" SecAutostart
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APPNAME}" '"$INSTDIR\${EXENAME}"'
SectionEnd

; --------------------------------------------------------------- uninstaller

Section "Uninstall"
  ; остановить сервер, если он запущен
  nsExec::ExecToLog 'taskkill /F /IM ${EXENAME}'
  Sleep 800

  Delete "$DESKTOP\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk"
  Delete "$SMPROGRAMS\${APPNAME}\${UNINSTEXE}"
  RMDir "$SMPROGRAMS\${APPNAME}"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APPNAME}"
  DeleteRegKey HKCU "${REGKEY}"
  RMDir /r "$INSTDIR"
  ; данные пользователя (%LOCALAPPDATA%\TaskTracker) сохраняются —
  ; если нужно удалить и их, раскомментировать:
  ; RMDir /r "$LOCALAPPDATA\TaskTracker"
SectionEnd

; ------------------------------------------------------------------ language

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "Файлы программы. Без этого компонента работа невозможна."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Создать ярлык на рабочем столе для запуска сервера."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartMenu} "Добавить программу в меню «Пуск»."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecAutostart} "Запускать сервер автоматически при входе в Windows (значок появится в трее)."
!insertmacro MUI_FUNCTION_DESCRIPTION_END