part of 'explorer.dart';

// Paths describe the bounded presentation, never live Python attributes.
extension _ResultBrowser on _LibraryExplorerState {
  Widget _result(ExplorerData reply) {
    if ((reply['error'] ?? '') != '') return _notice(reply['error'], true);
    final value = reply['result'];
    final bytes = reply['bytes'];
    final partial = reply['truncated'] == true;
    final String text =
        reply['display'] ?? const JsonEncoder.withIndent('  ').convert(value);
    final date = value is String ? _dateParts(value) : null;
    final colors = Theme.of(context).colorScheme;
    return Column(
      key: ObjectKey(reply),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (reply['preview']?['png'] case String png)
          _imagePreview(png, reply['preview']['text']),
        if (value is List || value is Map)
          _inspect('Inspect result', value, r'$', partial)
        else if (bytes is ExplorerData)
          _section(
            "Inspect bytes · ${bytes['length']} byte${bytes['length'] == 1 ? '' : 's'}",
            [
              if (bytes['utf8'] case String utf8)
                _leaf('UTF-8', utf8, 'bytes.utf8', partial)
              else
                const Text('No UTF-8 text for the displayed bytes.'),
              if (bytes['hex'] case String hex)
                _leaf('Hex', hex, 'bytes.hex', partial),
            ],
          )
        else if (date != null)
          _section('Inspect date text', [
            for (final entry in date.entries)
              _leaf(entry.key, entry.value, 'text.${entry.key}', partial),
          ]),
        if (partial)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(
              'Incomplete preview · Some data is omitted or hidden. Reuse is unavailable.',
              style: TextStyle(color: colors.error),
            ),
          ),
        if (reply['guidance'] case String guidance)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: _readable(guidance),
          ),
        ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height * .32,
          ),
          child: SingleChildScrollView(
            primary: false,
            child: _notice(
              "Result${partial ? ' (truncated)' : ''}\n$text",
              false,
            ),
          ),
        ),
        Wrap(
          spacing: 6,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            if (!partial)
              Text('Complete', style: Theme.of(context).textTheme.labelLarge),
            if (text.isNotEmpty)
              TextButton.icon(
                icon: const Icon(Icons.copy_outlined),
                label: Text(partial ? 'Copy preview' : 'Copy result'),
                onPressed: () => _copy(text),
              ),
            if (!partial && text.isNotEmpty)
              TextButton.icon(
                icon: const Icon(Icons.bookmark_add_outlined),
                label: Text(
                  kept == null ? 'Keep result text' : 'Replace kept text',
                ),
                onPressed: () => _keep(r'$', text),
              ),
            if (value is List || value is Map || date != null || bytes != null)
              Text(
                'Ctrl+I to inspect',
                style: Theme.of(context).textTheme.bodySmall,
              ),
          ],
        ),
      ],
    );
  }

  // ISO-shaped text is also returned by ordinary string functions. Split the
  // spelling only, without parsing, validating or converting time zones.
  Map<String, String>? _dateParts(String text) {
    final match = RegExp(
      r'^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d:\d\d(?::\d\d(?:\.\d+)?)?)(Z|[+-]\d\d:\d\d)?)?$',
    ).firstMatch(text);
    if (match == null) return null;
    return {
      'Year': match[1]!,
      'Month': match[2]!,
      'Day': match[3]!,
      if (match[4] != null) 'Time': match[4]!,
      if (match[5] != null) 'Offset': match[5]!,
    };
  }

  Widget _section(String title, List<Widget> children) => ExpansionTile(
    tilePadding: EdgeInsets.zero,
    childrenPadding: const EdgeInsets.only(left: 10),
    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
    title: Text(title),
    children: children,
  );

  Widget _inspect(String label, Object? value, String path, bool partial) {
    if (value is! List && value is! Map) {
      return _leaf(label, value, path, partial);
    }
    final entries = value is List ? value.asMap() : value as Map;
    final unit = value is List ? 'item' : 'key';
    return _section(
      "$label · ${entries.length} $unit${entries.length == 1 ? '' : 's'}",
      [
        if (value is List &&
            value.isNotEmpty &&
            value.first is List &&
            value.every(
              (row) => row is List && row.length == value.first.length,
            ))
          Text(
            'Displayed rows × columns · ${value.length} × ${value.first.length}',
          ),
        if (path != r'$')
          _valueButton('View $path', value, path, partial)
        else
          const Text('Select a value to see its path and copy its text.'),
        for (final entry in entries.entries)
          _inspect(
            value is List ? '[${entry.key}]' : entry.key.toString(),
            entry.value,
            '$path[${jsonEncode(entry.key)}]',
            partial,
          ),
      ],
    );
  }

  // A rounded integer can otherwise leak through a parent copied as JSON.
  bool _unsafeNumber(Object? value) => switch (value) {
    num n => n.abs() >= 9007199254740992 && (kIsWeb || n is double),
    List items => items.any(_unsafeNumber),
    Map items => items.values.any(_unsafeNumber),
    _ => false,
  };

  Widget _leaf(String label, Object? value, String path, bool partial) {
    final text = _unsafeNumber(value)
        ? 'See exact number below'
        : jsonEncode(value);
    return _valueButton('$label  ·  $text', value, path, partial);
  }

  Widget _valueButton(String label, Object? value, String path, bool partial) =>
      TextButton(
        key: ValueKey(('value', path)),
        style: TextButton.styleFrom(alignment: Alignment.centerLeft),
        onPressed: () => _showValue(value, path, partial),
        child: Text(label, maxLines: 3, overflow: TextOverflow.ellipsis),
      );

  void _showValue(Object? value, String path, bool partial) {
    final text = _unsafeNumber(value)
        ? null
        : value is String
        ? value
        : jsonEncode(value);
    showDialog<void>(
      context: context,
      builder: (dialog) => AlertDialog(
        scrollable: true,
        title: Text(partial ? 'Incomplete preview' : 'Result value'),
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _readable(path, style: Theme.of(context).textTheme.labelLarge),
            TextButton.icon(
              icon: const Icon(Icons.copy_outlined),
              label: const Text('Copy path'),
              onPressed: () {
                Navigator.pop(dialog);
                _copy(path);
              },
            ),
            if (text == null)
              const Text(
                'Use Copy result or Copy preview for the exact Python number.',
              )
            else
              _readable(text.isEmpty ? 'Empty string' : text),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialog),
            child: const Text('Close'),
          ),
          if (text != null && text.isNotEmpty) ...[
            TextButton(
              onPressed: () {
                Navigator.pop(dialog);
                _copy(text);
              },
              child: Text(partial ? 'Copy preview value' : 'Copy value'),
            ),
            if (!partial)
              FilledButton(
                onPressed: () {
                  Navigator.pop(dialog);
                  _keep(path, text);
                },
                child: Text(kept == null ? 'Keep value' : 'Replace kept text'),
              ),
          ],
        ],
      ),
    );
  }

  Future<void> _copy(String text) async {
    String message;
    try {
      await Clipboard.setData(ClipboardData(text: text));
      message = 'Copied to clipboard.';
    } catch (_) {
      message = 'Clipboard unavailable. Select the text to copy it manually.';
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }
}

Widget _imagePreview(String png, String description) => Container(
  decoration: BoxDecoration(border: Border.all(color: const Color(0x66888888))),
  padding: const EdgeInsets.all(6),
  child: Image.memory(
    base64Decode(png),
    height: 180,
    fit: BoxFit.scaleDown,
    semanticLabel: description,
  ),
);
