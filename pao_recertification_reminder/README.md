# PAO: Recertification Reminder

## WhatsApp templates (create them in WhatsApp > Templates, then submit to Meta)

Both: model **Recertification** (`pao.recertification`), phone field
`contact_id.mobile`, language Spanish (MEX), category Marketing, account of
PAOMX. Variables of type *Field*:

| Variable | Field path |
|---|---|
| {{1}} | `contact_id.name` |
| {{2}} | `organization_id.name` |
| {{3}} | `registrynumber_id.name` |
| {{4}} | `expiry_date_text` |

### Notice 1
Body:
Hola {{1}}, te escribimos de PAOMX. El certificado de {{2}} (registro {{3}}) vence aproximadamente el {{4}}. Para evitar que se interrumpa tu certificación, podemos iniciar desde ahora tu recertificación. ¿Te preparamos una cotización?

Footer: Responde BAJA para no recibir más mensajes.
Quick reply buttons: `Sí, quiero cotización` · `Aún no lo decido` · `No, este año no`

### Notice 2
Body:
Hola {{1}}, te recordamos que el certificado de {{2}} (registro {{3}}) vence aproximadamente el {{4}}. Aún estás a tiempo de recertificarte sin interrupciones. ¿Quieres que te enviemos la cotización?

Footer: Responde BAJA para no recibir más mensajes.
Quick reply buttons: `Sí, quiero cotización` · `Prefiero que me llamen` · `No recertificaré`

Texts are provisional until approved by PAOMX and legal.

## Sending
* Manual: buttons "Send notice 1 / 2 now" on each case (they ignore the master switch).
* Automatic: scheduled action "Recertification: send WhatsApp notices"
  (inactive by default) plus the master switch in Settings. Business days only.
