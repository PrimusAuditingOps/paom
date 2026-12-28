import logging
import re
import unicodedata

from markupsafe import Markup

from odoo import _, fields, models
from odoo.tools import plaintext2html

_logger = logging.getLogger(__name__)

BAJA_WORDS = {'baja', 'stop', 'unsubscribe', 'stop promotions'}
HUMAN_WORDS = {'asesor', 'persona', 'humano', 'agente', 'ejecutivo'}
BOT_STATES = ('notice1_sent', 'waiting_info', 'notice2_sent', 'no_response')
MENU_INTENTS = {'1': 'quote', '2': 'undecided', '3': 'no', '4': 'call', '5': 'human'}


def _norm(text):
    text = unicodedata.normalize('NFKD', (text or '').lower())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.sub(r'[^a-z0-9 ]', ' ', text).split())


class PaoRecertificationBot(models.Model):
    _inherit = 'pao.recertification'

    bot_step = fields.Selection([
        ('ask_reason', 'Waiting for the reason'),
        ('ask_other', 'Waiting for a comment'),
        ('ask_info', 'Waiting for the question'),
        ('ask_schedule', 'Waiting for the call schedule'),
    ], string='Bot step', copy=False)
    bot_paused = fields.Boolean(
        string='Bot paused', copy=False,
        help='A person took over the conversation. The bot does not answer.')
    bot_unknown_count = fields.Integer(copy=False)

    # ------------------------------------------------------------------
    # Who is notified when the customer answers
    # ------------------------------------------------------------------
    def _whatsapp_get_responsible(self, related_message=False, related_record=False,
                                  whatsapp_account=False):
        self.ensure_one()
        config = self.env['pao.recert.config']._get_config(self.company_id)
        users = (self.responsible_id | config.responsible_user_id).filtered(
            lambda u: u.active and u._is_internal() and not u._is_superuser())
        return users or super()._whatsapp_get_responsible(
            related_message=related_message, related_record=related_record,
            whatsapp_account=whatsapp_account)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def _bot_handle_inbound(self, channel, text):
        self.ensure_one()
        config = self.env['pao.recert.config']._get_config(self.company_id)
        norm = _norm(text)
        self.message_post(
            body=Markup('<p>{}: {}</p>').format(_('WhatsApp reply'), text),
            subtype_xmlid='mail.mt_note')
        if norm in BAJA_WORDS or norm.startswith('baja '):
            return self._bot_optout(channel)
        if not config.bot_enabled or self.bot_paused:
            return
        if self.bot_step:
            return self._bot_continue(channel, config, norm, text)
        intent = self._bot_intent(norm)
        if self.state not in BOT_STATES and intent != 'human':
            return  # the case is already in the hands of a person
        if intent == 'quote':
            return self._bot_quote(channel, config)
        if intent == 'undecided':
            self.write({'state': 'waiting_info', 'bot_step': 'ask_info'})
            return self._bot_reply(channel, _(
                'Entendido. ¿Qué información te ayudaría para decidir (por '
                'ejemplo precio, fechas o alcance)? Escríbela aquí y un '
                'asesor de PAOMX te dará seguimiento.'))
        if intent == 'no':
            self.bot_step = 'ask_reason'
            return self._bot_ask_reason(channel)
        if intent == 'call':
            self.write({'state': 'call_requested', 'bot_step': 'ask_schedule'})
            return self._bot_reply(channel, _(
                'Con gusto. ¿En qué día y horario te conviene que te llamemos?'))
        if intent == 'human':
            return self._bot_handoff(channel, config, _('The customer asked for a person'))
        self.bot_unknown_count += 1
        if self.bot_unknown_count >= 2:
            return self._bot_handoff(channel, config, _('The bot could not understand the reply'))
        self._bot_reply(channel, _(
            'No logré entender tu respuesta. Puedes responder con un número:\n'
            '1. Quiero cotización\n2. Aún no lo decido\n3. No recertificaré\n'
            '4. Prefiero que me llamen\n5. Hablar con una persona'))

    def _bot_intent(self, norm):
        words = set(norm.split())
        if norm in MENU_INTENTS:
            return MENU_INTENTS[norm]
        if words & HUMAN_WORDS:
            return 'human'
        if 'llamen' in norm or 'llamar' in norm or 'llamada' in norm:
            return 'call'
        if 'no lo decido' in norm or 'aun no' in norm:
            return 'undecided'
        if (norm == 'no' or 'este ano no' in norm or 'no voy a recertificar' in norm
                or 'no recertificare' in norm):
            return 'no'
        if 'cotizacion' in norm or norm in ('si', 'claro', 'quiero', 'si quiero'):
            return 'quote'
        return False

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _bot_reply(self, channel, text):
        channel.sudo().with_context(recert_bot=True).message_post(
            body=plaintext2html(text), message_type='whatsapp_message',
            author_id=self.env.ref('base.partner_root').id,
            subtype_xmlid='mail.mt_comment')

    def _bot_activity(self, config, summary, note='', xmlid='mail.mail_activity_data_todo'):
        user = config.responsible_user_id or self.responsible_id
        if not user:
            return
        self.activity_schedule(
            xmlid,
            date_deadline=config._add_business_days(
                fields.Date.context_today(self), config.activity_days),
            user_id=user.id, summary=summary, note=note)

    def _bot_notify_team(self, text):
        group = self.env.ref('pao_recertification_reminder.group_recert_user')
        partners = group.users.filtered(
            lambda u: u.active and u._is_internal() and not u._is_superuser()).partner_id
        self.message_post(
            body=text, partner_ids=partners.ids, subtype_xmlid='mail.mt_comment')

    def _bot_quote(self, channel, config):
        self.write({'state': 'quote_requested', 'bot_step': False})
        self._bot_activity(config, _('Prepare and send the quotation'))
        self._bot_notify_team(_('The customer asked for a quotation.'))
        self._bot_reply(channel, _(
            '¡Gracias! Estamos preparando tu cotización. Un asesor de PAOMX '
            'te la enviará en los próximos días hábiles.'))

    def _bot_handoff(self, channel, config, reason):
        self.write({'bot_paused': True, 'bot_step': False})
        self._bot_activity(config, _('Follow up with the customer'), reason)
        self._bot_notify_team(reason)
        self._bot_reply(channel, _(
            'Claro, un asesor de PAOMX te contactará pronto. Gracias.'))

    def _bot_optout(self, channel):
        contact = self.contact_id
        if contact:
            contact.action_register_optout()
        self.bot_step = False
        self._bot_reply(channel, _(
            'Listo, ya no recibirás más mensajes de PAOMX por WhatsApp. Gracias.'))

    def _bot_reasons(self):
        reasons = self.env['pao.recert.lost.reason'].sudo().search([])
        return reasons, '\n'.join('%s. %s' % (i, r.name) for i, r in enumerate(reasons, 1))

    def _bot_ask_reason(self, channel):
        reasons, listing = self._bot_reasons()
        self._bot_reply(channel, _(
            'Gracias por avisarnos. ¿Nos compartes el motivo? Responde con el número:\n%s',
        ) % listing)

    def _bot_continue(self, channel, config, norm, text):
        step = self.bot_step
        if step == 'ask_reason':
            reasons, _listing = self._bot_reasons()
            choice = False
            if norm.isdigit():
                idx = int(norm)
                choice = reasons[idx - 1] if 1 <= idx <= len(reasons) else False
            elif len(norm) >= 4:
                for reason in reasons:
                    rn = _norm(reason.name)
                    if rn and (rn in norm or norm in rn):
                        choice = reason
                        break
            if not choice:
                self.bot_unknown_count += 1
                if self.bot_unknown_count >= 2:
                    return self._bot_handoff(
                        channel, config, _('The bot could not understand the reason'))
                return self._bot_ask_reason(channel)
            if choice.is_other:
                self.write({'bot_step': 'ask_other', 'lost_reason_id': choice.id})
                return self._bot_reply(channel, _('Cuéntanos brevemente el motivo.'))
            return self._bot_close_lost(channel, choice, '')
        if step == 'ask_other':
            return self._bot_close_lost(channel, self.lost_reason_id, text)
        if step == 'ask_info':
            vals = {'bot_step': False}
            if self.state == 'waiting_info':
                vals['state'] = 'notice1_sent'  # the second notice still follows
            self.write(vals)
            self._bot_activity(config, _('Answer the customer question'), text)
            self._bot_notify_team(_('The customer asked for information.'))
            return self._bot_reply(channel, _(
                'Gracias, ya registramos tu duda. Un asesor de PAOMX te '
                'dará seguimiento.'))
        if step == 'ask_schedule':
            self.bot_step = False
            self._bot_activity(
                config, _('Call the customer'), text, 'mail.mail_activity_data_call')
            self._bot_notify_team(_('The customer asked to be called.'))
            return self._bot_reply(channel, _(
                'Gracias, un asesor de PAOMX te llamará en ese horario.'))

    def _bot_close_lost(self, channel, reason, comment):
        self.write({
            'state': 'lost', 'bot_step': False, 'lost_reason_id': reason.id,
            'lost_comment': comment or False,
        })
        self._bot_reply(channel, _(
            'Gracias por tu respuesta, tomamos nota. Si más adelante quieres '
            'recertificar, escríbenos con confianza.'))
