import logging

from odoo import models
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)


class DiscussChannel(models.Model):
    _inherit = 'discuss.channel'

    def message_post(self, *args, **kwargs):
        message = super().message_post(*args, **kwargs)
        if self.channel_type != 'whatsapp' or message.message_type != 'whatsapp_message':
            return message
        try:
            # a failure in the bot must never lose the inbound message
            with self.env.cr.savepoint():
                self._recert_after_post(message, kwargs)
        except Exception:
            _logger.exception('Recertification bot failed on channel %s', self.id)
        return message

    def _recert_get_case(self, parent_id=False):
        parent = self.env['mail.message'].sudo().browse(parent_id) if parent_id else False
        if parent and parent.exists() and parent.model == 'pao.recertification':
            return self.env['pao.recertification'].sudo().browse(parent.res_id).exists()
        related = self.whatsapp_mail_message_id
        if related and related.model == 'pao.recertification':
            return self.env['pao.recertification'].sudo().browse(related.res_id).exists()
        return self.env['pao.recertification']

    def _recert_after_post(self, message, kwargs):
        case = self._recert_get_case(kwargs.get('parent_id'))
        if not case:
            return
        if kwargs.get('whatsapp_inbound_msg_uid'):
            case._bot_handle_inbound(self.sudo(), html2plaintext(message.body or '').strip())
        elif not self.env.context.get('recert_bot') and not case.bot_paused:
            # a person wrote in the conversation: the bot steps aside
            case.bot_paused = True
