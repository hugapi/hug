# Existing script · task cards

Work locally with the supplied `file.py`, an installed copy of Hug,
ordinary editor completion and local help. Use fictional values. Show
each result when ready. You may stop at any time.

---

## S1 · Try a colleague's script

A colleague has given you a working shipping calculation. Without
editing it, use Hug to get a quote for a 10 kg parcel from the command
line and in a browser. Show domestic and international prices in both.
Use the keyboard to complete a quote. You can start with `hug --help`.

---

## S2 · Make a small site

Keep the original script unchanged. Give the office a local site with
a **Quote** page at `/` and a **Packing guide** at `/packing`. Link the
two in both directions. The first page should use the existing
calculation with a **Calculate shipping** button. The second should
remind people to include the box when weighing a parcel.

Show “Weekday pickup closes at 4 pm.” once on each page. Keep the
wording in one place so a future change reaches both pages. Show how
you would run the site without a visual editor.

---

## S3 · Change the pickup time

Before editing, point out which screens and prices will change and why.
Move the weekday cutoff to 5 pm. Show the change on both pages, check
an old price, then show the source change.

---

## S4 · Offer express delivery

Now you may edit the calculation. Keep standard delivery as the default.
Add express for a flat 8 extra. Only standard and express are valid.
Show both options on the site and the command line. Try an unsupported
speed, recover and show the international express quote for 10 kg.
Show that the old domestic command still works. Check the pickup notice.

---

## S5 · Recover the site

A teammate edited the calculation. The site stopped working. Find the
problem and explain what you think happened before editing. Restore the
site without losing express delivery or the new pickup time. Verify an
international express quote and an unchanged price.
