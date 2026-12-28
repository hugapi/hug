# Link to another page

Use a page link for an action such as **Return a tool** that belongs
beside the checkout instructions. Use [site navigation](site.md) when
you want the same entry points across pages.

## Try a guarded destination

Copy this example into a new `file.py` with the [paired development
installation](../tools/README.md) active. The example deliberately denies
every request to the staff area. Keep it on loopback.

```python
import hug


def identify(request) -> str:
    raise PermissionError


@hug.page("/staff", provide={"_actor": identify})
def staff(*, _actor):
    return hug.text("Team desk")


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
    )
```

1. Run `hug design --web file.py` and choose **home**. Open the whole file
   so the destination is available. Select the heading and choose
   **Insert component** → **Page link**.
2. Enter **Staff desk** for **Link text**. Under **Destination page**,
   choose **staff · /staff · Guarded**. Everyone viewing the library
   will see this address and label. If either is sensitive, cancel.
3. Choose **Review insertion**. Check the route and provider warning.
   The only component added should be `hug.link("Staff desk", "/staff")`.
   Acknowledge the review and choose **Save page change**.
4. Select the link in Design. Use **Edit page link** to change the
   label to **Staff only**. Review and save. Reopen the file and
   confirm the label. Preview cannot follow the link or contact the app.
5. Choose [Review separate sign-in](run.md#test-a-protected-link) and
   check the provider before launching the destination. Expect denial.
   To test the semantic website separately, use `hug web --html file.py`.
   Use Tab to reach **Staff only** and Enter to follow it. Expect HTTP 403.
   The link reveals the address and the destination checks the request.

## Add a link while drafting another page

Choose **Manage page** → **Add page to this file**. Create the draft.
In the component palette, search for an existing page by name or path.
Add its link, then check the text and destination in Properties before
reviewing the whole page. The destination needs to exist already in
this Python module. A new standalone module starts without destinations.

Only verified, fixed page routes are available. External URLs, API
handlers, paths that need a resource identifier and unknown providers
stay outside the picker. Update incoming links before moving or removing
a destination. If a provider changes after review, reopen and check
the new source before trying again.

[Browser exercise](../tests/test_editor.py) ·
[Restricted selection and stale source checks](../tests/test_insert_runtime.py)
