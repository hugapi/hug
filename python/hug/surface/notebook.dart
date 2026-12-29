import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

/// A local editor. Replacing the item list denotes a history or structural
/// change. Ordinary keystrokes keep the same controllers and IME selection.
class Notebook extends StatefulWidget {
  const Notebook({
    super.key,
    required this.items,
    required this.index,
    required this.onSelect,
    required this.onEdit,
    required this.onAdd,
    required this.onRemove,
    required this.undo,
    required this.redo,
  });
  final List items;
  final int index;
  final ValueChanged<int> onSelect;
  final void Function(String, String) onEdit;
  final VoidCallback onAdd, onRemove;
  final VoidCallback? undo, redo;

  @override
  State<Notebook> createState() => _NotebookState();
}

class _NotebookState extends State<Notebook> {
  final title = TextEditingController(),
      body = TextEditingController(),
      search = TextEditingController();
  FocusNode titleFocus = FocusNode(), bodyFocus = FocusNode();
  final searchFocus = FocusNode(), modeFocus = FocusNode();
  bool get commandKey => switch (Theme.of(context).platform) {
    TargetPlatform.macOS || TargetPlatform.iOS => true,
    _ => false,
  };
  bool reading = false;
  static final markup = RegExp(r'\*\*([^*]+)\*\*|_([^_]+)_');

  @override
  void initState() {
    super.initState();
    load();
  }

  void load() {
    // Start fresh EditableText undo stacks on note and history changes.
    // Keep the same fields across ordinary edits, saves and resize.
    final note = widget.items[widget.index];
    title.text = note['title'];
    body.text = note['body'];
  }

  @override
  void didUpdateWidget(Notebook oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.index != widget.index || oldWidget.items != widget.items) {
      // Reusing an already-focused node on a new EditableText skips
      // the focus event that connects the keyboard to its new client.
      final oldTitle = titleFocus, oldBody = bodyFocus;
      titleFocus = FocusNode();
      bodyFocus = FocusNode();
      if (oldTitle.hasFocus) titleFocus.requestFocus();
      if (oldBody.hasFocus && !reading) bodyFocus.requestFocus();
      WidgetsBinding.instance.addPostFrameCallback((_) {
        oldTitle.dispose();
        oldBody.dispose();
      });
      load();
    }
  }

  @override
  void dispose() {
    for (final controller in [title, body, search]) {
      controller.dispose();
    }
    for (final node in [titleFocus, bodyFocus, searchFocus, modeFocus]) {
      node.dispose();
    }
    super.dispose();
  }

  void edit(String _) => widget.onEdit(title.text, body.text);
  void add() {
    reading = false;
    search.clear();
    widget.onAdd();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) titleFocus.requestFocus();
    });
  }

  Future<void> remove() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete this note?'),
        content: Text(
          title.text.isEmpty ? 'Untitled' : title.text,
          maxLines: 3,
          overflow: TextOverflow.ellipsis,
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (mounted && confirmed == true) {
      search.clear();
      reading = false;
      widget.onRemove();
    }
  }

  void format(String token) {
    final range = body.selection;
    final start = range.isValid ? range.start : body.text.length;
    final end = range.isValid ? range.end : start;
    final inside = body.text.substring(start, end);
    final wrapped =
        start >= token.length &&
        body.text.substring(0, start).endsWith(token) &&
        body.text.substring(end).startsWith(token);
    final delta = wrapped ? -token.length : token.length;
    body.value = TextEditingValue(
      text: wrapped
          ? body.text.replaceRange(
              start - token.length,
              end + token.length,
              inside,
            )
          : body.text.replaceRange(start, end, '$token$inside$token'),
      selection: TextSelection(
        baseOffset: start + delta,
        extentOffset: end + delta,
      ),
    );
    bodyFocus.requestFocus();
    edit(body.text);
  }

  Widget preview() {
    final spans = <InlineSpan>[];
    var start = 0;
    for (final match in markup.allMatches(body.text)) {
      spans.add(TextSpan(text: body.text.substring(start, match.start)));
      spans.add(
        TextSpan(
          text: match[1] ?? match[2],
          style: match[1] != null
              ? const TextStyle(fontWeight: FontWeight.bold)
              : const TextStyle(fontStyle: FontStyle.italic),
        ),
      );
      start = match.end;
    }
    spans.add(TextSpan(text: body.text.substring(start)));
    return SelectableText.rich(
      TextSpan(children: spans),
      style: const TextStyle(fontFamily: 'serif', fontSize: 21, height: 1.65),
    );
  }

  Widget library(bool wide, ColorScheme colors) {
    final term = search.text.trim().toLowerCase();
    final matches = [
      for (var i = 0; i < widget.items.length; i++)
        if ('${widget.items[i]['title']} ${widget.items[i]['body']}'
            .toLowerCase()
            .contains(term))
          i,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                '${matches.length} ${matches.length == 1 ? "note" : "notes"}',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
            FilledButton.icon(
              onPressed: add,
              icon: const Icon(Icons.add),
              label: const Text('New note'),
            ),
          ],
        ),
        TextField(
          controller: search,
          focusNode: searchFocus,
          onChanged: (_) => setState(() {}),
          onSubmitted: (_) {
            if (matches.isNotEmpty) widget.onSelect(matches.first);
          },
          decoration: InputDecoration(
            labelText: 'Search notes',
            prefixIcon: const Icon(Icons.search),
            border: const OutlineInputBorder(
              borderRadius: BorderRadius.all(Radius.circular(14)),
            ),
            suffixIcon: search.text.isEmpty
                ? null
                : IconButton(
                    tooltip: 'Clear search',
                    onPressed: () => setState(search.clear),
                    icon: const Icon(Icons.close),
                  ),
          ),
        ),
        if (matches.isEmpty)
          const Text('No matching notes')
        else
          SizedBox(
            height: wide ? 360 : 48,
            child: ListView.separated(
              key: ValueKey(wide),
              scrollDirection: wide ? Axis.vertical : Axis.horizontal,
              itemCount: matches.length,
              separatorBuilder: (_, _) =>
                  SizedBox(width: wide ? 0 : 8, height: wide ? 6 : 0),
              itemBuilder: (context, pos) {
                final i = matches[pos];
                final note = widget.items[i];
                final String name = note['title'] == ''
                    ? 'Untitled'
                    : note['title'];
                final selected = i == widget.index;
                if (!wide) {
                  return ChoiceChip(
                    label: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 180),
                      child: Text(
                        name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    selected: selected,
                    onSelected: (_) => widget.onSelect(i),
                  );
                }
                return Material(
                  color: selected
                      ? colors.primaryContainer
                      : Colors.transparent,
                  borderRadius: BorderRadius.circular(14),
                  child: ListTile(
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14),
                    ),
                    selected: selected,
                    selectedColor: colors.onPrimaryContainer,
                    title: Text(
                      name,
                      style: const TextStyle(
                        fontSize: 18,
                        fontFamily: 'serif',
                        fontWeight: FontWeight.bold,
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: Text(
                      (note['body'] as String).replaceAllMapped(
                        markup,
                        (m) => m[1] ?? m[2]!,
                      ),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    onTap: () => widget.onSelect(i),
                  ),
                );
              },
            ),
          ),
      ],
    );
  }

  Widget page(bool wide, ColorScheme colors) {
    final count = RegExp(r'\S+').allMatches(body.text).length;
    return Container(
      padding: EdgeInsets.all(wide ? 28 : 12),
      decoration: BoxDecoration(
        color: Color.alphaBlend(
          colors.onPrimary.withValues(alpha: 0.28),
          colors.surface,
        ),
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              IconButton(
                tooltip: 'Undo',
                onPressed: widget.undo,
                icon: const Icon(Icons.undo),
              ),
              IconButton(
                tooltip: 'Redo',
                onPressed: widget.redo,
                icon: const Icon(Icons.redo),
              ),
              if (!reading) ...[
                IconButton(
                  tooltip: 'Bold',
                  icon: const Icon(Icons.format_bold),
                  onPressed: () => format('**'),
                ),
                IconButton(
                  tooltip: 'Italic',
                  icon: const Icon(Icons.format_italic),
                  onPressed: () => format('_'),
                ),
              ],
              IconButton(
                tooltip: 'Delete note',
                icon: const Icon(Icons.delete_outline),
                onPressed: remove,
              ),
              TextButton(
                focusNode: modeFocus,
                style: TextButton.styleFrom(
                  minimumSize: const Size(56, 48),
                  padding: const EdgeInsets.symmetric(horizontal: 8),
                ),
                onPressed: () {
                  modeFocus.requestFocus();
                  setState(() => reading = !reading);
                },
                child: Text(reading ? 'Write' : 'Read'),
              ),
            ],
          ),
          TextField(
            key: ObjectKey(titleFocus),
            controller: title,
            focusNode: titleFocus,
            readOnly: reading,
            onChanged: edit,
            onSubmitted: (_) => bodyFocus.requestFocus(),
            decoration: const InputDecoration(
              labelText: 'Title',
              floatingLabelBehavior: FloatingLabelBehavior.always,
            ),
            style: TextStyle(
              fontFamily: 'serif',
              fontSize: wide ? 34 : 26,
              fontWeight: FontWeight.w600,
            ),
          ),
          if (reading)
            ConstrainedBox(
              constraints: BoxConstraints(minHeight: wide ? 235 : 104),
              child: preview(),
            )
          else
            CallbackShortcuts(
              bindings: {
                SingleActivator(
                  LogicalKeyboardKey.keyB,
                  control: !commandKey,
                  meta: commandKey,
                ): () =>
                    format('**'),
                SingleActivator(
                  LogicalKeyboardKey.keyI,
                  control: !commandKey,
                  meta: commandKey,
                ): () =>
                    format('_'),
              },
              child: TextField(
                key: ObjectKey(bodyFocus),
                controller: body,
                focusNode: bodyFocus,
                onChanged: edit,
                minLines: wide ? 8 : 4,
                maxLines: null,
                style: const TextStyle(fontSize: 18, height: 1.55),
                decoration: const InputDecoration(
                  labelText: 'Note',
                  floatingLabelBehavior: FloatingLabelBehavior.always,
                  border: InputBorder.none,
                  enabledBorder: InputBorder.none,
                  focusedBorder: InputBorder.none,
                  disabledBorder: InputBorder.none,
                  errorBorder: InputBorder.none,
                  focusedErrorBorder: InputBorder.none,
                ),
              ),
            ),
          const Divider(height: 1),
          Text(
            '$count ${count == 1 ? "word" : "words"}',
            style: Theme.of(context).textTheme.labelMedium,
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return CallbackShortcuts(
      bindings: {
        SingleActivator(
          LogicalKeyboardKey.keyF,
          control: !commandKey,
          meta: commandKey,
        ): searchFocus.requestFocus,
        SingleActivator(
          LogicalKeyboardKey.keyN,
          control: !commandKey,
          meta: commandKey,
        ): add,
      },
      child: TextFieldTapRegion(
        child: LayoutBuilder(
          builder: (context, size) {
            final wide = size.maxWidth >= 760;
            return Flex(
              direction: wide ? Axis.horizontal : Axis.vertical,
              mainAxisSize: wide ? MainAxisSize.max : MainAxisSize.min,
              crossAxisAlignment: wide
                  ? CrossAxisAlignment.start
                  : CrossAxisAlignment.stretch,
              spacing: wide ? 32 : 12,
              children: [
                SizedBox(
                  width: wide ? 292 : null,
                  child: library(wide, colors),
                ),
                Flexible(
                  flex: wide ? 1 : 0,
                  fit: wide ? FlexFit.tight : FlexFit.loose,
                  child: page(wide, colors),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}
