"""CSV export."""
import csv
import io


def to_csv(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["Date", "Type", "Category", "Amount", "Note"])
    for row in rows:
        note = row["note"]
        if note[:1] in ("=", "+", "-", "@"):  # stop spreadsheets running notes as formulas
            note = "'" + note
        amount = f"{row['amount_paise'] // 100}.{row['amount_paise'] % 100:02d}"
        writer.writerow([row["date"], row["type"], row["category"], amount, note])
    return "\ufeff" + out.getvalue()  # the BOM lets Excel read the file as UTF-8
