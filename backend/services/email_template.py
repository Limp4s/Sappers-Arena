"""Branded transactional verification email with conservative client fallbacks.

The OTP is actual selectable text, never an image, URL, tracking parameter or
subject. Inline styles provide the base appearance; optional movement comes
from CSS (clients may ignore it). The decorative image URL is fixed and contains
no recipient-specific data.
"""
import re
from html import escape
from string import Template

BRAND_IMAGE = "https://sappers-arena.onrender.com/email/sappers-signal.gif"
MESSAGES = {
    "register": ("Confirm your registration", "Welcome to Sappers Arena. Enter the code below to finish creating your account."),
    "bind": ("Confirm your email", "Enter the code below to connect this email address to your Sappers Arena account."),
    "reset": ("Reset your password", "Use the code below to reset your Sappers Arena password."),
    "change_password": ("Confirm your password change", "Enter the code below to confirm that you want to change your Sappers Arena password."),
}

HTML = Template("""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Sappers Arena &ndash; $title</title>
  <style>
    @keyframes sa-digit-drop {
      0% { opacity: 0; transform: translateY(-12px); }
      75% { opacity: 1; transform: translateY(2px); }
      100% { opacity: 1; transform: translateY(0); }
    }
    @keyframes sa-card-arrive {
      from { transform: translateY(5px); }
      to { transform: translateY(0); }
    }
    @media (prefers-reduced-motion: reduce) {
      .sa-digit, .sa-card { animation: none !important; }
    }
  </style>
</head>
<body bgcolor="#090d12" style="margin:0;padding:0;background-color:#090d12;color:#e5edf5;font-family:Arial,Helvetica,sans-serif;-webkit-text-size-adjust:100%;">
  <table role="presentation" width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="#090d12" style="background-color:#090d12;">
    <tr>
      <td align="center" style="padding:28px 12px;">
        <!--[if mso]><table role="presentation" width="520" border="0" cellspacing="0" cellpadding="0"><tr><td><![endif]-->
        <table class="sa-card" role="presentation" width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="#111925"
          style="width:100%;max-width:520px;background-color:#111925;border:1px solid #283545;border-top:3px solid #52d8e9;border-radius:16px;animation:sa-card-arrive .45s ease-out;">
          <tr>
            <td align="center" style="padding:28px 22px 10px;">
              <img src="$image" width="96" height="96" alt="Sappers Arena logo" border="0"
                style="display:block;width:96px;height:96px;border-radius:12px;background-color:#000000;margin:0 auto;">
              <p style="font-size:11px;font-weight:bold;letter-spacing:3px;color:#72dbe9;margin:17px 0 0;">SAPPERS ARENA</p>
              <p style="font-size:10px;letter-spacing:1px;color:#a6b0bd;margin:8px 0 0;">ACCOUNT SECURITY</p>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:14px 22px 0;">
              <h1 style="font-size:25px;line-height:1.28;font-weight:700;color:#f2f5f8;margin:0 0 14px;">$title</h1>
              <p style="font-size:15px;line-height:1.65;color:#c5cfdb;margin:0 0 22px;">$intro</p>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:0 22px;">
              <table role="presentation" width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="#0b121a" style="background-color:#0b121a;border:1px solid #36515b;border-radius:12px;">
                <tr><td align="center" style="padding:19px 6px 21px;">
                  <p style="font-size:10px;letter-spacing:2px;color:#96aabc;margin:0 0 10px;">YOUR CONFIRMATION CODE</p>
                  <div style="font-family:Consolas,'Courier New',monospace;font-size:36px;font-weight:bold;line-height:1.25;color:#77e4f0;white-space:nowrap;letter-spacing:3px;">$digits</div>
                  <p style="font-size:12px;color:#e4c66e;margin:13px 0 0;">Valid for 10 minutes</p>
                </td></tr>
              </table>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:21px 22px 27px;">
              <p style="margin:0;font-size:13px;line-height:1.6;color:#c5cfdb;">Never share this code with anyone. If you did not request it, you can safely ignore this message.</p>
              <p style="margin:19px 0 0;padding-top:16px;border-top:1px solid #283545;font-size:11px;line-height:1.5;color:#92a0b0;">Sappers Arena &bull; Automated security message</p>
            </td>
          </tr>
        </table>
        <!--[if mso]></td></tr></table><![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>
""")

def render_verification_email(code: str, purpose: str) -> tuple[str, str]:
    if not isinstance(code, str) or re.fullmatch(r"[0-9]{6}", code) is None:
        raise ValueError("Invalid confirmation code")
    title, intro = MESSAGES[purpose]
    # No opacity/visibility declarations in the base inline styles: Gmail and
    # other sanitizers that remove animation still show every digit immediately.
    digits = "".join(
        f'<span class="sa-digit" style="display:inline-block;animation:sa-digit-drop 0.42s ease-out {index * 0.085:.3f}s both;">{digit}</span>'
        for index, digit in enumerate(code)
    )
    return f"Sappers Arena - {title}", HTML.substitute(
        title=escape(title), intro=escape(intro), digits=digits, image=BRAND_IMAGE,
    )
