"""
Email sender using SMTP via aiosmtplib.

Sends verification, password reset, and invitation emails.
Crashes loudly if email configuration is missing.
"""
import aiosmtplib
from email.message import EmailMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Awaitable, Callable, List, Optional

from shared.config import get_settings
from shared.logger import get_logger
from shared.email_renderer import render_email
from shared.i18n import N_, translations
from shared.notify_guard import email_allowed
from shared.smtp import smtp_send_kwargs, stamp_headers
from auth.invitations import INVITATION_DAYS

logger = get_logger("api.mailer")


# Subject, heading and message of the notice a user gets when their two-factor
# login changes. Marked for translation here, translated when it is sent.
TWO_FACTOR_NOTICES = {
    "enabled": (
        N_("Two-factor login is on for your AddaxAI Connect account"),
        N_("Two-factor login is on"),
        N_("Two-factor login was switched on for your account. From now on you "
           "need a code from your authenticator app to log in."),
    ),
    "disabled": (
        N_("Two-factor login is off for your AddaxAI Connect account"),
        N_("Two-factor login is off"),
        N_("Two-factor login was switched off for your account. You now log in "
           "with your password only."),
    ),
    "reset": (
        N_("Two-factor login was reset for your AddaxAI Connect account"),
        N_("Two-factor login was reset"),
        N_("An admin reset the two-factor login of your account, for example "
           "because of a lost phone. Your authenticator app and your recovery "
           "codes no longer work for this account. You can set it up again "
           "after you log in."),
    ),
}

# The role whose links may go to a separate app (Settings.viewer_url).
VIEWER = "project-viewer"

# What a project role is called in a sentence, as in the web app.
ROLE_NAMES = {
    "project-admin": N_("project admin"),
    VIEWER: N_("project viewer"),
}


class EmailSender:
    """SMTP email sender for authentication flows.

    Every send_* method takes the language to write in: `users.language` of
    the receiver, or the server's language when the receiver has no account
    yet.
    """

    def __init__(self):
        """
        Initialize email sender with SMTP configuration.

        Configuration is validated lazily on first use.
        """
        self.settings = get_settings()
        self._smtp_kwargs: Optional[dict] = None

    def _url(self, path: str, viewer: bool) -> str:
        """A link for this receiver: a viewer may have an app of their own."""
        return self.settings.viewer_url(path) if viewer else self.settings.app_url(path)

    def _validate_config(self) -> dict:
        """
        Validate email configuration and return the SMTP arguments.

        Crashes if required email settings are not configured.
        Called on every send, validates only the first time.
        """
        if self._smtp_kwargs is None:
            # Links in the emails are built from it
            if not self.settings.domain_name:
                raise ValueError("Email configuration incomplete. Required: DOMAIN_NAME")
            self._smtp_kwargs = smtp_send_kwargs(self.settings)
        return self._smtp_kwargs

    async def send_email(
        self,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
    ) -> bool:
        """
        Send email via SMTP.

        Args:
            to_email: Recipient email address
            subject: Email subject line
            body_text: Email body (plain text)
            body_html: Email body (HTML, optional)

        Returns:
            True when the email left. False when a development server
            blocked the address, so nothing was sent. Every send_* method
            below passes this on.

        Raises:
            aiosmtplib.SMTPException: If email sending fails
            ValueError: If email configuration is incomplete
        """
        smtp_kwargs = self._validate_config()

        # Every send_* method below funnels through here, so one check covers
        # verification, password reset, invitations and role changes. These
        # need a human to click something, unlike the queued notifications, but
        # on a dev server holding restored production data that human is
        # clicking at a real person.
        allowed, reason = email_allowed(to_email)
        if not allowed:
            logger.warning(
                "Blocked email on a development server",
                to_email=to_email,
                subject=subject,
                reason=reason,
            )
            return False

        logger.info(
            "Attempting to send email",
            to_email=to_email,
            subject=subject,
            mail_server=self.settings.mail_server,
            mail_port=self.settings.mail_port,
            has_html=body_html is not None,
        )

        try:
            if body_html:
                # Multipart message with HTML and text alternatives
                message = MIMEMultipart("alternative")
                message["From"] = self.settings.mail_from
                message["To"] = to_email
                message["Subject"] = subject

                # Attach plain text first (fallback)
                part_text = MIMEText(body_text, "plain", "utf-8")
                message.attach(part_text)

                # Attach HTML (preferred)
                part_html = MIMEText(body_html, "html", "utf-8")
                message.attach(part_html)
            else:
                # Plain text only
                message = EmailMessage()
                message["From"] = self.settings.mail_from
                message["To"] = to_email
                message["Subject"] = subject
                message.set_content(body_text)

            stamp_headers(message, self.settings.mail_from)
            await aiosmtplib.send(message, **smtp_kwargs)

            logger.info(
                "Email sent successfully",
                to_email=to_email,
                subject=subject,
            )
            return True

        except Exception as e:
            logger.error(
                "Failed to send email",
                to_email=to_email,
                subject=subject,
                error=str(e),
                error_type=type(e).__name__,
                exc_info=True,
            )
            raise

    async def send_verification_email(
        self,
        email: str,
        token: str,
        language: str,
    ) -> bool:
        """
        Send email verification link.

        Args:
            email: User's email address
            token: Verification token

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        verification_url = self.settings.app_url(f"/verify-email?token={token}")

        html_content, text_content = render_email(
            "email_verification.html",
            language=language,
            verification_url=verification_url,
            expiry_hours=24,
        )

        _ = translations(language).gettext
        subject = "AddaxAI Connect - " + _("Verify your email")
        return await self.send_email(email, subject, text_content, html_content)

    async def send_password_reset_email(
        self,
        email: str,
        token: str,
        language: str,
        viewer: bool = False,
    ) -> bool:
        """
        Send password reset link.

        Args:
            email: User's email address
            token: Password reset token
            viewer: True for an account that is only a project viewer

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        logger.info(
            "Preparing password reset email",
            email=email,
            token_length=len(token) if token else 0,
        )

        reset_url = self._url(f"/reset-password?token={token}", viewer)

        html_content, text_content = render_email(
            "password_reset.html",
            language=language,
            reset_url=reset_url,
            expiry_hours=1,
        )

        _ = translations(language).gettext
        subject = "AddaxAI Connect - " + _("Password reset")
        return await self.send_email(email, subject, text_content, html_content)

        logger.info(
            "Password reset email sent",
            email=email,
        )

    async def send_invitation_email(
        self,
        email: str,
        token: str,
        project_name: str,
        role: str,
        inviter_name: str,
        inviter_email: str,
        language: str,
        restricted_site_names: Optional[List[str]] = None,
    ) -> bool:
        """
        Send project invitation email with secure token.

        Args:
            email: Invited user's email address
            token: Secure invitation token (URL-safe)
            project_name: Name of the project they're invited to
            role: Role they're assigned (e.g., 'project-admin', 'project-viewer')
            inviter_name: Name of the person who sent the invitation
            inviter_email: Email of the person who sent the invitation
            restricted_site_names: Site names a restricted viewer is limited
                to, or None when they can see the whole project

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        logger.info(
            "Preparing invitation email",
            email=email,
            project_name=project_name,
            role=role,
            token_length=len(token)
        )

        _ = translations(language).gettext

        # Registration link with secure token
        registration_url = self._url(f"/register?token={token}", role == VIEWER)

        html_content, text_content = render_email(
            "project_invitation.html",
            language=language,
            project_name=project_name,
            role=_(ROLE_NAMES[role]),
            inviter_email=inviter_email,
            registration_url=registration_url,
            expiry_days=INVITATION_DAYS,
            restricted_site_names=restricted_site_names,
        )

        subject = _("You've been invited to join %(project)s on AddaxAI Connect") % {"project": project_name}
        return await self.send_email(email, subject, text_content, html_content)

        logger.info(
            "Invitation email sent",
            email=email,
            project_name=project_name,
        )

    async def send_project_assignment_email(
        self,
        email: str,
        project_name: str,
        role: str,
        inviter_name: str,
        inviter_email: str,
        language: str,
        restricted_site_names: Optional[List[str]] = None,
    ) -> bool:
        """
        Send project assignment notification to existing user.

        Args:
            email: User's email address
            project_name: Name of the project they've been added to
            role: Role they're assigned (e.g., 'project-admin', 'project-viewer')
            inviter_name: Name of the person who added them
            inviter_email: Email of the person who added them
            restricted_site_names: Site names a restricted viewer is limited
                to, or None when they can see the whole project

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        logger.info(
            "Preparing project assignment email",
            email=email,
            project_name=project_name,
            role=role,
        )

        _ = translations(language).gettext

        # Login link
        login_url = self._url("/login", role == VIEWER)

        html_content, text_content = render_email(
            "project_assignment.html",
            language=language,
            project_name=project_name,
            role=_(ROLE_NAMES[role]),
            inviter_email=inviter_email,
            login_url=login_url,
            restricted_site_names=restricted_site_names,
        )

        subject = _("You've been added to %(project)s on AddaxAI Connect") % {"project": project_name}
        return await self.send_email(email, subject, text_content, html_content)

        logger.info(
            "Project assignment email sent",
            email=email,
            project_name=project_name,
        )

    async def send_server_admin_promotion_email(
        self,
        email: str,
        promoter_email: str,
        language: str,
    ) -> bool:
        """
        Send server admin promotion notification to existing user.

        Args:
            email: User's email address
            promoter_email: Email of the admin who granted server admin status

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        logger.info(
            "Preparing server admin promotion email",
            email=email,
        )

        # Login link
        login_url = self.settings.app_url("/login")

        html_content, text_content = render_email(
            "server_admin_promotion.html",
            language=language,
            promoter_email=promoter_email,
            login_url=login_url,
        )

        _ = translations(language).gettext
        subject = _("You've been promoted to server admin on AddaxAI Connect")
        return await self.send_email(email, subject, text_content, html_content)

        logger.info(
            "Server admin promotion email sent",
            email=email,
        )

    async def send_two_factor_notice_email(self, email: str, event: str, language: str) -> bool:
        """
        Tell a user that the two-factor login of their account changed.

        Sent on every change, so a change the user did not make gets noticed.

        Args:
            email: User's email address
            event: A key of TWO_FACTOR_NOTICES (enabled, disabled or reset)

        Raises:
            KeyError: If the event is not known
            aiosmtplib.SMTPException: If email sending fails
        """
        _ = translations(language).gettext
        subject, heading, message = (_(text) for text in TWO_FACTOR_NOTICES[event])

        html_content, text_content = render_email(
            "two_factor_notice.html",
            language=language,
            heading=heading,
            message=message,
            login_url=self.settings.app_url("/login"),
        )

        return await self.send_email(email, subject, text_content, html_content)

        logger.info("Two-factor notice email sent", email=email, two_factor_event=event)

    async def send_server_admin_invitation_email(
        self,
        email: str,
        token: str,
        inviter_email: str,
        language: str,
    ) -> bool:
        """
        Send server admin invitation email with secure token.

        Args:
            email: Invited user's email address
            token: Secure invitation token (URL-safe)
            inviter_email: Email of the admin who sent the invitation

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        logger.info(
            "Preparing server admin invitation email",
            email=email,
            token_length=len(token)
        )

        # Registration link with secure token
        registration_url = self.settings.app_url(f"/register?token={token}")

        html_content, text_content = render_email(
            "server_admin_invitation.html",
            language=language,
            inviter_email=inviter_email,
            registration_url=registration_url,
            expiry_days=INVITATION_DAYS,
        )

        _ = translations(language).gettext
        subject = _("You've been invited as server admin on AddaxAI Connect")
        return await self.send_email(email, subject, text_content, html_content)

        logger.info(
            "Server admin invitation email sent",
            email=email,
        )

    async def send_project_role_change_email(
        self,
        email: str,
        project_name: str,
        old_role: str,
        new_role: str,
        changer_email: str,
        language: str,
    ) -> bool:
        """
        Send project role change notification to user.

        Args:
            email: User's email address
            project_name: Name of the project
            old_role: Previous role (e.g., 'project-viewer')
            new_role: New role (e.g., 'project-admin')
            changer_email: Email of the admin who changed the role

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        logger.info(
            "Preparing role change email",
            email=email,
            project_name=project_name,
            old_role=old_role,
            new_role=new_role,
        )

        _ = translations(language).gettext

        # Login link
        login_url = self._url("/login", new_role == VIEWER)

        html_content, text_content = render_email(
            "project_role_change.html",
            language=language,
            project_name=project_name,
            old_role=_(ROLE_NAMES[old_role]),
            new_role=_(ROLE_NAMES[new_role]),
            changer_email=changer_email,
            login_url=login_url,
        )

        subject = _("Your role in %(project)s has been updated") % {"project": project_name}
        return await self.send_email(email, subject, text_content, html_content)

        logger.info(
            "Role change email sent",
            email=email,
            project_name=project_name,
        )

    async def send_service_tasks_email(
        self,
        email: str,
        project_id: int,
        context: dict,
        language: str,
    ) -> bool:
        """
        Send one email listing the service tasks just assigned to a user.

        Args:
            email: Assignee's email address
            project_id: Project the tasks belong to, for the page link
            context: Template values built by routers.service.task_email_context

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        service_url = self.settings.app_url(f"/projects/{project_id}/service")
        html_content, text_content = render_email(
            "service_tasks_assigned.html", language=language, service_url=service_url, **context
        )
        _ = translations(language).gettext
        subject = _("Service tasks for you in %(project)s") % {"project": context["project_name"]}
        return await self.send_email(email, subject, text_content, html_content)
        logger.info("Service tasks email sent", email=email, project_id=project_id)

    async def send_labels_removed_email(
        self,
        email: str,
        project_id: int,
        project_name: str,
        labels: List[str],
        rules_updated: int,
        rules_deleted: int,
        language: str,
    ) -> bool:
        """
        Tell a user that labels left a project and what that did to their
        own detection rules and species reports.

        Args:
            email: The rule owner's email address
            project_id: Project whose labels changed, for the page link
            project_name: Its name
            labels: The labels that are gone and that this user's rules used
            rules_updated: Their rules that lost a label and kept others
            rules_deleted: Their rules that had no label left

        Raises:
            aiosmtplib.SMTPException: If email sending fails
        """
        html_content, text_content = render_email(
            "labels_removed.html",
            language=language,
            project_name=project_name,
            labels=labels,
            rules_updated=rules_updated,
            rules_deleted=rules_deleted,
            notifications_url=self.settings.app_url(f"/projects/{project_id}/notifications"),
        )
        _ = translations(language).gettext
        subject = _("Species labels changed in %(project)s") % {"project": project_name}
        return await self.send_email(email, subject, text_content, html_content)
        logger.info("Labels removed email sent", email=email, project_id=project_id)


# Singleton instance
_email_sender: Optional[EmailSender] = None


def get_email_sender() -> EmailSender:
    """
    Get email sender singleton instance.

    Returns:
        EmailSender instance

    Raises:
        ValueError: If email configuration is incomplete
    """
    global _email_sender
    if _email_sender is None:
        _email_sender = EmailSender()
    return _email_sender


async def send_best_effort(
    send: Callable[[EmailSender], Awaitable[bool]],
    what: str,
    **log_context: Any,
) -> bool:
    """Send one email that the change around it does not depend on.

    For an email about something that is committed already (an invitation, a
    membership, a role). A mail problem must not fail that request, so it is
    logged here and the caller gets False, to tell the user that no email
    left. False too when a development server blocked the address.

    Args:
        send: Gets the sender and calls one of its send_* methods
        what: The email in a few words, for the log line
        log_context: Extra fields for the log line
    """
    try:
        return await send(get_email_sender())
    except Exception as e:
        logger.error(f"Failed to send {what} email", error=str(e), exc_info=True, **log_context)
        return False
