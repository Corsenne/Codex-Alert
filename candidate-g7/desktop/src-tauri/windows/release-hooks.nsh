; G7 v1.2.2 candidate safety hook.
; No automatic activation, update, rollback or registration.
; Production cutover requires a separate verified procedure.

!macro NSIS_HOOK_POSTINSTALL
  DetailPrint "G7 candidate: automatic integration disabled"
!macroend

; Uninstall does not alter the Chrome extension or Codex Hook.
; A dedicated G7-to-G5 recovery procedure is required.