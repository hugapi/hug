import 'package:material_ui/material_ui.dart';

typedef AuthorData = Map<String, dynamic>;

class ExampleAuthor extends StatefulWidget {
  const ExampleAuthor({
    super.key,
    required this.initial,
    required this.request,
  });

  final AuthorData initial;
  final Future<AuthorData> Function(AuthorData) request;

  @override
  State<ExampleAuthor> createState() => _ExampleAuthorState();
}

class _ExampleAuthorState extends State<ExampleAuthor> {
  late AuthorData page = widget.initial;
  final changes = <String, String>{};
  bool pending = false;

  static const trust =
      'Run only code you trust. Imports and calls can change real files or '
      'services. Cancelling cannot undo those effects.';

  Future<void> send(String action, [AuthorData extra = const {}]) async {
    if (pending) return;
    setState(() => pending = true);
    AuthorData next;
    try {
      next = await widget.request({
        'action': action,
        'step': page['step'],
        ...extra,
      });
    } catch (_) {
      next = {
        'page': 'error',
        'target': page['target'],
        'message': 'Connection lost. Check the outcome before starting again.',
      };
    }
    if (!mounted) return;
    setState(() {
      changes.clear();
      page = next;
      pending = false;
    });
  }

  Widget confirm(String action, String title, String warning) {
    final word = action.toUpperCase();
    return FilledButton(
      onPressed: pending
          ? null
          : () async {
              var matches = false;
              final accepted = await showDialog<bool>(
                context: context,
                builder: (context) => StatefulBuilder(
                  builder: (context, update) => AlertDialog(
                    scrollable: true,
                    title: Text('$title?'),
                    content: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(warning),
                        const SizedBox(height: 16),
                        TextField(
                          autofocus: true,
                          autocorrect: false,
                          enableSuggestions: false,
                          decoration: InputDecoration(labelText: 'Type $word'),
                          onChanged: (text) =>
                              update(() => matches = text == word),
                          onSubmitted: (text) {
                            if (text == word) Navigator.pop(context, true);
                          },
                        ),
                      ],
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(context),
                        child: const Text('Back'),
                      ),
                      FilledButton(
                        onPressed: matches
                            ? () => Navigator.pop(context, true)
                            : null,
                        child: Text(word),
                      ),
                    ],
                  ),
                ),
              );
              if (mounted && accepted == true) {
                await send(action, {'confirm': word});
              }
            },
      child: Text(title),
    );
  }

  Widget detail(String label, String value) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(label, style: Theme.of(context).textTheme.titleSmall),
      const SizedBox(height: 4),
      DecoratedBox(
        decoration: BoxDecoration(
          color: Theme.of(context).colorScheme.surfaceContainerHigh,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: SelectableText(
            value,
            style: const TextStyle(fontFamily: 'monospace'),
          ),
        ),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final kind = page['page'];
    final theme = Theme.of(context);
    final title = switch (kind) {
      'browse' => 'Choose an example',
      'edit' => 'Edit example',
      'review' => 'Review example',
      'save' => 'Review file change',
      'done' => 'Example saved',
      'cancelled' => 'Authoring cancelled',
      _ => 'Authoring stopped',
    };
    final fields = (page['fields'] as List? ?? []).cast<AuthorData>();
    final cancel = TextButton(
      onPressed: pending ? null : () => send('cancel'),
      child: const Text('Cancel'),
    );
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 760),
        child: SingleChildScrollView(
          key: ValueKey(page['step']),
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 12,
            children: [
              Semantics(
                header: true,
                liveRegion: true,
                child: Text(title, style: theme.textTheme.headlineSmall),
              ),
              Text(page['target'], style: theme.textTheme.titleMedium),
              if (kind == 'browse') ...[
                for (final (index, option) in (page['options'] as List).indexed)
                  OutlinedButton(
                    autofocus: index == 0,
                    onPressed: pending
                        ? null
                        : () => send('choose', {'index': index}),
                    child: Text(option),
                  ),
                cancel,
              ] else if (kind == 'edit') ...[
                const Text(
                  'Use fictional values suitable for public documentation.',
                ),
                Text(page['hint']),
                if (page['error'] case final String error)
                  Semantics(
                    liveRegion: true,
                    child: Text(
                      error,
                      style: TextStyle(color: theme.colorScheme.error),
                    ),
                  ),
                for (final field in fields)
                  TextFormField(
                    autofocus: field == fields.first,
                    enabled: !pending,
                    autocorrect: false,
                    enableSuggestions: false,
                    initialValue: field['value'],
                    maxLines: null,
                    decoration: InputDecoration(labelText: field['label']),
                    onChanged: (value) => changes[field['key']] = value,
                  ),
                Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  children: [
                    FilledButton(
                      onPressed: pending
                          ? null
                          : () => send('review', {
                              'values': <String, String>{
                                for (final field in fields)
                                  field['key']:
                                      changes[field['key']] ?? field['value'],
                              },
                            }),
                      child: const Text('Review example'),
                    ),
                    cancel,
                  ],
                ),
              ] else if (kind == 'review') ...[
                Text(
                  "${page['name']} · Observe via ${page['method']}",
                  style: theme.textTheme.titleMedium,
                ),
                detail('Inputs', page['inputs']),
                detail('Your independent expectation', page['expected']),
                Text("Replay via ${page['adapters']}"),
                if (page['observed'] case final String observed)
                  detail('Observed result', observed),
                const Text(
                  'Approve your own expectation. A run never replaces it.',
                ),
                if (page['canRun'] == true) const Text(trust),
                Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  children: [
                    OutlinedButton(
                      autofocus: true,
                      onPressed: pending ? null : () => send('edit'),
                      child: const Text('Edit'),
                    ),
                    if (page['canRun'] == true)
                      confirm('run', 'Run example', trust),
                    confirm(
                      'approve',
                      'Approve expectation',
                      'Approve your independently chosen expectation and preview the file change. Nothing is saved yet.',
                    ),
                    cancel,
                  ],
                ),
              ] else if (kind == 'save') ...[
                detail(page['title'], page['edit']),
                Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  children: [
                    confirm(
                      'save',
                      'Save example',
                      'Write the reviewed change to disk. Only save public values.',
                    ),
                    cancel,
                  ],
                ),
              ] else ...[
                Semantics(
                  liveRegion: true,
                  child: Text(page['message'] ?? 'Unknown authoring response.'),
                ),
                const Text('You can close this window.'),
              ],
              if (pending)
                const LinearProgressIndicator(
                  semanticsLabel: 'Waiting for response',
                ),
            ],
          ),
        ),
      ),
    );
  }
}
