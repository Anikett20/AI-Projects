from fpdf import FPDF
from engine import ingest

# One line per physical page. Fictional Northwind Works, edition 1.
manuals = {
    "Travel.pdf": """Domestic hotel reimbursement is capped at 140 dollars per night. Attach the itemized invoice.
International hotel reimbursement is capped at 220 dollars per night. Currency conversions use the booking date.
Mileage allowance pays 48 cents per mile. Record the origin and destination.
Meal receipts must be filed within 12 days after travel. Late claims require finance approval.
Rail bookings require standard class. Reserve through the travel desk.
Airport parking costs are limited to 25 dollars daily. Valet services are excluded.""",
    "People.txt": """Annual leave grants 21 days per year. Unused time expires in March.
Parental leave covers 16 weeks on full pay. Notify People Operations before departure.
Volunteer leave allows two days each year. Select a registered charity.
Remote work permits three days weekly. Team leads coordinate attendance.
Learning budget provides 850 dollars annually. Courses require manager approval.
Probation review occurs after 90 days. Supervisors record the outcome.""",
    "Operations.pdf": """Incident escalation starts within 15 minutes for priority one. Contact the duty officer.
Database backups run every six hours. Jobs report failures to operations.
Backup retention lasts 35 days. Copies use separate storage.
Access reviews occur quarterly. Application owners certify entitlements.
Visitor badges expire at 18:00 on arrival day. Reception collects all passes.
Laptop replacement follows a four year cycle. Return old equipment to IT.""",
    "Purchasing.txt": """Vendor onboarding requires a signed compliance form. Procurement verifies company details.
Purchase orders above 5000 dollars need director approval. Split orders are prohibited.
Invoice settlement takes 30 calendar days. Disputes suspend payment.
Supplier assessment repeats annually. Quality leads own the checklist.
Contract renewal requires 60 days of notice. Legal reviews amended terms.
Office supplies ship every Friday. Submit requests through the catalog.""",
    "Facilities.pdf": """Fire drills occur twice yearly. Wardens verify attendance.
Bike storage opens at 06:00 daily. Bring a personal lock.
Meeting rooms have a two hour booking limit. Release unused slots.
Cafeteria lunch service ends at 14:30. The kiosk remains open.
Building maintenance runs on Sunday mornings. Elevators may be unavailable.
Lost property stays at reception for 28 days. Bring identification for collection.""",
}


def content(name):
    pages = manuals[name].splitlines()
    if name.endswith(".txt"):
        return "\f".join(pages).encode()
    pdf = FPDF()
    for p in pages:
        pdf.add_page()
        pdf.set_font("Helvetica", size=14)
        pdf.multi_cell(0, 9, p)
    return bytes(pdf.output())


def seed(db):
    for name in manuals:
        if not db.execute(
            "select 1 from passages where owner='*' and name=?", (name,)
        ).fetchone():
            ingest(db, "*", name, content(name))
