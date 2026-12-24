"""CSV export."""
import csv
import io


def to_csv(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["Date", "Type", "Category", "Amount", "Note", "Person"])
    for row in rows:
        # The quote stops spreadsheets running a note as a formula.
        note, person = ("'" + text if text[:1] in ("=", "+", "-", "@") else text
                        for text in (row["note"], row["person"]))
        amount = f"{row['amount_paise'] // 100}.{row['amount_paise'] % 100:02d}"
        writer.writerow([row["date"], row["type"], row["category"], amount, note, person])
    return "\ufeff" + out.getvalue()  # the BOM lets Excel read the file as UTF-8
