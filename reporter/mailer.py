"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Everything about email: packing CSV files into one or more messages, and sending them.

Packing: all CSV files go into ONE zip per report. If that zip is bigger than MAX_EMAIL_MB the files are grouped
over several zips / emails ("part 1 of 3"); a single CSV too big on its own is cut into row blocks that each keep
the header row, so nothing is ever dropped.
SMTP delivery is behind a small `Transport` class so the tests can replace it with a fake.
"""
import math
import os
import smtplib
import ssl
import zipfile
from email.message import EmailMessage

MB = 1024 * 1024


class SendError(Exception):
    pass


# ---- packing -------------------------------------------------------------------------------------

def _zip_files(files, dst):
    """files: list of (path, name inside the zip). Returns the zip's size in bytes."""
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path, name in files:
            z.write(path, name)
    return os.path.getsize(dst)


def _packed_size(path, workdir):
    tmp = os.path.join(workdir, "_size_probe.zip")
    try:
        return _zip_files([(path, os.path.basename(path))], tmp)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _split_csv(src, workdir, parts):
    """Cut a CSV into `parts` files of about equal row count; each keeps the header. Returns the new paths."""
    with open(src, encoding="utf-8", newline="") as f:
        header = f.readline()
        body = f.readlines()          # no cell holds a bare newline (values are plain text or JSON)
    per = max(1, math.ceil(len(body) / parts))
    base = os.path.splitext(os.path.basename(src))[0]
    out = []
    for i in range(0, len(body), per):
        path = os.path.join(workdir, f"{base}_part{i // per + 1}.csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(header)
            f.writelines(body[i:i + per])
        out.append(path)
    return out


def pack(csv_paths, workdir, max_email_mb, label):
    """Zip the CSV files for one report. Returns a list of emails; each email is a list holding ONE zip path.
      - everything fits in MAX_EMAIL_MB  -> one zip `<label>.zip` with all files
      - otherwise                        -> several zips `<label>_part1.zip` ..., each under the limit
        (whole files are grouped; one file that is too big alone is cut into row blocks, each keeping its header,
        so no row is ever dropped)."""
    limit = int(max_email_mb * MB)
    files = [(p, os.path.basename(p)) for p in csv_paths]
    single = os.path.join(workdir, f"{label}.zip")
    if _zip_files(files, single) <= limit:
        return [[single]]
    os.remove(single)

    pieces = []                                         # (path, size when zipped alone)
    for p in csv_paths:
        size = _packed_size(p, workdir)
        if size <= limit * 0.9:
            pieces.append((p, size))
            continue
        parts = max(2, math.ceil(size / (limit * 0.6)))   # headroom: row blocks do not compress evenly
        while True:
            cut = _split_csv(p, workdir, parts)
            sized = [(c, _packed_size(c, workdir)) for c in cut]
            if all(sz <= limit * 0.9 for _, sz in sized) or len(cut) <= 1 or parts > 4096:
                pieces.extend(sized)
                break
            for c, _ in sized:
                os.remove(c)
            parts *= 2

    bundles, current, used = [], [], 0
    for path, size in sorted(pieces, key=lambda t: -t[1]):      # biggest first, first-fit
        if current and used + size > limit * 0.9:
            bundles.append(current)
            current, used = [], 0
        current.append((path, os.path.basename(path)))
        used += size
    if current:
        bundles.append(current)
    emails = []
    for i, bundle in enumerate(bundles, 1):
        dst = os.path.join(workdir, f"{label}_part{i}.zip")
        _zip_files(bundle, dst)
        emails.append([dst])
    return emails


# ---- sending -------------------------------------------------------------------------------------

class Transport:
    """Real SMTP. Opens one connection per email, so a long run never hits an idle timeout."""

    def __init__(self, cfg):
        self.cfg = cfg

    def send(self, msg):
        c = self.cfg
        try:
            if c.smtp_security == "ssl":
                server = smtplib.SMTP_SSL(c.smtp_host, c.smtp_port, timeout=60, context=ssl.create_default_context())
            else:
                server = smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=60)
            with server:
                if c.smtp_security == "starttls":
                    server.starttls(context=ssl.create_default_context())
                if c.smtp_user:
                    server.login(c.smtp_user, c.smtp_pass)
                server.send_message(msg)
        except (smtplib.SMTPException, OSError) as e:
            # Only the exception type and text: never the config (it holds the password).
            raise SendError(f"{type(e).__name__}: {e}")


def build_message(cfg, subject, body, attachments, part=None):
    msg = EmailMessage()
    msg["From"] = cfg.email_from
    msg["To"] = ", ".join(cfg.recipients)
    msg["Subject"] = subject if not part or part[1] == 1 else f"{subject} (part {part[0]} of {part[1]})"
    if part and part[1] > 1:
        body = f"This is email {part[0]} of {part[1]} for this day; the data files are split over the emails.\n\n" + body
    msg.set_content(body)
    for path in attachments:
        with open(path, "rb") as f:
            data = f.read()
        if path.endswith(".zip"):
            msg.add_attachment(data, maintype="application", subtype="zip", filename=os.path.basename(path))
        else:
            msg.add_attachment(data, maintype="text", subtype="csv", filename=os.path.basename(path))
    return msg


def send_report(cfg, transport, subject, body, csv_paths, workdir, label="riverguard_report"):
    """Pack and send. Returns the number of emails sent. Raises SendError on the first failure; the caller then
    retries the whole day later (an email that already went out is sent again: a duplicate beats a lost day)."""
    emails = pack(csv_paths, workdir, cfg.max_email_mb, label)
    total = len(emails)
    for i, files in enumerate(emails, 1):
        transport.send(build_message(cfg, subject, body, files, (i, total)))
    return total


def send_text(cfg, transport, subject, body):
    """A short message with no attachments (failure alerts)."""
    transport.send(build_message(cfg, subject, body, []))
