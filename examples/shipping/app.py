from file import calculate_shipping

import hug

hug.site(
    navigation=[("Quote", "/"), ("Packing guide", "/packing")],
    accent="#245c90",
    font="serif-headings",
)


def pickup_note():
    return hug.text("Weekday pickup closes at 4 pm.")


@hug.page("/")
def quote():
    return hug.column(
        hug.heading("Shipping calculator"),
        hug.text("Enter the weight in kilograms, including the box."),
        hug.form(calculate_shipping, button="Calculate shipping"),
        pickup_note(),
    )


@hug.page("/packing")
def packing():
    return hug.column(
        hug.heading("Packing guide"),
        hug.text("Choose a sturdy box. Fill any gaps so the contents stay in place."),
        hug.text("Seal the box before weighing it. Round up to the nearest gram."),
        pickup_note(),
    )
