# What survives the switch from WebBot to Hug

The [recording](screencast.md) shows a developer going back and forth between
a layout, a code editor and a browser. These source notes explain how the
tools supported that workflow. They come from reading the pinned files,
without loading the historical projects. See also the framework team's
[prior art review](https://github.com/hugapi/HOPE/blob/2cddfd3db087cd3232e805d48390c0f3b69cfc7b/all/Prior-Art.md).

## Select a field and find its explanation

[GuiBuilder's property controller](https://github.com/timothycrosley/GuiBuilder/blob/91d1807cefc2df188bc0102c04961ab493f9ddbf/GuiBuilder/GuiBuilder.py#L92-L155)
maps property types to text, integer, fractional and boolean Qt widgets.
[The inspector](https://github.com/timothycrosley/GuiBuilder/blob/91d1807cefc2df188bc0102c04961ab493f9ddbf/GuiBuilder/GuiBuilder.py#L819-L910)
looks up the selected element's published properties and help. The
[filters](https://github.com/timothycrosley/GuiBuilder/blob/91d1807cefc2df188bc0102c04961ab493f9ddbf/GuiBuilder/GuiBuilder.py#L321-L376)
let authors search the palette, property list and outline independently.
These are three separate questions. What can I add? What can I change?
Where did I put it?

The old controller starts a timer on input, converts numbers through an
integer on initialization and uses truthiness when persisting values.
Several states risk becoming indistinguishable. The new inspector should
label the control inferred from Python separately from its editable copy.
A missing hint, a false checkbox and a zero-valued number each need their
own representation. Review immediately after typing should include the
last keystroke, even when a preview request is pending.

[Tree serialization](https://github.com/timothycrosley/GuiBuilder/blob/91d1807cefc2df188bc0102c04961ab493f9ddbf/GuiBuilder/GuiBuilder.py#L418-L477)
and [preview selection](https://github.com/timothycrosley/GuiBuilder/blob/91d1807cefc2df188bc0102c04961ab493f9ddbf/GuiBuilder/GuiBuilder.py#L731-L817)
sync a text view, outline and HTML. Selection uses a traversal index communicated
through the document title. Rendering restores scroll, but failure replaces
the text with the last valid version. Retain the author's invalid draft
alongside a clearly stale preview. Attach selection to the parameter name
within its chosen function. Verify that Weight stays selected after moving
it below International, undoing and redoing. Never inject project event code
to implement selection.

## Give the layout a place for code

WebBot's [Page.wui](https://github.com/timothycrosley/WebBot/blob/81a1fcfa689c6884cb575165d02689dfb7f9804d/instant_templates/create_webbot_appengine/Page.wui)
names a `pageContents` region between header and footer.
[BasePage.py](https://github.com/timothycrosley/WebBot/blob/81a1fcfa689c6884cb575165d02689dfb7f9804d/instant_templates/create_webbot_appengine/BasePage.py)
replaces that region with the page's content control. A developer can work
on the surrounding page while someone else builds the content. DynamicForm's
[TemplateControl](https://github.com/timothycrosley/DynamicForm/blob/cb64b9cf0717592592c9f92d88faa694dbbd121d/DynamicForm/PageControls.py#L314-L366)
also maps named placements to registered controls.

For Hug, try a plain helper such as `journal_layout(content)` or the
existing [base template](../../examples/blog/templates/base.html). Show the
shared name, instance location and which other pages would change. Keep
unresolved content visible as a named region. Never evaluate a helper just
to fill a preview. A presentation-only edit cannot create a route or select
an arbitrary object by name.

## Keep a field together

WebBot bundled WebElements. Its
[BaseField](https://github.com/timothycrosley/WebBot/blob/81a1fcfa689c6884cb575165d02689dfb7f9804d/instant_templates/create_webbot_appengine/WebElements/Fields.py#L35-L96)
creates the label, input, actions and error region together.
[AutoField](https://github.com/timothycrosley/WebBot/blob/81a1fcfa689c6884cb575165d02689dfb7f9804d/instant_templates/create_webbot_appengine/WebElements/Fields.py#L256-L310)
accepts a child control for that structure. The
[factory](https://github.com/timothycrosley/WebBot/blob/81a1fcfa689c6884cb575165d02689dfb7f9804d/instant_templates/create_webbot_appengine/WebElements/Factory.py#L30-L104)
provides reusable registrations. This points to a better unit of movement
than a DOM node. Move the whole field, preserve its input name and keep
error associations intact. Change the board's message to a multiline
field and verify that a blank submission still produces the right error
and no write. Let Hug infer controls from the signature. The older
`AutoField` alone did not infer a function signature.

## Refresh the list without losing the next draft

DynamicForm's [request handler](https://github.com/timothycrosley/DynamicForm/blob/cb64b9cf0717592592c9f92d88faa694dbbd121d/DynamicForm/RequestHandler.py#L130-L198)
dispatches to nested controls.
[PageControl](https://github.com/timothycrosley/DynamicForm/blob/cb64b9cf0717592592c9f92d88faa694dbbd121d/DynamicForm/PageControls.py#L189-L226)
separates setup, population, method-specific checks, processing and the
next display. In the [Hug board](../../examples/board/board.py), one
successful submission clears and refocuses the message and refreshes
the posts table. The email stays in the form. If the read fails after a
write, the only retry should be a read. Include a direct denied request
in the test and count writes, even when the UI hides the control.

RedisStore's [counter](https://github.com/timothycrosley/RedisStore/blob/3364905bf2e9ffd621c61938e0f52e00f124be1c/RedisStore.py#L453-L465)
makes a backend operation concise. Its
[list access](https://github.com/timothycrosley/RedisStore/blob/3364905bf2e9ffd621c61938e0f52e00f124be1c/RedisStore.py#L570-L598)
and [collection display](https://github.com/timothycrosley/RedisStore/blob/3364905bf2e9ffd621c61938e0f52e00f124be1c/RedisStore.py#L744-L765)
also illustrate how length checks, iteration or printing can initiate reads.
The designer should never ask a live object for example rows, even to
count them. Preview pagination with bounded synthetic pages. Test the real
reader separately with 21 rows, a page size of 20 and a new insert between
reads. Check that stored email stays out of every public response.

## Change one function and carry the change across tools

[Hug 2](https://github.com/hugapi/hug/blob/f7a119f3859e34b28c4b42ef7df55f74cf7e4810/hug/interface.py#L99-L195)
centralizes callable details and separates protocol adapters.
[Portray's CLI](https://github.com/timothycrosley/portray/blob/f8b6d664f0c4d6923958f805fce1a1f94c5eaa6f/portray/cli.py)
registers operations from a separate API module and gives the configuration
command special output. Its [renderer](https://github.com/timothycrosley/portray/blob/f8b6d664f0c4d6923958f805fce1a1f94c5eaa6f/portray/render.py#L29-L113)
combines hand-written guides and generated references in temporary folders.
Keep that ability to reuse a function without copying its signature, plus
the distinction between trying a change and choosing to export it.
Hug 3's source parser and renderer allow that first look without importing
the project. Change the annotation in a normal editor and compare the
next visual explanation with `hug inspect` and `hug docs`.

## Reuse boundary

This review carries forward interaction ideas only. No source or assets
were imported. GuiBuilder, WebBot and DynamicForm contain GPLv2 license
files, and the bundled WebElements field source includes a GPL notice.
See the pinned [GuiBuilder license](https://github.com/timothycrosley/GuiBuilder/blob/91d1807cefc2df188bc0102c04961ab493f9ddbf/LICENSE).
Any future source reuse requires a separate license and suitability review.
