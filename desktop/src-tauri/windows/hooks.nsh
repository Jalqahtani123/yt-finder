; The server tidies its database for a moment after the window has closed. Wait for it, so its file can be replaced.
!macro WAIT_FOR_SIDECAR
  StrCpy $R8 0
  ${Do}
    nsExec::ExecToStack 'cmd /c tasklist /FI "IMAGENAME eq scoutos-sidecar.exe" /NH | find /I "scoutos-sidecar.exe"'
    Pop $R9
    Pop $R7
    ${If} $R9 != 0
      ${ExitDo}
    ${EndIf}
    Sleep 500
    IntOp $R8 $R8 + 1
  ${LoopUntil} $R8 >= 50
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro WAIT_FOR_SIDECAR
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro WAIT_FOR_SIDECAR
!macroend
