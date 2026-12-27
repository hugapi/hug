part of 'explorer.dart';

const _understood =
    'I reviewed the Python change, imports, access and effects.';

class _Binding extends StatefulWidget {
  const _Binding(this.request, this.pages, this.item, this.choice);
  final Request request;
  final List<Data> pages;
  final Data item;
  final Data choice;
  @override
  State<_Binding> createState() => _BindingState();
}

class _BindingState extends State<_Binding> {
  final path = TextEditingController(text: 'app.py');
  final page = TextEditingController(text: 'home');
  final route = TextEditingController(text: '/');
  final title = TextEditingController();
  final button = TextEditingController();
  late final action = TextEditingController(
    text: "${widget.item['name']}_action",
  );
  late final binding = TextEditingController(
    text: "${widget.item['name']}_form",
  );
  int destination = -1;
  int? gap;
  String? problem;
  bool busy = false;
  Data? get target => destination < 0 ? null : widget.pages[destination];

  @override
  void dispose() {
    for (final field in [path, page, route, title, button, action, binding]) {
      field.dispose();
    }
    super.dispose();
  }

  Future<void> review() async {
    if (busy) return;
    final existing = target;
    if (existing != null && gap == null) {
      setState(() => problem = 'Choose a placement.');
      return;
    }
    final place = existing == null
        ? null
        : _items(existing['placements'])[gap!];
    final dest = existing == null
        ? {
            'kind': 'new',
            'path': path.text.trim(),
            'page': page.text.trim(),
            'route': route.text.trim(),
            'title': title.text.trim(),
          }
        : {
            'kind': 'insert',
            'path': existing['path'],
            'page': existing['page'],
            'index': place!['index'],
            'parent': place['parent'],
          };
    final payload = {
      ...widget.choice,
      'op': 'libraryform',
      'action': action.text.trim(),
      'binding': binding.text.trim(),
      if (button.text.trim().isNotEmpty) 'button': button.text.trim(),
      'destination': dest,
    };
    setState(() {
      busy = true;
      problem = null;
    });
    try {
      final change = await widget.request({...payload, 'mode': 'review'});
      if (!mounted) return;
      final guarded = existing?['guarded'] ?? false;
      if (change['file'] != dest['path'] ||
          change['page'] != dest['page'] ||
          change['layout']?['route'] != (existing?['route'] ?? dest['route']) ||
          change['guarded'] != guarded) {
        throw const FormatException(
          'The page address or access changed. Reopen Add to page and choose again.',
        );
      }
      if (!await _confirm(
            context,
            title: "Review ${change['file']}",
            message:
                "${widget.item['target']} · ${guarded ? 'Guarded' : 'Public'} ${change['layout']['route']}\n\n${_strings(change['review']).join('\n')}",
            diff: change['diff'],
            consent: _understood,
            accept: 'Save page',
          ) ||
          !mounted)
        return;
      final saved = await widget.request({
        ...payload,
        'mode': 'save',
        'digest': change['digest'],
        'acknowledged': true,
      });
      if (mounted) Navigator.pop(context, saved);
    } catch (e) {
      problem = _failure(e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget field(String label, TextEditingController value) => TextField(
    controller: value,
    enabled: !busy,
    decoration: InputDecoration(labelText: label),
  );

  @override
  Widget build(BuildContext context) {
    final existing = target;
    final places = _items(existing?['placements']);
    return PopScope(
      canPop: !busy,
      child: AlertDialog(
        scrollable: true,
        insetPadding: const EdgeInsets.all(14),
        title: const Text('Add to page'),
        content: SizedBox(
          width: 560,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 14,
            children: [
              Text(widget.item['target']),
              Text(
                (widget.choice['types'] as Map<String, String>).entries
                    .map((e) => '${e.key} · ${e.value}')
                    .join(', '),
              ),
              DropdownButtonFormField<int>(
                initialValue: destination,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Destination'),
                items: [
                  const DropdownMenuItem(value: -1, child: Text('New page')),
                  for (final (i, p) in widget.pages.indexed)
                    DropdownMenuItem(
                      value: i,
                      child: Text(
                        "${p['path']} · ${p['page']} · ${p['route']} · ${p['guarded'] ? 'Guarded' : 'Public'}",
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                ],
                onChanged: busy
                    ? null
                    : (value) {
                        if (value != null)
                          setState(() {
                            destination = value;
                            gap = null;
                            problem = null;
                          });
                      },
              ),
              if (existing == null) ...[
                const Text(
                  'This new page is public. Only use functions and results safe to share.',
                ),
                field('Python file', path),
                field('Page name', page),
                field('Route', route),
                field('Heading', title),
              ] else ...[
                Text(
                  "${existing['path']} · ${existing['page']} · ${existing['route']}",
                ),
                Text(
                  existing['guarded']
                      ? 'Guarded page. The library receives no account identity.'
                      : 'Public page. Check its inputs and results before saving.',
                ),
                DropdownButtonFormField<int>(
                  key: ValueKey(destination),
                  isExpanded: true,
                  initialValue: gap,
                  decoration: const InputDecoration(labelText: 'Placement'),
                  items: [
                    for (final (i, p) in places.indexed)
                      DropdownMenuItem(
                        value: i,
                        child: Text(
                          p['label'],
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                  onChanged: busy
                      ? null
                      : (value) => setState(() => gap = value),
                ),
                if (gap != null) Text(places[gap!]['label']),
              ],
              field('Action name', action),
              field('Form name', binding),
              field('Button text (optional)', button),
              if (problem != null) _Notice(problem!, error: true),
              if (busy) const Text('Checking the current selection…'),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: busy ? null : () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: busy ? null : review,
            child: const Text('Review page'),
          ),
        ],
      ),
    );
  }
}
