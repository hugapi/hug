part of 'project_picker.dart';

String _origin(String kind) => switch (kind) {
  'stdlib' => 'Python standard library',
  'installed' => 'Installed package',
  _ => 'Local project',
};

class _LibraryReview extends StatefulWidget {
  const _LibraryReview({
    super.key,
    required this.details,
    required this.module,
    required this.origin,
    required this.enabled,
    required this.send,
  });
  final ProjectData details;
  final String module;
  final String origin;
  final bool enabled;
  final Future<void> Function(ProjectData) send;
  @override
  State<_LibraryReview> createState() => _ReviewState();
}

class _ReviewState extends State<_LibraryReview> {
  final _types = <String, String>{};
  ProjectData get _data => widget.details;
  bool get _inspect => _data['inspect'] == true;

  Future<void> _confirm() async {
    final approved = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(_inspect ? 'Inspect signature?' : 'Open form?'),
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          spacing: 12,
          children: [
            Text(widget.module),
            Text(widget.origin),
            if (_data['origin'] != widget.module)
              Text("Defined by ${_data['origin']}"),
            if (_types.isNotEmpty)
              Text(
                _types.entries.map((e) => '${e.key} = ${e.value}').join(', '),
              ),
            Text(
              _inspect
                  ? 'Inspecting imports this library in a separate process. Opening the form later may import it again.'
                  : 'Opening imports this library. The function runs only when you submit.',
            ),
            const Text(
              'Imports can run code with your local permissions. Continue only if you trust this library and its dependencies.',
            ),
          ],
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(_inspect ? 'Trust and inspect' : 'Trust and open'),
          ),
        ],
      ),
    );
    if (!mounted || approved != true || !widget.enabled) return;
    await widget.send({
      'action': _inspect ? 'inspect' : 'activate',
      'review': _data['ticket'],
      'trusted': true,
      if (!_inspect) 'types': Map.of(_types),
    });
  }

  @override
  Widget build(BuildContext context) {
    final fields = (_data['fields'] as List).cast<ProjectData>();
    final unknown = fields.where((f) => f['type'] == null);
    final canOpen =
        widget.enabled &&
        _data['ticket'] != null &&
        unknown.every((f) => _types.containsKey(f['name']));
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(
            "${widget.module}${_data['signature'] ?? ''}",
            style: Theme.of(context).textTheme.titleLarge,
          ),
          if (_data['origin'] != widget.module)
            Text("Defined by ${_data['origin']}"),
          if ((_data['doc'] ?? '').isNotEmpty) Text(_data['doc']),
          if (_data['stub'] != null) Text("Stub: ${_data['stub']}"),
          if (_data['unavailable'] case final String reason)
            Text(reason)
          else ...[
            if (_inspect)
              const Text(
                'The compiled signature is unknown. Inspect it before choosing inputs.',
              )
            else if (_data['inspected'] == true)
              const Text('Signature from a trusted inspection.')
            else
              Text("Evidence from ${_data['evidence']}."),
            if (unknown.isNotEmpty)
              const Text(
                'Choose each missing type. Suggestions can be wrong. str sends one text value. For a collection, write a Python wrapper.',
              ),
            for (final field in fields) ...[
              Text(
                "${field['name']} · ${field['required'] ? 'required' : 'optional'} · ${field['binding'].replaceAll('_', ' ')}${field['type'] == null ? '' : ' · ${field['type']}'}",
                style: Theme.of(context).textTheme.titleMedium,
              ),
              if (field['suggested'] != null)
                Text("Suggested by default or stub: ${field['suggested']}"),
              for (final hint in _data['suggestions'])
                if (hint['name'] == field['name'])
                  Text(
                    "${hint['conflict'] ? 'Conflicting suggestion' : 'Suggestion'}: ${hint['annotation']} · ${hint['reason'] ?? hint['style']}",
                  ),
              if (field['type'] == null)
                Wrap(
                  spacing: 8,
                  children: [
                    for (final type in const ['int', 'float', 'str', 'bool'])
                      ChoiceChip(
                        label: Text(
                          type,
                          semanticsLabel: "${field['name']} as $type",
                        ),
                        selected: _types[field['name']] == type,
                        onSelected: widget.enabled
                            ? (_) => setState(() {
                                _types[field['name']] = type;
                              })
                            : null,
                      ),
                  ],
                ),
            ],
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton(
                onPressed: canOpen ? _confirm : null,
                child: Text(_inspect ? 'Review inspection' : 'Review form'),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
