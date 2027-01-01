"""Write the made-up samples. Every person, place, FIR and number here is invented."""
import csv, pathlib
OUT = pathlib.Path(__file__).resolve().parent.parent / "samples"
H = "name father_name prisoner_id prison court fir_number police_station district state sections arrest_date remand_date chargesheet_filed chargesheet_date prior_conviction other_cases accused_delay_days bail_granted_date".split()
J, D = "Example Nagar District Jail", ("Example Nagar", "Example State")
R = [  # as at 1 January 2027
 ("Asha Testwal", "Mohan Testwal", "379 IPC", "04/03/2023", "05/03/2023", "yes", "20/04/2023", "no", "yes", "0", ""),
 ("Bilal Namuna", "Karim Namuna", "303(2) BNS", "10/10/2025", "11/10/2025", "yes", "01/12/2025", "no", "no", "0", ""),
 ("Chitra Udaharan", "Ram Udaharan", "420 IPC", "15/02/2023", "16/02/2023", "yes", "02/04/2023", "yes", "no", "45", ""),
 ("Deepak Kalpanik", "Hari Kalpanik", "457, 380 IPC", "12/01/2022", "13/01/2022", "yes", "03/03/2022", "no", "no", "0", ""),
 ("Esther Sampleson", "John Sampleson", "318(4) BNS", "20/10/2026", "21/10/2026", "no", "", "no", "no", "0", ""),
 ("Farid Misaal", "Salim Misaal", "115(2), 351(2) BNS", "05/12/2026", "06/12/2026", "no", "", "no", "no", "0", ""),
 ("Gita Dummyrao", "Shiv Dummyrao", "302 IPC", "01/06/2021", "02/06/2021", "yes", "20/08/2021", "no", "no", "0", ""),
 ("Harish Nakli", "Om Nakli", "60 Example State Excise Act", "09/09/2025", "10/09/2025", "yes", "01/11/2025", "no", "no", "0", ""),
 ("Imran Placeholder", "Anwar Placeholder", "411 IPC", "31/11/2025", "", "yes", "10/01/2026", "no", "no", "", ""),
 ("Jaya Testkumari", "Bhim Testkumari", "380 IPC", "02/05/2024", "03/05/2024", "yes", "25/06/2024", "", "no", "0", ""),
 ("Kamal Farzi", "Dev Farzi", "305 BNS", "15/11/2024", "16/11/2024", "yes", "10/01/2025", "no", "no", "0", ""),
 ("Lata Exampleben", "Jivan Exampleben", "326 IPC", "11/03/2024", "12/03/2024", "yes", "25/05/2024", "no", "no", "0", "18/11/2026"),
 ("Manoj Trialpal", "Suresh Trialpal", "309(4) BNS", "01/08/2026", "02/08/2026", "yes", "20/09/2026", "no", "no", "0", ""),
 ("Nasreen Specimen", "Yusuf Specimen", "", "07/07/2024", "08/07/2024", "yes", "", "", "", "", ""),
]
SHEET = """FINAL REPORT (Form IF-5)      MADE-UP SAMPLE, NOT A REAL CASE
IN THE COURT OF CHIEF JUDICIAL MAGISTRATE, EXAMPLE NAGAR

1. District: Example Nagar    Police Station: Kalpanapur    Year: 2025
   FIR No.: 412/2025    Date of FIR: 08/08/2025
2. Final report / charge sheet No.: 377/2025
   Date of filing in court: 29/09/2025
3. Sections in FIR: 303(2), 331(4) BNS
4. Sections in final report: 303(2), 317(2) BNS
5. Name of investigating officer: Sub-Inspector V. Namuna
6. Name of complainant: Shri P. Udaharan, shopkeeper

7. Particulars of accused persons charge-sheeted

   (i) Name: Ravi Testwala
       Father's name: Gopal Testwala
       Date of arrest: 10/08/2025
       Date of first remand to judicial custody: 11/08/2025
       Previous convictions: Nil as per SCRB record
       Other cases pending: None found
       Status: in judicial custody, Example Nagar District Jail

   (ii) Name: Sunil Namunewala
       Father's name: Kishan Namunewala
       Date of arrest: 1?/08/2025 (digit smudged)
       Date of first remand to judicial custody: 20/08/2025
       Previous convictions: Convicted in FIR 51/2019, PS Kalpanapur, u/s 379 IPC
       Other cases pending: FIR 88/2024, PS Kalpanapur, under trial
       Status: in judicial custody, Example Nagar District Jail

8. Brief facts: On 08/08/2025 the complainant reported the theft of a mobile phone and
   Rs 14,500 from his shop counter on 07/08/2025. During investigation the phone was
   recovered at the instance of accused Ravi Testwala on 10/08/2025. Accused Sunil
   Namunewala was found in possession of Rs 6,000. Offence under section 331(4) BNS is
   not made out as the shop was open. Witness Mahesh Kalpanik was examined on 12/08/2025.
"""

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with open(OUT / "register.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(H)
        for i, r in enumerate(R):
            old = "IPC" in r[2]
            w.writerow([r[0], r[1], f"UT-{1001 + i}", J, "Chief Judicial Magistrate, Example Nagar", f"{101 + i}/{(r[3] or '2025')[-4:]}", "Kalpanapur", *D, *r[2:]])
        w.writerow(["Ravi Testwala", "Gopal Testwala", "UT-1099", J, "Chief Judicial Magistrate, Example Nagar", "412/2025", "Kalpanapur", *D, "303(2) BNS", "10/08/2025", "11/08/2025", "yes", "29/09/2025", "no", "no", "0", ""])
    (OUT / "chargesheet.txt").write_text(SHEET, encoding="utf-8")
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(OUT / "chargesheet.pdf"), pagesize=A4, invariant=1)
    t = c.beginText(45, 800)
    t.setFont("Courier", 8.5)
    t.textLines(SHEET)
    c.drawText(t)
    c.save()
    print("wrote", *sorted(p.name for p in OUT.iterdir()))
