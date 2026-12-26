# Correct a form from the keyboard

Try the [message board](2.-message-board.md) with empty fields, then
correct both entries. Both interfaces check the fields before saving.

## Desktop

Run `hug ui board.py` with `hug[native]` installed.

1. From **Email**, press Tab twice to reach **Create Post**. Press Space.
   Focus returns to **Email**. Each field has its own correction.
2. Type `ada@example.org`, press Tab and enter a message in **Text**.
   Tab to **Create Post** and press Space again.
3. Look for **Saved.** and your message in the table. The board keeps
   your email and returns focus to the cleared **Text** field. Tab twice
   to reach the table. Use the arrow keys to read cells.

## Browser

Run `hug ui --web board.py` with the base package or `hug[native]`.
Leave **Email** and **Text** blank, Tab to **Create Post** and press Enter.

1. Focus moves to **Check your submission**. Tab to an error link and
   press Enter to reach its field.
2. Enter an address and a message, then submit again. Each field has a
   visible label. A field with a server error also has a description
   connected to that error.
3. After a successful save the board keeps the email, clears the message
   and returns focus to Text. The board requests this behavior with
   `clear_on_success` and `focus_on_success`. The status itself stays
   out of the tab order.

## Required and invalid fields

A new blank message is required. It has no validation error yet. Hug
communicates this with a visible label and `aria-required="true"`.
The forms use `novalidate` and the server checks submissions even with
scripts disabled. Hug sets `aria-invalid="true"` when a field has an
error and associates the correction with the control. Clearing the
message after a successful save restores its untouched state.

Custom styles can select `[aria-required="true"]` for these controls
and `[aria-invalid="true"]` for errors. Browser constraint selectors
such as `:invalid` can match before an error should be shown.

## While a submission is pending

On enhanced component pages you can move to another form while you wait.
If the first form comes back with errors, the page updates a polite status
with the action name and leaves focus where you moved it.

If the connection drops before Hug can confirm the submission, the form
keeps your draft. If you're still in that form, focus moves to the failure
message. Shift+Tab returns to the preceding control. **Check whether the
write succeeded before trying again.** Losing the response doesn't tell
you whether the server saved the change.

## Without JavaScript

Error links use ordinary fragment destinations. This also applies to the
standalone form from `hug ui --web`. In Playwright's Linux WebKit 27.2, activating
such a link can focus an input without placing a working text caret.
You can also Tab past the links to the fields. For the
[shipping calculator](1.-first-steps.md), press Tab twice from
**Check your submission** to reach an empty Weight and start typing.

If you already followed a link and cannot type, press Shift+Tab and
then Tab to re-enter the field.
Use the arrow keys to move the caret. To replace the entire value,
press Control+A or Command+A in the field before typing.
With scripts enabled, both standalone forms and composed pages focus the
field directly for unmodified clicks and Enter. Modified clicks still
follow the ordinary link.

## When access changes

If a full page request loses permission, the browser shows **Access
required**. Check the account or ask the site owner for access. Tab to
**Open this page again** and press Enter. This requests the same page
without resubmitting the form. The refusal page contains no draft, rows
or account details.

A refusal can occur while reading results after a save. Check the outcome
before submitting again. With enhanced forms the message appears in place
and the local draft can still be copied.

## Manual checks

Repeat the board flow on desktop and in a browser with a keyboard and
a screen reader. Check the label
and correction when entering an invalid field, a single success announcement
after saving, and uninterrupted typing when the table updates. Try 200%
zoom, forced colors and styles disabled. Check that a wide table scrolls
inside its own region. Automated focus and markup checks cannot confirm
what a screen reader actually announces.
