import hmac

from odoo import http
from odoo.http import request


class RecertConsentController(http.Controller):
    """Public page where the reminder contact accepts or declines WhatsApp
    reminders. Access is granted only by the personal token sent by email,
    and only while the consent is still pending."""

    def _get_contact(self, contact_id, token):
        contact = request.env['pao.recert.contact'].sudo().browse(contact_id)
        if (not contact.exists() or not contact.consent_token
                or not hmac.compare_digest(contact.consent_token, token or '')):
            return request.env['pao.recert.contact']
        return contact

    @http.route('/recertification/consent/<int:contact_id>/<string:token>',
                type='http', auth='public', website=True, sitemap=False)
    def consent_page(self, contact_id, token, **kwargs):
        contact = self._get_contact(contact_id, token)
        if not contact or contact.consent_state != 'pending':
            return request.render('pao_recertification_reminder.consent_closed_page')
        config = request.env['pao.recert.config'].sudo()._get_config(contact.company_id)
        return request.render('pao_recertification_reminder.consent_page', {
            'contact': contact,
            'consent_text': config.consent_text,
            'action_link': '/recertification/consent/%s/%s/response' % (contact_id, token),
        })

    @http.route('/recertification/consent/<int:contact_id>/<string:token>/response',
                type='http', auth='public', website=True, methods=['POST'],
                sitemap=False)
    def consent_response(self, contact_id, token, **kwargs):
        contact = self._get_contact(contact_id, token)
        if not contact or contact.consent_state != 'pending':
            return request.render('pao_recertification_reminder.consent_closed_page')
        config = request.env['pao.recert.config'].sudo()._get_config(contact.company_id)
        if kwargs.get('decision') == 'accept':
            contact._consent_from_link(
                True, config.consent_text,
                request.httprequest.remote_addr,
                request.httprequest.user_agent.string)
            return request.render('pao_recertification_reminder.consent_accepted_page')
        contact._consent_from_link(False, config.consent_text, request.httprequest.remote_addr,
                                   request.httprequest.user_agent.string)
        return request.render('pao_recertification_reminder.consent_declined_page')
