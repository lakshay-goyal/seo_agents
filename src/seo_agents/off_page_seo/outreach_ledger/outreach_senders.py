"""Where an approved, gate-checked message goes. Both senders build the same RFC 5322 message.

    OutboxFileOutreachSender  (default) writes <outbox>/<entry id>-<n>.eml for a person to send from their own mail
                              client. Nothing leaves the machine.
    SmtpOutreachSender        sends through an SMTP server you configure, only when SEO_OFFPAGE_SEND_ENABLED=1:
                              SEO_OFFPAGE_SMTP_HOST, SEO_OFFPAGE_SMTP_PORT (587), SEO_OFFPAGE_SMTP_USERNAME,
                              SEO_OFFPAGE_SMTP_PASSWORD (STARTTLS with certificate verification). Credentials are never logged.

Every message carries the sender's postal address in the footer and a List-Unsubscribe header pointing back to the
sender, so an opt-out is one click (record it with `python -m seo_agents.off_page_seo respond <id> --kind opt_out`).
"""

from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
import smtplib
import ssl

from seo_agents.shared.errors.exceptions import ConfigurationError
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.utils.config import setting_int
from seo_agents.utils.env_config import offpage_smtp_password, offpage_smtp_username

SEND_DISABLED_MESSAGE = ('SMTP sending is off. Set SEO_OFFPAGE_SEND_ENABLED=1 and SEO_OFFPAGE_SMTP_HOST to send, or use '
                         'the default outbox (.eml files you send yourself).')


def build_message(*, to, subject, body, from_name, from_address, postal_address, reference):
    message = EmailMessage()
    message['From'] = formataddr((from_name, from_address))
    message['To'] = to
    message['Subject'] = subject or ''
    message['Message-ID'] = make_msgid(idstring=reference)
    message['List-Unsubscribe'] = f'<mailto:{from_address}?subject=unsubscribe>'
    message.set_content(body.rstrip() + '\n\n--\n' + from_name + '\n' + postal_address + '\n')
    return message


class OutboxFileOutreachSender:
    name = 'outbox_file'

    def __init__(self, outbox_dir):
        self.outbox_dir = Path(outbox_dir)

    def send(self, **fields):
        message = build_message(**fields)
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        index = len(list(self.outbox_dir.glob(fields['reference'] + '-*.eml'))) + 1
        path = self.outbox_dir / f'{fields["reference"]}-{index}.eml'
        path.write_bytes(bytes(message))
        return {'delivered_by': self.name, 'message_id': message['Message-ID'], 'path': str(path)}


class SmtpOutreachSender:
    name = 'smtp'

    def __init__(self, host, port=587, username=None, password=None, smtp_factory=smtplib.SMTP):
        self.host, self.port, self.username, self.password = host, port, username, password
        self.smtp_factory = smtp_factory

    @classmethod
    def from_env(cls, verifier=None):
        verifier = verifier or EnvironmentVerifier()
        verifier.require_flag('SEO_OFFPAGE_SEND_ENABLED', SEND_DISABLED_MESSAGE, error=ConfigurationError)
        host = verifier.require('SEO_OFFPAGE_SMTP_HOST', SEND_DISABLED_MESSAGE, error=ConfigurationError)
        return cls(host, setting_int('SEO_OFFPAGE_SMTP_PORT', empty_means_default=True), offpage_smtp_username(),
                   offpage_smtp_password())

    def send(self, **fields):
        message = build_message(**fields)
        with self.smtp_factory(self.host, self.port, timeout=30) as smtp:
            smtp.starttls(context=ssl.create_default_context())   # verify the server certificate
            if self.username:
                smtp.login(self.username, self.password or '')
            smtp.send_message(message)
        return {'delivered_by': self.name, 'message_id': message['Message-ID']}
