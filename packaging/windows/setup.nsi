Target amd64-unicode
Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 32
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "owned.nsh"
!define ARP "Software\Microsoft\Windows\CurrentVersion\Uninstall\StockRadar"
!define LOGIN "Software\Microsoft\Windows\CurrentVersion\Run"
!define LABEL "观潮 StockRadar"
!define MENU "$SMPROGRAMS\观潮 StockRadar"
!define DEST "$LOCALAPPDATA\Programs\StockRadar"
Name "${LABEL} ${VERSION}"
OutFile "${OUTPUT}"
InstallDir "${DEST}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${LABEL}"
VIAddVersionKey "CompanyName" "StockRadar"
VIAddVersionKey "FileDescription" "${LABEL} · 当前用户安装程序"
VIAddVersionKey "LegalCopyright" "StockRadar"
VIAddVersionKey "FileVersion" "${VERSION}.0"
VIAddVersionKey "ProductVersion" "${VERSION}"
!define MUI_ICON "StockRadar.ico"
!define MUI_UNICON "StockRadar.ico"
!define MUI_WELCOMEPAGE_TITLE "安装观潮 StockRadar ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "本程序仅为当前用户安装，无需管理员权限。$\r$\n$\r$\n程序文件保存在当前用户的本地 Programs 目录。资料库独立保存在 %LOCALAPPDATA%\StockRadar。$\r$\n$\r$\n升级前请备份资料，暂停重点监测和后台积累，并从系统托盘退出观潮。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\StockRadar.exe"
!define MUI_FINISHPAGE_RUN_TEXT "打开观潮"
!define MUI_FINISHPAGE_TEXT "已创建开始菜单和桌面快捷方式。$\r$\n$\r$\n首次使用可先看示例数据。按 F1 打开内置手册。换电脑时请通过「安全与偏好」导出和恢复加密迁移包。"
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "将移除当前用户的观潮程序和快捷方式。$\r$\n$\r$\n自选、账本、密码保护、备份和行情库保留在 %LOCALAPPDATA%\StockRadar。"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Var NewDir
Var OldDir

!macro ensureIdle
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\StockRadar.Windows.Desktop") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_OK|MB_ICONEXCLAMATION "观潮仍在运行。请暂停重点监测、后台积累，关闭自检，从托盘退出观潮后重试。" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
!macroend

!macro checkTarget
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR") i.r0'
  ${If} $0 != -1
    IntOp $1 $0 & 0x400
    ${If} $1 != 0
      MessageBox MB_OK|MB_ICONSTOP "安装目录是链接或重解析点。为避免改变其他位置的文件，已停止操作。" /SD IDOK
      SetErrorLevel 4
      Abort
    ${EndIf}
  ${EndIf}
!macroend

!macro checkOwner
  ; A foreign file with the same name must not authorize replacement.
  StrCpy $1 ""
  ClearErrors
  FileOpen $0 "$INSTDIR\StockRadar.install" r
  ${IfNot} ${Errors}
    FileRead $0 $1 11
    FileClose $0
  ${EndIf}
  ${If} $1 != "StockRadar "
    MessageBox MB_OK|MB_ICONSTOP "目标文件夹不属于本程序或安装标记已损坏，已保留原文件。" /SD IDOK
    SetErrorLevel 4
    Abort
  ${EndIf}
!macroend

Function .onInit
  SetShellVarContext current
  SetRegView 64
  StrCpy $INSTDIR "${DEST}"
  ; A verified in-app update opens the installer before the UI releases its
  ; process mutex. Wait briefly, then apply the normal installation checks.
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/WAITFORSTOCKRADAR" $R1
  ${IfNot} ${Errors}
    StrCpy $R2 0
    ${DoWhile} $R2 < 120
      System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\StockRadar.Windows.Desktop") p.r0'
      ${If} $0 == 0
        ${Break}
      ${EndIf}
      System::Call 'kernel32::CloseHandle(p r0)'
      Sleep 250
      IntOp $R2 $R2 + 1
    ${Loop}
  ${EndIf}
  ClearErrors
  !insertmacro ensureIdle
FunctionEnd

Function un.onInit
  SetShellVarContext current
  SetRegView 64
  ${If} $INSTDIR != "${DEST}"
  ${OrIfNot} ${FileExists} "$INSTDIR\StockRadar.install"
    MessageBox MB_OK|MB_ICONSTOP "安装目录不匹配，已取消卸载。" /SD IDOK
    SetErrorLevel 3
    Abort
  ${EndIf}
  !insertmacro checkTarget
  !insertmacro checkOwner
  !insertmacro ensureIdle
FunctionEnd

Section
  !insertmacro ensureIdle
  StrCpy $INSTDIR "${DEST}"
  CreateDirectory "$LOCALAPPDATA\Programs"
  !insertmacro checkTarget
  ${If} ${FileExists} "$INSTDIR\StockRadar.install"
    !insertmacro checkOwner
  ${ElseIf} ${FileExists} "$INSTDIR\*.*"
    ; Windows wildcard searches may count "." and "..". A non-recursive
    ; remove succeeds only for a truly empty directory.
    ClearErrors
    RMDir "$INSTDIR"
    ${If} ${Errors}
      MessageBox MB_OK|MB_ICONSTOP "目标文件夹已有其他文件，请先保留并移走该文件夹，再重新安装。" /SD IDOK
      SetErrorLevel 4
      Abort
    ${EndIf}
  ${EndIf}
  ; Stage all files before touching a previous installation on the same volume.
  ClearErrors
  GetTempFileName $NewDir "$LOCALAPPDATA\Programs"
  IfErrors fail
  Delete "$NewDir"
  CreateDirectory "$NewDir"
  IfErrors fail
  SetOutPath "$NewDir"
  File /r "${PAYLOAD}/*"
  WriteUninstaller "$NewDir\Uninstall.exe"
  FileOpen $0 "$NewDir\StockRadar.install" w
  FileWrite $0 "StockRadar ${VERSION}"
  FileClose $0
  SetOutPath "$LOCALAPPDATA\Programs"
  IfErrors fail
  ${If} ${FileExists} "$INSTDIR\StockRadar.install"
    GetTempFileName $OldDir "$LOCALAPPDATA\Programs"
    IfErrors fail
    Delete "$OldDir"
    Rename "$INSTDIR" "$OldDir"
    IfErrors fail
  ${EndIf}
  Rename "$NewDir" "$INSTDIR"
  ${If} ${Errors}
    ${If} $OldDir != ""
      Rename "$OldDir" "$INSTDIR"
    ${EndIf}
    Goto fail
  ${EndIf}
  ${If} $OldDir != ""
    StrCpy $2 ""
    FileOpen $0 "$OldDir\StockRadar.install" r
    ${IfNot} ${Errors}
      FileRead $0 $2 13
      FileClose $0
    ${EndIf}
    ${If} $2 == "StockRadar 4."
    ${OrIf} $2 == "StockRadar 5."
    ${OrIf} $2 == "StockRadar 6."
      !insertmacro cleanPrevious "$OldDir"
    ${EndIf}
    !insertmacro cleanPayload "$OldDir"
  ${EndIf}
  SetOutPath "$INSTDIR"
  CreateDirectory "${MENU}"
  CreateShortcut "${MENU}\观潮 StockRadar.lnk" "$INSTDIR\StockRadar.exe"
  CreateShortcut "${MENU}\观潮图形兼容模式.lnk" "$INSTDIR\StockRadar.exe" "--software-rendering"
  CreateShortcut "${MENU}\观潮离线自检.lnk" "$INSTDIR\StockRadarCheck.exe"
  CreateShortcut "${MENU}\观潮用户手册.lnk" "$INSTDIR\StockRadar-Guide.pdf"
  CreateShortcut "$DESKTOP\观潮 StockRadar.lnk" "$INSTDIR\StockRadar.exe"
  WriteRegStr HKCU "${ARP}" "DisplayName" "${LABEL}"
  WriteRegStr HKCU "${ARP}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${ARP}" "DisplayIcon" "$INSTDIR\StockRadar.exe"
  WriteRegStr HKCU "${ARP}" "Publisher" "StockRadar"
  WriteRegStr HKCU "${ARP}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${ARP}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${ARP}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${ARP}" "NoModify" 1
  WriteRegDWORD HKCU "${ARP}" "NoRepair" 1
  WriteRegDWORD HKCU "${ARP}" "EstimatedSize" ${KIB}
  Goto done
  fail:
    ${If} $NewDir != ""
      !insertmacro cleanPayload "$NewDir"
    ${EndIf}
    MessageBox MB_OK|MB_ICONSTOP "安装未完成。请检查可用空间、当前用户权限和程序是否已退出。资料目录未作更改。" /SD IDOK
    SetErrorLevel 5
    Abort
  done:
SectionEnd

Section "Uninstall"
  !insertmacro checkTarget
  !insertmacro checkOwner
  !insertmacro ensureIdle
  SetOutPath "$TEMP"
  ReadRegStr $0 HKCU "${LOGIN}" "StockRadar"
  ${If} $0 == '"$INSTDIR\StockRadar.exe" --login'
    DeleteRegValue HKCU "${LOGIN}" "StockRadar"
  ${EndIf}
  Delete "${MENU}\观潮 StockRadar.lnk"
  Delete "${MENU}\观潮图形兼容模式.lnk"
  Delete "${MENU}\观潮离线自检.lnk"
  Delete "${MENU}\观潮用户手册.lnk"
  RMDir "${MENU}"
  Delete "$DESKTOP\观潮 StockRadar.lnk"
  !insertmacro cleanPayload "$INSTDIR"
  DeleteRegKey HKCU "${ARP}"
SectionEnd
