"""Build and send customer invoices and inventory alerts over SMTP."""

import os
import smtplib
from html import escape
from email.mime.text import MIMEText

def _smtp_settings():
    """Read the SMTP connection and sender settings from the environment."""
    return (
        os.getenv("SMTP_SERVER", "smtp.gmail.com"),
        int(os.getenv("SMTP_PORT", "587")),
        os.getenv("SENDER_EMAIL", "your-email@gmail.com"),
        os.getenv("SENDER_PASSWORD", "your-app-password"),
    )


def send_invoice_email(recipient_email: str, customer_name: str, bill_number: str,
                       items: list, subtotal: float, total_gst: float, grand_total: float,
                       customer_id: str = "", gst_number: str = "", address: str = ""):
    """Send an HTML invoice containing customer, line-item, and tax totals."""
    smtp_server, smtp_port, sender_email, sender_password = _smtp_settings()

    subject = f"Invoice Receipt #{bill_number} - Stationery Mart"
    safe_name = escape(str(customer_name or "Customer"))
    safe_customer_id = escape(str(customer_id or "-"))
    safe_gst_number = escape(str(gst_number or "-"))
    safe_address = escape(str(address or "-"))

    # Escape user/catalog text before inserting it into HTML email markup.
    item_rows = []
    for index, item in enumerate(items, start=1):
        item_name = escape(str(item.get("item_name", "")))
        quantity = int(item["quantity"])
        unit_price = float(item["unit_price"])
        line_total = float(item["line_total"])
        item_rows.append(
            f"<tr><td>{index}</td><td><strong>{item_name}</strong></td>"
            f"<td>{quantity}</td><td>&#8377; {unit_price:.2f}</td>"
            f"<td><strong>&#8377; {line_total:.2f}</strong></td></tr>"
        )

    # Keep the receipt self-contained so mail clients can render it without assets.
    body = f"""<!doctype html>
<html><body style="margin:0;background:#101010;color:#f5f5f5;font-family:Arial,sans-serif;">
<div style="max-width:680px;margin:0 auto;padding:32px 28px;background:#101010;">
    <h1 style="margin:0 0 28px;color:#b9d1e8;font-size:28px;">INVOICE</h1>
    <table style="width:100%;border:1px solid #444;border-collapse:collapse;font-size:16px;line-height:1.7;">
        <tr><td style="border:1px solid #444;font-weight:bold;width:38%;padding:6px 10px;">Customer Name:</td><td style="border:1px solid #444;padding:6px 10px;">{safe_name}</td></tr>
        <tr><td style="border:1px solid #444;font-weight:bold;padding:6px 10px;">Customer ID:</td><td style="border:1px solid #444;padding:6px 10px;">{safe_customer_id}</td></tr>
        <tr><td style="border:1px solid #444;font-weight:bold;padding:6px 10px;">GST Number:</td><td style="border:1px solid #444;padding:6px 10px;">{safe_gst_number}</td></tr>
        <tr><td style="border:1px solid #444;font-weight:bold;padding:6px 10px;">Delivery Address:</td><td style="border:1px solid #444;padding:6px 10px;">{safe_address}</td></tr>
    </table>
    <h2 style="margin:42px 0 12px;color:#b9d1e8;font-size:24px;border-bottom:1px solid #444;padding-bottom:10px;">ORDERED ITEMS</h2>
    <table style="width:100%;border:1px solid #444;border-collapse:collapse;font-size:16px;">
        <thead><tr style="background:#2e4358;text-align:left;">
            <th style="border:1px solid #52677b;padding:14px 10px;">#</th><th style="border:1px solid #52677b;padding:14px 10px;">Item Description</th>
            <th style="border:1px solid #52677b;padding:14px 10px;">Qty</th><th style="border:1px solid #52677b;padding:14px 10px;">Unit Cost</th><th style="border:1px solid #52677b;padding:14px 10px;">Total</th>
        </tr></thead>
        <tbody>{''.join(item_rows)}</tbody>
    </table>
    <table style="width:100%;max-width:520px;margin:38px 0 0 auto;border-top:2px solid #666;border-collapse:collapse;font-size:18px;">
        <tr><td style="border-bottom:1px solid #444;padding:8px;text-align:right;">Subtotal:</td><td style="border-bottom:1px solid #444;padding:8px;text-align:right;">&#8377; {subtotal:.2f}</td></tr>
        <tr><td style="border-bottom:1px solid #444;padding:8px;text-align:right;">GST Tax:</td><td style="border-bottom:1px solid #444;padding:8px;text-align:right;">&#8377; {total_gst:.2f}</td></tr>
        <tr><td style="padding:12px 8px;text-align:right;color:#00a343;font-size:22px;font-weight:bold;">Grand Total:</td><td style="padding:12px 8px;text-align:right;color:#00a343;font-size:22px;font-weight:bold;">&#8377; {grand_total:.2f}</td></tr>
    </table>
    <p style="margin-top:34px;color:#aaa;">Thank you for your business.</p>
</div></body></html>"""

    msg = MIMEText(body, 'html')
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = subject

    try:
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, recipient_email, msg.as_string())
        server.quit()
        print(f"Invoice email sent successfully to {recipient_email}")
        return True
    except Exception as e:
        print(f"Failed to send email: {e}")
        return False


def send_low_stock_email(recipient_email: str, items: list):
    """Notify the configured owner when inventory reaches the low-stock limit."""
    smtp_server, smtp_port, sender_email, sender_password = _smtp_settings()
    item_rows = "".join(
        f"<tr><td style=\"padding:8px;border:1px solid #ccc;\">{escape(str(item['item_name']))}</td>"
        f"<td style=\"padding:8px;border:1px solid #ccc;\">{int(item['remaining_quantity'])}</td>"
        f"<td style=\"padding:8px;border:1px solid #ccc;\">"
        f"{'FINISHED' if int(item['remaining_quantity']) == 0 else 'LOW STOCK'}</td></tr>"
        for item in items
    )
    body = f"""<!doctype html>
<html><body style="font-family:Arial,sans-serif;color:#222;">
<h2>Inventory Stock Alert</h2>
<p>The following godown item(s) are at or below the low-stock threshold:</p>
<table style="border-collapse:collapse;">
    <thead><tr><th style="padding:8px;border:1px solid #ccc;text-align:left;">Item</th>
    <th style="padding:8px;border:1px solid #ccc;text-align:left;">Remaining Quantity</th>
    <th style="padding:8px;border:1px solid #ccc;text-align:left;">Status</th></tr></thead>
    <tbody>{item_rows}</tbody>
</table>
</body></html>"""

    msg = MIMEText(body, "html")
    msg["From"] = sender_email
    msg["To"] = recipient_email
    msg["Subject"] = "Inventory Stock Alert - Low or Finished Items"

    try:
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, recipient_email, msg.as_string())
        server.quit()
        print(f"Low-stock email sent successfully to {recipient_email}")
        return True
    except Exception as e:
        print(f"Failed to send low-stock email: {e}")
        return False