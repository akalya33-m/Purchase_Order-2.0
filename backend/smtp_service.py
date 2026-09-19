import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

def send_invoice_email(recipient_email: str, customer_name: str, bill_number: str, grand_total: float):
    smtp_server = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    sender_email = os.getenv("SENDER_EMAIL", "your-email@gmail.com")
    sender_password = os.getenv("SENDER_PASSWORD", "your-app-password")

    subject = f"Invoice Receipt #{bill_number} - Stationery Mart"
    body = f"""
    Hello {customer_name},

    Thank you for your business! Your order has been finalized and recorded.

    Invoice Number: {bill_number}
    Total Paid: INR {grand_total:.2f}

    Regards,
    Stationery Inventory Team
    """

    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, recipient_email, msg.as_string())
        server.quit()
        print(f"Invoice email sent successfully to {recipient_email}")
    except Exception as e:
        print(f"Failed to send email: {e}")