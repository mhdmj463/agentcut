; AgentCut 安装器附加动作：在文件夹右键菜单加入「用 AgentCut 打开」。
; .agentcut 是目录包，无法像普通文件那样双击关联，因此用目录右键菜单。

!macro customInstall
  WriteRegStr HKCU "Software\Classes\Directory\shell\AgentCut" "" "用 AgentCut 打开"
  WriteRegStr HKCU "Software\Classes\Directory\shell\AgentCut" "Icon" "$INSTDIR\AgentCut.exe"
  WriteRegStr HKCU "Software\Classes\Directory\shell\AgentCut\command" "" '"$INSTDIR\AgentCut.exe" "%1"'
!macroend

!macro customUnInstall
  DeleteRegKey HKCU "Software\Classes\Directory\shell\AgentCut"
!macroend
